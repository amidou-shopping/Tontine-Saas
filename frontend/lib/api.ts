/**
 * lib/api.ts — Petit wrapper autour de fetch() pour l'API Django.
 *
 * L'authentification repose sur le cookie de session Django (`sessionid`,
 * HttpOnly) et non plus sur un JWT : le navigateur envoie le cookie
 * automatiquement, et les écritures portent l'en-tête `X-CSRFToken`.
 * Toutes les requêtes passent par /api/*, redirigé vers l'API Django via les
 * rewrites de next.config.js.
 *
 * Contient aussi quelques utilitaires partagés :
 *  - enNombre() : conversion des montants sérialisés en chaînes ;
 *  - extraireMessageErreur() : lecture des messages d'erreur (chaîne ou
 *    tableau de validations) ;
 *  - getProfilServeur() : récupération du rôle depuis l'API (et non du stockage
 *    local).
 */

const MARQUEUR_SESSION = 'session';

/**
 * `getToken()` est conservé pour ne pas modifier ses appelants. Il ne lit plus
 * un JWT : il indique seulement qu'une session locale (cookie Django) est
 * probablement active.
 */
export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem('user') ? MARQUEUR_SESSION : null;
}

export function setSession(_token: string | null, user: unknown) {
  if (typeof window === 'undefined') return;
  // Purge un éventuel JWT hérité de l'ancienne API NestJS.
  localStorage.removeItem('accessToken');
  localStorage.setItem('user', JSON.stringify(user));
}

/** Vide uniquement le stockage local, sans appeler le serveur. */
function purgerSessionLocale() {
  if (typeof window === 'undefined') return;
  localStorage.removeItem('accessToken');
  localStorage.removeItem('user');
}

/**
 * Déconnexion complète : vide le stockage local puis invalide la session
 * Django côté serveur. Sans cet appel, le cookie resterait valide et
 * l'utilisateur pourrait revenir sur une session encore ouverte.
 */
export async function clearSession() {
  if (typeof window === 'undefined') return;

  const etaitConnecte = Boolean(localStorage.getItem('user'));
  purgerSessionLocale();

  if (etaitConnecte) {
    // `keepalive` permet à la requête de survivre à la navigation vers /login.
    await apiFetch('/api/auth/logout', {
      method: 'POST',
      keepalive: true,
    }).catch(() => {});
  }
}

export function getCurrentUser<T = any>(): T | null {
  if (typeof window === 'undefined') return null;
  const raw = localStorage.getItem('user');
  if (!raw) return null;
  // Le contenu de localStorage peut avoir été corrompu : on ne doit jamais
  // laisser un JSON.parse() faire planter le rendu d'une page.
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? (parsed as T) : null;
  } catch (err) {
    console.warn('Session locale illisible, suppression de l’utilisateur.', err);
    localStorage.removeItem('user');
    return null;
  }
}

/** Identifiant temporaire de l'utilisateur en attente de vérification OTP. */
export function setOtpUserId(userId: string) {
  if (typeof window === 'undefined') return;
  localStorage.setItem('otpUserId', userId);
}

export function getOtpUserId(): string | null {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem('otpUserId');
}

export function clearOtpUserId() {
  if (typeof window === 'undefined') return;
  localStorage.removeItem('otpUserId');
}

/**
 * Prisma renvoie les champs Decimal sous forme de chaînes JSON ("5000").
 * Cette fonction garantit un number utilisable avec toLocaleString('fr-FR').
 */
export function enNombre(valeur: unknown): number {
  if (typeof valeur === 'number') return Number.isFinite(valeur) ? valeur : 0;
  if (typeof valeur === 'string' && valeur.trim() !== '') {
    const nombre = Number(valeur);
    return Number.isFinite(nombre) ? nombre : 0;
  }
  return 0;
}

/** Collecte récursivement les messages (chaîne, tableau, erreurs class-validator). */
function collecterMessages(valeur: unknown): string[] {
  if (typeof valeur === 'string') {
    const texte = valeur.trim();
    return texte ? [texte] : [];
  }
  if (Array.isArray(valeur)) {
    return [...new Set(valeur.flatMap(collecterMessages))];
  }
  if (valeur && typeof valeur === 'object') {
    const objet = valeur as Record<string, unknown>;
    if (objet.message !== undefined) return collecterMessages(objet.message);
    if (objet.errors !== undefined) return collecterMessages(objet.errors);
    if (objet.constraints !== undefined) return collecterMessages(objet.constraints);
    return Object.values(objet).flatMap(collecterMessages);
  }
  return [];
}

/**
 * Extrait un message lisible d'une réponse d'erreur API.
 * Gère : { message: '...' }, { message: ['...', '...'] } et les tableaux
 * d'erreurs class-validator ({ property, constraints: { ... } }).
 */
export function extraireMessageErreur(payload: unknown, fallback = 'Une erreur est survenue.'): string {
  const messages = collecterMessages(payload);
  return messages.length > 0 ? messages.join(' · ') : fallback;
}

/** Lit un cookie non-HttpOnly (le jeton CSRF) par son nom. */
function lireCookie(nom: string): string | null {
  if (typeof document === 'undefined') return null;
  const prefixe = `${nom}=`;
  const ligne = document.cookie.split('; ').find((c) => c.startsWith(prefixe));
  return ligne ? decodeURIComponent(ligne.slice(prefixe.length)) : null;
}

/**
 * Récupère le jeton CSRF courant. Le cookie est posé par Django au login ou par
 * `/api/auth/csrf`. On le relit à chaque écriture car Django peut le renouveler.
 */
async function obtenirJetonCsrf(): Promise<string | null> {
  let jeton = lireCookie('csrftoken');
  if (!jeton) {
    await fetch('/api/auth/csrf', {
      credentials: 'include',
      cache: 'no-store',
    }).catch(() => {});
    jeton = lireCookie('csrftoken');
  }
  return jeton;
}

/** Déconnecte l'utilisateur et ramène à la connexion en cas de 401. */
function traiter401() {
  if (typeof window === 'undefined') return;
  // La session est déjà invalide : on ne rappelle pas /logout (boucle évitée).
  purgerSessionLocale();
  if (window.location.pathname === '/login') return;
  window.location.assign('/login');
}

const METHODES_SANS_CSRF = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE']);

export async function apiFetch(path: string, options: RequestInit = {}) {
  const methode = (options.method ?? 'GET').toUpperCase();
  const estEcriture = !METHODES_SANS_CSRF.has(methode);
  const jetonCsrf = estEcriture ? await obtenirJetonCsrf() : null;

  const reponse = await fetch(path, {
    ...options,
    // Indique au navigateur d'envoyer le cookie de session Django.
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(jetonCsrf ? { 'X-CSRFToken': jetonCsrf } : {}),
      ...options.headers,
    },
  });

  // Les routes /api/auth/* sont publiques : un 401 sur login ou verify-otp
  // doit rester géré localement pour afficher le bon message à l'utilisateur.
  if (reponse.status === 401 && !path.startsWith('/api/auth/')) {
    traiter401();
  }

  return reponse;
}

export interface ProfilServeur {
  id: string;
  role: string;
  prenom?: string;
  nom?: string;
  [cle: string]: unknown;
}

/**
 * Charge le rôle depuis le serveur. Le rôle lu dans localStorage n'est qu'un
 * indicateur d'affichage : il ne doit jamais servir à autoriser une page.
 */
export async function getProfilServeur<T = ProfilServeur>(): Promise<T | null> {
  if (typeof window === 'undefined' || !getToken()) return null;
  try {
    const res = await apiFetch('/api/member/profil');
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch (err) {
    console.error(err);
    return null;
  }
}
