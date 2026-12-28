# Contrat d'API — référence NestJS → cible Django

**Objet.** Ce document décrit, route par route, le contrat observable du backend
NestJS (`/backend`) qui sert de spécification, et le contrat que le nouveau
backend Django (`/backend-django`) doit exposer pour que le frontend continue de
fonctionner avec les mêmes chemins et les mêmes noms de champs.

**Sources.** `backend/src/**` (contrôleurs, services, DTO, utilitaires),
`backend/prisma/schema.prisma`, `backend/prisma/seed.ts`, `backend/test/**`,
`README.md`, et l'usage réel des routes dans `frontend/**`.

**Périmètre.** Toutes les routes NestJS, y compris celles utilisées uniquement
par le back-office, plus les routes que le cahier des charges Django rend
obligatoires (§ 6). Les routes marquées ➕ sont des ajouts demandés ; elles ne
cassent aucun champ existant.

---

## 1. Conventions générales

### 1.1 Base URL, chemins

| | NestJS aujourd'hui | Django cible |
|---|---|---|
| Écoute | `:3001` | `:8000` |
| Préfixe public | aucun sur le serveur Node ; le rewrite Next.js transforme `/api/*` en `/*` | **`/api/*`** directement côté Django |
| Slash final | interdit (`/api/member/tontines`, jamais `/api/member/tontines/`) | interdit (`APPEND_SLASH = False`, routeurs `trailing_slash=False`) |
| Contenu | JSON UTF-8 | JSON UTF-8 |

Le frontend appelle toujours `/api/...` sur sa propre origine. L'adaptation
ultérieure de `next.config.js` devra donc réécrire `/api/:path*` vers
`${API_URL}/api/:path*` (et non plus `${API_URL}/:path*`).

### 1.2 Authentification

| | NestJS | Django cible |
|---|---|---|
| Session | JWT `Authorization: Bearer <token>` | cookie de session `sessionid` (`HttpOnly`, `Secure` en prod, `SameSite=Lax`) |
| CSRF | absent | `csrftoken` (cookie lisible par JS) + en-tête `X-CSRFToken` sur toute écriture |
| Rôle/statut | rechargés en base à chaque requête | rechargés en base à chaque requête |
| Compte bloqué | 401 | 401 |
| Rôle insuffisant | 403 | 403 |

Les routes publiques sont uniquement : inscription, OTP (vérification/renvoi),
connexion, CSRF, santé et webhooks (protégés par HMAC, pas par session).
**Tout le reste exige une session valide** (`IsAuthenticated` par défaut).

### 1.3 Noms, dates, montants

- **camelCase partout** : `montantCotisation`, `codeInvitation`, `cycleActuel`,
  `statutCotisation`, `tontineNom`, `isBlocked`, `estPrincipal`, etc.
- **Dates** : chaînes ISO 8601 UTC (`"2026-11-30T08:00:00.000Z"`).
- **Identifiants** : chaînes opaques (`id: string`). Django utilisera des UUID
  sérialisés en chaîne, ce qui respecte le contrat.
- **Montants FCFA** : entiers JSON, jamais de float.
  - NestJS sérialise parfois un `Decimal` Prisma en chaîne (`"10000"` ou
    `"10000.00"`). Le frontend normalise déjà via `enNombre()`.
  - Django renverra **toujours un entier** (`10000`). C'est un durcissement
    compatible avec le frontend.
- **Rôles** : `MEMBER`, `ADMIN_TONTINE`, `SUPER_ADMIN`.
- **Devises** : FCFA uniquement.

### 1.4 Enveloppe d'erreur (compatible frontend)

Toutes les erreurs reprennent la forme NestJS :

```json
{ "statusCode": 409, "message": "Arriéré non réglé : …", "error": "Conflict" }
```

`message` peut être une chaîne ou un tableau de chaînes (validations). Le
frontend (`extraireMessageErreur`) sait lire les deux, ainsi que
`{ errors: [...] }` et `{ constraints: ... }`.

| Code | Usage |
|---|---|
| 400 | corps invalide, règle métier violée, signature de webhook invalide |
| 401 | session absente/expirée, identifiants invalides, compte suspendu, 2FA requise |
| 403 | rôle insuffisant, ressource appartenant à un autre admin, exclusion/principal protégé |
| 404 | ressource introuvable |
| 409 | doublon, conflit d'état, arriéré non réglé, essai déjà utilisé |
| 429 | throttling (OTP, connexion, endpoints sensibles) |
| 500 | erreur interne (message générique, jamais de détail technique) |

### 1.5 Statuts HTTP de succès

NestJS renvoie **201** par défaut sur `POST`, sauf `verify-otp`, `resend-otp`,
`login` et les webhooks (200). Django doit reproduire ces codes :
`register` 201, `login`/OTP 200, création de tontine 201, actions 200 ou 201
selon le tableau, webhooks 200.

---

## 2. Formes partagées

Ces formes sont référencées dans les sections suivantes.

### 2.1 `UserResume` (connexion)

```json
{
  "id": "…",
  "email": "…",
  "telephone": "+221…",
  "nom": "…",
  "prenom": "…",
  "role": "MEMBER | ADMIN_TONTINE | SUPER_ADMIN",
  "estPrincipal": false
}
```

### 2.2 `UserProfil` (profil membre)

```json
{
  "id": "…",
  "email": "…",
  "telephone": "+221…",
  "nom": "…",
  "prenom": "…",
  "role": "…",
  "isVerified": true,
  "avatarUrl": null,
  "createdAt": "ISO",
  "abonnement": null
}
```

`abonnement` reprend la forme `Subscription` (§ 2.11) avec `prixMensuel` en
entier, ou `null`.

### 2.3 `UserAdmin` (back-office)

```json
{
  "id": "…",
  "nom": "…",
  "prenom": "…",
  "email": "…",
  "telephone": "+221…",
  "role": "MEMBER | ADMIN_TONTINE | SUPER_ADMIN",
  "estPrincipal": false,
  "isBlocked": false,
  "isVerified": true,
  "createdAt": "ISO"
}
```

### 2.4 `TontineBase`

Tous les champs du modèle, tels que sérialisés par NestJS :

```json
{
  "id": "…",
  "nom": "…",
  "description": "… | null",
  "type": "CLASSIQUE | INVESTISSEMENT",
  "montantCotisation": 10000,
  "frequence": "QUOTIDIENNE | HEBDOMADAIRE | MENSUELLE",
  "jourCotisation": "LUNDI | … | DIMANCHE",
  "tauxCommission": 0.03,
  "nombreMaxMembres": 10,
  "statut": "EN_ATTENTE | ACTIVE | SUSPENDUE | TERMINEE",
  "dateDebut": "ISO | null",
  "cycleActuel": 1,
  "codeInvitation": "AB12CD34",
  "suppressionDemandeeAt": "ISO | null",
  "createurId": "…",
  "createdAt": "ISO",
  "updatedAt": "ISO"
}
```

> `tauxCommission` est un taux (3 % = `0.03` chez NestJS). En Django il sera
> stocké en points de base entiers et sérialisé en nombre décimal
> (`0.03`) pour rester lisible côté client. Le calcul, lui, reste entier.

### 2.5 `TontineAvecCreateur`

`TontineBase` + :

```json
{
  "createur": { "nom": "…", "prenom": "…" },
  "_count": { "membres": 3 }
}
```

### 2.6 `TontineAdmin`

`TontineBase` + :

```json
{
  "createur": { "id": "…", "nom": "…", "prenom": "…", "email": "…" },
  "_count": { "membres": 4, "demandesAdhesion": 1 },
  "demandesAdhesion": [ { "…DemandeAdhesion": true, "user": { "…UserAdmin réduit": true } } ],
  "membres": [ { "…TontineMember": true, "user": { "…UserAdmin réduit": true } } ]
}
```

`demandesAdhesion` ne contient que les demandes `EN_ATTENTE`, triées par
`createdAt` croissant. `membres` est trié par `ordrePassage` croissant.

### 2.7 `TontineMember`

```json
{
  "id": "…",
  "tontineId": "…",
  "userId": "…",
  "ordrePassage": 1,
  "statut": "ACTIF | EN_RETARD | EXCLU | SORTIE",
  "aDejaRecu": false,
  "dateReception": "ISO | null",
  "joinedAt": "ISO",
  "user": { "id": "…", "nom": "…", "prenom": "…", "email": "…" }
}
```

### 2.8 `DemandeAdhesion`

```json
{
  "id": "…",
  "tontineId": "…",
  "userId": "…",
  "statut": "EN_ATTENTE | ACCEPTEE | REFUSEE",
  "motifRefus": "… | null",
  "traiteeParId": "… | null",
  "createdAt": "ISO",
  "traiteeAt": "ISO | null",
  "tontine": { "id": "…", "nom": "…", "codeInvitation": "…", "statut": "…" },
  "user": { "id": "…", "nom": "…", "prenom": "…", "email": "…" }
}
```

Selon la route, `tontine` et/ou `user` peuvent être présents ou omis (précisé
plus bas). **`tontine` n'est jamais `null`** dans `GET /api/member/demandes`.

### 2.9 `Transaction`

```json
{
  "id": "…",
  "type": "COTISATION | VERSEMENT_GAGNANT | COMMISSION | AMENDE_RETARD | ABONNEMENT | PASSAGE_ADMIN | REMBOURSEMENT",
  "statut": "EN_ATTENTE | REUSSIE | ECHOUEE | ANNULEE",
  "provider": "WAVE | ORANGE_MONEY | PAYTECH | PAYDUNYA | ESPECES | VIREMENT | null",
  "referenceExterne": "… | null",
  "montantBrut": 10000,
  "montantCommission": 300,
  "montantNet": 9700,
  "userId": "…",
  "beneficiaireUserId": "… | null",
  "tontineId": "… | null",
  "tontineMemberId": "… | null",
  "cycleConcerne": 1,
  "createdAt": "ISO",
  "updatedAt": "ISO",
  "tontineNom": "… | null"
}
```

`GET /api/member/transactions` renvoie un sous-ensemble précis (§ 3.5).
`tontineNom` est alimenté depuis `tontine.nom` (jamais `null` si `tontineId`
existe).

### 2.10 `Notification`

```json
{
  "id": "…",
  "userId": "…",
  "titre": "…",
  "message": "…",
  "type": "INFO | WARNING | SUCCESS | ERROR",
  "lien": "/admin-tontines?tontineId=…&demandeId=… | null",
  "lue": false,
  "createdAt": "ISO"
}
```

### 2.11 `Subscription`

```json
{
  "id": "…",
  "userId": "…",
  "plan": "GRATUIT | STANDARD | PREMIUM",
  "prixMensuel": 0,
  "dateDebut": "ISO",
  "dateFin": "ISO | null",
  "actif": true,
  "enEssai": false
}
```

### 2.12 `Grille` (abonnements)

Champs **obligatoires** parce que le frontend les lit directement :

```json
{
  "prixStandardFcfa": 500,
  "prixPremiumFcfa": 5000,
  "limiteTontinesGratuites": 2,
  "limiteTontinesStandard": 10,
  "dureeEssaiJours": 180,
  "dureeAbonnementJours": 30
}
```

➕ Champs additionnels (sans casser le frontend) : `plans`, `limitesParRole`,
`prixAnnuelStandardFcfa`, `prixAnnuelPremiumFcfa` (voir § 7.3).

### 2.13 `Arriere`

```json
{
  "cycle": 2,
  "cotisationDue": 10000,
  "amende": 1000,
  "montantTotal": 11000,
  "dateEcheance": "ISO"
}
```

---

## 3. Authentification (`/api/auth`)

### 3.1 `POST /api/auth/register` — public

Corps :

```json
{
  "email": "a@b.sn",
  "telephone": "+221771234567",
  "password": "8 caractères minimum",
  "nom": "…",
  "prenom": "…"
}
```

Réponse **201** :

```json
{ "message": "Compte créé. Un code de vérification a été envoyé à votre adresse email.", "userId": "…" }
```

Règles : `email` valide et unique ; `telephone` au format `^\+221[0-9]{9}$`
et unique ; `password` ≥ 8 caractères ; `nom`/`prenom` non vides. Le rôle est
**toujours** `MEMBER`. Tout champ non déclaré (`role`, `estPrincipal`,
`isBlocked`, `[…`) est rejeté en 400.

Erreurs : 400 (validation), 409 `Un compte existe déjà avec cet email ou ce numéro.`

### 3.2 `POST /api/auth/verify-otp` — public

Corps : `{ "userId": "…", "code": "123456" }` (exactement 6 chiffres).

Réponse **200** : `{ "message": "Adresse email vérifiée avec succès.", "userId": "…" }`

Erreurs : 400 code expiré/introuvable ou incorrect, 429 après 5 tentatives /
15 min.

### 3.3 `POST /api/auth/resend-otp` — public

Corps : `{ "userId": "…" }`.

Réponse **200** : `{ "message": "Un nouveau code de vérification a été envoyé à votre adresse email." }`

Erreurs : 400 utilisateur introuvable ou déjà vérifié ; 429 (60 s entre deux
envois, 3 renvois / heure).

### 3.4 `POST /api/auth/login` — public

Corps : `{ "email": "…", "password": "…" }`
➕ `codeTotp` **obligatoire** pour un SUPER_ADMIN (6 chiffres).

Réponse **200** :

```json
{
  "accessToken": null,
  "user": {
    "id": "…",
    "email": "…",
    "telephone": "+221…",
    "nom": "…",
    "prenom": "…",
    "role": "MEMBER | ADMIN_TONTINE | SUPER_ADMIN",
    "estPrincipal": false
  }
}
```

➕ La session est matérialisée par le cookie `sessionid`. `accessToken` reste
présent (valeur `null`) pour ne pas casser les clients actuels ; il disparaîtra
après adaptation du frontend.

Erreurs : 401 `Identifiants invalides.` / `Compte suspendu. Contactez le support.`
/ `Veuillez d'abord vérifier votre adresse email.` ; 429 après 5 tentatives /
15 min ; 401 `code = "2FA_REQUIRED"` si SUPER_ADMIN sans code TOTP valide.

### 3.5 ➕ `GET /api/auth/csrf` — public

Réponse **200** : `{ "csrfToken": "…" }` et cookie `csrftoken`.
Indispensable avant toute écriture du frontend.

### 3.6 ➕ `POST /api/auth/logout` — authentifié

Réponse **200** : `{ "message": "Déconnecté." }` et suppression du cookie de
session.

### 3.7 Mot de passe oublié / réinitialisation / changement

#### `POST /api/auth/mot-de-passe-oublie` — public

Corps : `{ "email": "..." }`. Réponse **200**, toujours identique :

```json
{ "message": "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé." }
```

Même réponse pour un email inconnu, mal formé, un compte suspendu, inactif,
non vérifié ou un `SUPER_ADMIN` (aucune énumération de comptes). Limites :
5 demandes/heure/IP et 3 demandes/heure/email (429 générique). Un e-mail de
réinitialisation est envoyé uniquement pour un compte éligible, via Celery.

#### `POST /api/auth/mot-de-passe-reinitialiser` — public

Corps : `{ "uid": "...", "token": "...", "newPassword": "..." }`.
Réponse **200** : `{ "message": "Votre mot de passe a été réinitialisé." }`.
Une seule erreur **400** dans tous les cas de lien invalide/expiré ou de compte
inéligible : `{ "message": "Lien invalide ou expiré. Refaites une demande." }`.
Limite : 10 tentatives/heure/IP. Aucune connexion automatique.

#### `POST /api/auth/mot-de-passe-changer` — authentifié (session + CSRF)

Corps : `{ "currentPassword": "...", "newPassword": "...", "codeTotp"?: "..." }`.
`codeTotp` (6 chiffres) est obligatoire pour un `SUPER_ADMIN` et refusé avec
`code: "2FA_REQUIRED"` / `"2FA_INVALIDE"`. Mot de passe actuel obligatoire,
nouveau mot de passe différent et valide selon les validateurs Django. Session
courante conservée, autres sessions invalidées. Limite : 5 tentatives/heure/utilisateur.

> Le mot de passe d'un `SUPER_ADMIN` ne peut pas être réinitialisé par e-mail.
> Il se change uniquement hors serveur avec
> `python manage.py changer_mot_de_passe_super_admin <email>` (2FA conservée).

### 3.8 2FA TOTP (SUPER_ADMIN)

- `POST /api/auth/2fa/setup` (authentifié, SUPER_ADMIN) →
  `{ "otpauthUrl": "otpauth://totp/…", "secret": "…" }`.
- `POST /api/auth/2fa/confirm` corps `{ "code": "123456" }` →
  `{ "message": "2FA activée.", "recoveryCodes": ["…"] }`.

  Les codes de récupération sont affichés **une seule fois** et stockés hachés
  (Argon2). Ils ne sont pas encore acceptés à la connexion dans cette version :
  seul le code TOTP à 6 chiffres l'est.

- `POST /api/auth/2fa/disable` corps `{ "code": "123456" }` → **refusé 403**
  pour un SUPER_ADMIN (obligatoire), autorisé pour les autres rôles.

> **Décision validée** : l'enrôlement se fait par la commande CLI
> (`creer_super_admin`) et le frontend fournit `codeTotp` au login d'un
> SUPER_ADMIN. Aucun écran d'enrôlement n'est requis côté frontend.

---

## 4. Espace membre (`/api/member`)

Toutes ces routes exigent une session valide. Le rôle et l'état `isBlocked`
sont relus en base à chaque requête.

### 4.1 `GET /api/member/profil`

Réponse **200** : `UserProfil` (§ 2.2).

### 4.2 `PATCH /api/member/profil`

Corps (tous optionnels) : `{ "nom"?: string(1..80), "prenom"?: string(1..80), "telephone"?: "+221XXXXXXXXX" }`

Réponse **200** :

```json
{
  "message": "Profil mis à jour.",
  "user": {
    "id": "…", "email": "…", "telephone": "…", "nom": "…", "prenom": "…",
    "role": "…", "isVerified": true, "avatarUrl": null
  }
}
```

Erreurs : 400 validation, 404 utilisateur introuvable, 409
`Ce numéro de téléphone est déjà utilisé.`

### 4.3 `GET /api/member/tontines`

Alimente le dashboard membre. Réponse **200** : tableau de

```json
{
  "id": "…",
  "nom": "…",
  "description": "… | null",
  "montantCotisation": 10000,
  "frequence": "HEBDOMADAIRE",
  "prochainEcheance": "ISO",
  "monTour": 2,
  "cycleActuel": 3,
  "statutCotisation": "PAYE | EN_ATTENTE | ARRIERE",
  "arriere": null,
  "codeInvitation": "AB12CD34",
  "cycleCourantPaye": false,
  "nombreTours": 10
}
```

- `arriere` = **la plus ancienne cotisation impayée** de la tontine (forme
  § 2.13), ou `null`. Jamais une valeur codée en dur.
- `prochainEcheance` = **date réelle du tour courant** :
  `dateDebut + (cycleActuel - 1) × 7 jours` (UTC), même si cette date est
  passée. Elle sert au tri et à l'affichage « en retard ».
- `cycleCourantPaye` = un paiement `COTISATION` `REUSSIE` existe pour
  `cycleActuel`.
- `nombreTours` = nombre de tours de la rotation (= `nombreMaxMembres`).
- Seules les tontines `ACTIVE` dont l'utilisateur est membre sont listées.
- ➕ `arriere`, `cycleCourantPaye`, `nombreTours` et `codeInvitation` sont
  exigés par le cahier des charges ; NestJS ne renvoyait pas les trois
  premiers et renvoyait `codeInvitation`.

### 4.4 `GET /api/member/tontines/:id`

Détail pour un membre. Réponse **200** :

```json
{
  "…TontineBase": true,
  "createur": { "id": "…", "nom": "…", "prenom": "…", "email": "…", "telephone": "…" },
  "membres": [ { "…TontineMember": true } ],
  "transactions": [ { "…Transaction": true } ]
}
```

`membres` triés par `ordrePassage` croissant ; `transactions` triées par
`createdAt` décroissant, **50 maximum**.

Erreurs : 404 `Tontine introuvable.` ; 403 `Vous n'êtes pas membre de cette tontine.`

### 4.5 `GET /api/member/transactions` (et ➕ alias `GET /api/transactions`)

Réponse **200** : tableau (100 max, `createdAt` décroissant) de

```json
{
  "id": "…",
  "type": "COTISATION",
  "statut": "REUSSIE",
  "montantBrut": 10000,
  "montantCommission": 300,
  "montantNet": 9700,
  "provider": "WAVE",
  "referenceExterne": "… | null",
  "cycleConcerne": 1,
  "tontineId": "… | null",
  "tontineNom": "… | null",
  "createdAt": "ISO"
}
```

➕ `tontineNom` est obligatoire (le frontend l'affiche). L'alias
`/api/transactions` est ajouté pour le cahier des charges ; il renvoie
exactement la même chose.

### 4.6 `GET /api/member/demandes`

Réponse **200** : tableau de `DemandeAdhesion` (§ 2.8) avec `tontine`
`{id, nom, codeInvitation, statut}` **toujours présent**, trié par `createdAt`
décroissant. Aucun `tontine: null` (contrainte du cahier des charges ; si une
tontine est supprimée, la demande est supprimée avec elle — `onDelete: Cascade`).

### 4.7 `GET /api/member/notifications`

Réponse **200** : tableau de `Notification` (§ 2.10), `createdAt` décroissant,
50 maximum.

### 4.8 `POST /api/member/notifications/:id/lu`

Réponse **200** : `{ "message": "Notification marquée comme lue.", "count": 1 }`

Erreurs : 404 `Notification introuvable.` (si elle n'appartient pas à
l'utilisateur ou n'existe pas).

### 4.9 `GET /api/member/support-contacts`

Réponse **200** :

```json
{
  "contacts": [
    { "nom": "Support Wave", "telephone": "221000000000", "lienWhatsApp": "https://wa.me/221000000000?text=…" }
  ]
}
```

- Construits **côté serveur** à partir de `SUPPORT_1..3_NAME` / `_PHONE`
  (format international sans `+`, un `+` saisi par erreur est toléré).
- Le message WhatsApp contient l'identifiant de l'utilisateur connecté.
- Les numéros invalides ou absents sont omis ; sans configuration, `[]`.

### 4.10 `GET /api/member/devenir-admin/tarif`

Réponse **200** : `{ "fraisPassageAdminFcfa": 1000 }`

### 4.11 `POST /api/member/devenir-admin`

Corps : `{ "provider": "WAVE | ORANGE_MONEY | PAYTECH | PAYDUNYA", "telephone"?: "+221…" }`

Réponse **201** :

```json
{
  "message": "Paiement initié. Le rôle sera modifié après confirmation du paiement.",
  "statut": "EN_ATTENTE",
  "referenceInterne": "passage-admin:<userId>:<uuid>",
  "referenceExterne": "…",
  "montant": 1000,
  "provider": "WAVE"
}
```

Règles : rôle encore `MEMBER` (jamais de changement avant confirmation) ;
téléphone vérifié ; pas de second paiement en attente ; pas de second paiement
après un `PASSAGE_ADMIN` réussi.
Erreurs : 403 téléphone non vérifié, 404 utilisateur introuvable, 409 déjà
administrateur / paiement déjà payé / paiement déjà en cours.

### 4.12 `POST /api/member/devenir-admin/confirmer`

Corps : `{ "referenceInterne": "…" }`

Réponse **200** :

```json
{
  "message": "Paiement confirmé : vous êtes désormais administrateur de tontine.",
  "role": "ADMIN_TONTINE",
  "montant": 1000
}
```

Idempotent : si déjà confirmé, message
`Passage Admin déjà confirmé : aucun nouveau paiement n’a été effectué.` et
même forme. La transaction, le rôle, l'abonnement et l'audit
(`PASSAGE_ADMIN_PAYE`) sont atomiques.
Erreurs : 404 paiement introuvable (ou appartenant à un autre utilisateur),
409 paiement plus en attente / déjà payé, 403 téléphone non vérifié.

### 4.13 `POST /api/member/tontines/:id/payer`

Corps : `{ "provider": "WAVE | ORANGE_MONEY | PAYTECH | PAYDUNYA", "cycleConcerne"?: number ≥ 1 }`

**Mode `PAYMENTS_MODE=simulation`** — réponse **200/201** : la transaction de
cotisation créée (`Transaction`, § 2.9, `type = "COTISATION"`,
`statut = "REUSSIE"`), exactement comme le retour historique du NestJS
(`enregistrerCotisation`). Le paiement est **finalisé** : cotisation,
commission, amende éventuelle, clôture de cycle et versement sont dans la même
transaction atomique.

**Mode `PAYMENTS_MODE=live`** — réponse **201** :

```json
{
  "statut": "EN_ATTENTE",
  "referenceInterne": "…",
  "referenceExterne": "…",
  "montant": 11000,
  "cycle": 2,
  "message": "Paiement initié. Confirmation requise par le provider."
}
```

Le montant vient **toujours de la base** (cotisation du cycle + amende
calculée), jamais du corps de la requête.

Règle d'arriéré (appliquée par le serveur, quel que soit le mode) :
1. si une cotisation plus ancienne que `cycleConcerne` (ou que le tour courant
   si le champ est absent) est impayée → **409** ;
2. si `cycleConcerne` n'est pas la plus ancienne impayée → **409** ;
3. si le tour demandé est déjà payé → **409** `Cotisation déjà payée pour ce cycle.` ;
4. si `cycleConcerne` ne correspond ni à la plus ancienne impayée ni au tour
   courant → **400** `Le tour X n'est pas à régler (tour en cours : Y).`

Message de blocage type :

```
Arriéré non réglé : tour 2, 11 000 FCFA (dont 1 000 FCFA d'amende).
Réglez d'abord cet arriéré avant de payer le tour 3.
```

Autres erreurs : 400 tontine non active, provider inconnu ; 403 membre exclu ;
404 tontine ou membre introuvable.

### 4.14 ➕ `GET /api/member/cotisations-dues`

**Nouvelle route obligatoire.** Retourne **toutes** les cotisations non payées
de l'utilisateur connecté, une ligne par tour impayé, triées de la plus
ancienne à la plus récente.

Réponse **200** :

```json
[
  {
    "tontine": "…",
    "tontineNom": "Tontine des Amies",
    "tour": 2,
    "nombreTours": 10,
    "dateEcheance": "ISO",
    "montant": 10000,
    "amende": 1000,
    "montantTotal": 11000,
    "statut": "EN_RETARD | A_PAYER",
    "peutPayer": true
  }
]
```

- `tour` = `cycleConcerne` ; `nombreTours` = `nombreMaxMembres`.
- `amende` = amende réelle due après le délai de grâce (0 sinon), calculée une
  seule fois par tour.
- `statut` = `EN_RETARD` si l'échéance + délai de grâce est dépassée, sinon
  `A_PAYER`.
- `peutPayer` = **vrai uniquement pour la plus ancienne cotisation impayée de
  chaque tontine**. Les autres lignes de la même tontine sont à `false`.
- Les tontines `ACTIVE` uniquement, membres non exclus.
- `montantTotal` est un ajout (utile au frontend), sans effet de bord.

---

## 5. Tontines (`/api/tontines`)

Toutes authentifiées. Les routes de gestion exigent `ADMIN_TONTINE` ou
`SUPER_ADMIN` (`SUPER_ADMIN` passe le contrôle de propriété).

### 5.1 `GET /api/tontines`

Découverte des tontines en recrutement. Réponse **200** : tableau de
`TontineAvecCreateur` (§ 2.5) où `statut = "EN_ATTENTE"`, trié par `createdAt`
décroissant. `createur` = `{ nom, prenom }`, `_count = { membres }`.

### 5.2 `GET /api/tontines/admin/mes-tontines`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN`.
Réponse **200** : tableau de `TontineAdmin` (§ 2.6) filtré sur
`createurId = utilisateur`, trié par `createdAt` décroissant.
`SUPER_ADMIN` voit ses propres tontines créées (pas toutes : le back-office a
`GET /api/admin/tontines` pour cela).

### 5.3 `POST /api/tontines`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN`.
Corps :

```json
{
  "nom": "…",
  "description": "… (optionnel)",
  "type": "CLASSIQUE (défaut) | INVESTISSEMENT",
  "montantCotisation": 10000,
  "jourCotisation": "LUNDI",
  "nombreMaxMembres": 10
}
```

Contraintes : `montantCotisation` entier > 0 ; `nombreMaxMembres` entier entre
2 et 100 ; `jourCotisation` dans `LUNDI..DIMANCHE`. Le taux de commission et la
fréquence hebdomadaire viennent du serveur. Le code d'invitation est généré
côté serveur (unique, 8 caractères hexadécimaux majuscules).

Réponse **201** : `TontineBase` (§ 2.4) de la tontine créée.

Atomicité : tontine + `TontineMember` `ACTIF` du créateur (`ordrePassage = 1`
provisoire) dans la même transaction. Le créateur ne peut pas demander à
rejoindre sa propre tontine.
Erreurs : 400 validation, 403 rôle/limite d'abonnement, 404 utilisateur.

### 5.4 `POST /api/tontines/rejoindre-par-code`

Corps : `{ "codeInvitation": "AB12CD34" }` (4 à 20 caractères ; la casse est
normalisée en majuscules).

Réponse **201** :

```json
{
  "message": "Demande envoyée à l’administrateur de la tontine.",
  "demandeId": "…",
  "statut": "EN_ATTENTE",
  "tontineId": "…"
}
```

Règles : tontine `EN_ATTENTE`, non complète, demandeur ≠ créateur, pas déjà
membre, pas de demande `EN_ATTENTE` en double. Une notification avec lien
`/admin-tontines?tontineId=…&demandeId=…` est créée pour le créateur.
Erreurs : 404 `Code d'invitation invalide.` ; 400 tontine démarrée/terminée,
complète, créateur ; 409 déjà inscrit ou demande déjà en attente ; 403 limite
d'abonnement expirée (cahier des charges).

### 5.5 `POST /api/tontines/:id/rejoindre`

Même comportement que § 5.4, à partir de l'identifiant.
Erreurs : 404 `Tontine introuvable.`, puis idem § 5.4.

### 5.6 `GET /api/tontines/demandes/:demandeId`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN` — mais **seul le créateur** de la
tontine peut ouvrir la demande (un SUPER_ADMIN non créateur est refusé).

Réponse **200** : `DemandeAdhesion` (§ 2.8) avec `tontine` complète et `user`
réduit, plus :

```json
{
  "dejaTraitee": false,
  "message": "Demande en attente pour « … ». Vous pouvez l'accepter ou la refuser."
}
```

Si déjà traitée : `dejaTraitee: true` et
`Cette demande a déjà été acceptée|refusée le YYYY-MM-DD. Elle n'est plus modifiable.`
Erreurs : 404, 403 `Vous n'êtes pas l'administrateur de cette tontine.`

### 5.7 `GET /api/tontines/:id/demandes`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN` (propriétaire uniquement).
Réponse **200** : tableau de `DemandeAdhesion` (avec `user`, sans `tontine`),
trié par `createdAt` décroissant.

### 5.8 `POST /api/tontines/demandes/:demandeId/accepter`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN` (propriétaire).
Réponse **200/201** :

```json
{
  "message": "Demande acceptée : le membre a rejoint la tontine.",
  "accepte": true,
  "userId": "…",
  "nomTontine": "…"
}
```

Dans une transaction verrouillée : capacité revérifiée, membre créé avec
`ordrePassage = max + 1`, demande passée à `ACCEPTEE`, notification au
demandeur. Aucune élévation de rôle.
Erreurs : 404, 403, 409 déjà traitée / déjà membre, 400 tontine démarrée ou
complète.

### 5.9 `POST /api/tontines/demandes/:demandeId/refuser`

Corps : `{ "motifRefus"?: string ≤ 300 }`

Réponse **200/201** :

```json
{
  "message": "Demande refusée.",
  "accepte": false,
  "userId": "…",
  "nomTontine": "…",
  "motif": "… | undefined"
}
```

Notification `WARNING` au demandeur avec le motif éventuel.
Erreurs : idem § 5.8 (dont 409 déjà traitée).

### 5.10 `POST /api/tontines/:id/membres/:userId/exclure`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN`.
Réponse **200/201** : `{ "message": "Membre exclu. Remboursement à la clôture de la tontine." }`

Règles : tontine non terminée, créateur non excluable, membre existant non déjà
exclu. Le membre passe `EXCLU`, ses demandes en attente sont refusées, audit
`MEMBRE_EXCLU`, notification. Les paiements de l'exclu sont bloqués ; son net
réglé (cotisations après commission + amendes) est remboursé **une seule fois**
à la clôture, via une transaction `REMBOURSEMENT` (sans commission).
Erreurs : 404 tontine/membre, 403 propriétaire, 400 terminée / créateur,
409 déjà exclu.

### 5.11 `POST /api/tontines/:id/demarrer`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN`.
Réponse **200/201** : `TontineBase` mise à jour (`statut = "ACTIVE"`,
`cycleActuel = 1`, `dateDebut`).

Règles : nombre de membres = `nombreMaxMembres` (sinon 400 avec
`Il manque des membres : X/Y inscrits.`) ; `dateDebut` = prochain
`jourCotisation` à minuit UTC, au plus tôt demain ; ordre de passage **tiré au
sort** (Fisher-Yates cryptographique) et rangs uniques 1..N ; audit
`TONTINE_DEMARRÉE`.
Erreurs : 404, 403, 400 incomplète.

### 5.12 `POST /api/tontines/:id/ajouter-membre`

Corps : `{ "userId": "…" }`
Réponse **200/201** : `{ "message": "Membre ajouté avec succès." }`

Règles : tontine `EN_ATTENTE`, non complète, utilisateur non déjà membre ;
`ordrePassage = membres + 1`.
Erreurs : 404, 403, 400 démarrée/terminée ou complète, 409 déjà membre.

### 5.13 `GET /api/tontines/:id/membres-recherchables?q=…`

Rôles : `ADMIN_TONTINE`, `SUPER_ADMIN`.
Réponse **200** : tableau (10 max) de
`{ "id", "nom", "prenom", "email", "telephone" }`, exclusion des membres déjà
inscrits, recherche insensible à la casse sur nom/prénom/email/téléphone.

---

## 6. Paiements (`/api/payments`)

### 6.1 `POST /api/payments/webhook/:provider` — public (HMAC)

`provider` ∈ `WAVE | ORANGE_MONEY | PAYTECH | PAYDUNYA` (casse normalisée en
majuscules).

Corps brut : payload du provider (JSON). En-têtes de signature acceptés :
`x-signature`, `wave-signature`, `x-paytech-signature`, `signature`.
Formats : `<hex>`, `sha256=<hex>`, `v1=<hex>`, `t=<secs>,v1=<hex>`.

Contrôles, dans l'ordre :
1. HMAC-SHA256 sur le **corps brut**, comparaison à temps constant ;
2. timestamp (`payload.timestamp` ou `payload.date`) à ± 5 min ;
3. nonce (`payload.nonce` / `event_id` / `id`) anti-replay dans Redis ;
4. `referenceInterne` présente (`reference` / `reference_interne` /
   `client_reference` / `ref_command`) ;
5. `PendingPayment` existant, non déjà traité, même provider ;
6. statut (`statut` / `status` / `state`) dans
   `SUCCESS, success, REUSSIE, PAID, paid` pour un succès.

Réponses **200** :

| Cas | Corps |
|---|---|
| cotisation confirmée | `{ "received": true, "statut": "REUSSIE", "type": "COTISATION" }` |
| passage admin confirmé | `{ "received": true, "statut": "REUSSIE", "type": "PASSAGE_ADMIN" }` |
| échec provider | `{ "received": true, "statut": "ECHOUEE" }` |
| nonce déjà vu | `{ "received": true, "message": "Webhook déjà reçu (nonce)." }` |
| déjà traité | `{ "received": true, "message": "Webhook déjà traité." }` |

Erreurs : 400 signature invalide (`Signature de webhook invalide.`), webhook
trop ancien (`Webhook trop ancien (rejeu probable).`), référence manquante,
paiement introuvable, provider incohérent, cotisation incomplète.

Aucune validation sur la base du retour navigateur ni d'un montant envoyé par
le client. Idempotence garantie par `PendingPayment` + verrou transactionnel.

---

## 7. Abonnements (`/api/subscriptions`)

Authentifié. `changer-plan`, `renouveler`, `annuler` exigent
`ADMIN_TONTINE` ou `SUPER_ADMIN`.

### 7.1 `GET /api/subscriptions`

Réponse **200** : `Subscription` (§ 2.11). Sans ligne en base (MEMBER),
réponse synthétique :

```json
{ "id": "gratuit", "userId": "…", "plan": "GRATUIT", "prixMensuel": 0,
  "dateDebut": "ISO", "dateFin": null, "actif": true, "enEssai": false }
```

### 7.2 `GET /api/subscriptions/plans`

Réponse **200** : `Grille` (§ 2.12). Les six champs historiques sont
**toujours présents** pour le frontend actuel.

### 7.3 `POST /api/subscriptions/changer-plan`

Corps : `{ "plan": "GRATUIT | STANDARD | PREMIUM" }` ➕ `"periodicite"?: "MENSUEL | ANNUEL"` (défaut `MENSUEL`).

Réponse **200/201** : `Subscription` (§ 2.11).

Règles du cahier des charges (voir § 9.2 pour l'écart avec NestJS) :
- MEMBER : essai gratuit 6 mois, 2 tontines ; ensuite 500 F/mois ou 5 000 F/an.
- ADMIN_TONTINE : essai gratuit 6 mois, 3 tontines ; ensuite 1 500 F/mois ou
  10 000 F/an.
- SUPER_ADMIN : gratuit, illimité.
- Un seul essai par utilisateur ; changement de plan sérialisé par verrou.
- Après expiration sans abonnement : les tontines en cours continuent, mais
  création et adhésion à de nouvelles tontines sont refusées.

Mapping de compatibilité frontend : `STANDARD` = formule mensuelle,
`PREMIUM` = formule annuelle ; `prixStandardFcfa` / `prixPremiumFcfa` exposent
le tarif correspondant au rôle de l'utilisateur.

Erreurs : 400 plan invalide ou paiement réel indisponible, 403 MEMBER,
409 essai déjà utilisé.

### 7.4 `POST /api/subscriptions/renouveler`

Réponse **200/201** : `Subscription`.
Règles : refuse le plan gratuit (`Le plan gratuit n’a pas besoin d’être renouvelé.`) ;
refuse tout renouvellement sans paiement confirmé par une passerelle
(`Le renouvellement nécessite un paiement confirmé par une passerelle réelle.`) ;
404 si aucun abonnement.

### 7.5 `POST /api/subscriptions/annuler`

Réponse **200/201** : `Subscription` avec `actif = false`,
`dateFin = maintenant`, `enEssai = false`. Audit `ABONNEMENT_ANNULÉ`.
Erreurs : 404 `Aucun abonnement trouvé.`

---

## 8. Back-office (`/api/admin`)

Réservé à `SUPER_ADMIN` (contrôleur entier). Les routes de suspension
respectent la protection du principal (§ 9.4).

### 8.1 `GET /api/admin/dashboard?dateDebut=ISO&dateFin=ISO`

Réponse **200** :

```json
{
  "periode": { "dateDebut": "ISO | null", "dateFin": "ISO | null" },
  "chiffreAffaires": { "total": 0, "commissions": 0, "abonnements": 0 },
  "gmv": { "montantTotal": 0, "nombreTransactions": 0 },
  "utilisateurs": { "total": 0, "bloques": 0 },
  "tontinesActives": 0
}
```

- CA = somme des `COMMISSION` réussies (`montantCommission`) + `ABONNEMENT`
  réussies (`montantBrut`) sur la période.
- GMV = somme des `COTISATION` réussies (`montantBrut`) + leur nombre.

### 8.2 `GET /api/admin/dashboard/revenue-timeseries?dateDebut&dateFin`

Réponse **200** : `{ "data": [ { "date": "YYYY-MM-DD", "commissions": 0, "abonnements": 0 } ] }`,
agrégé par jour, trié par date croissante.

### 8.3 `GET /api/admin/users?page=1&limit=20&search=…`

Réponse **200** :

```json
{ "data": [ { "…UserAdmin": true } ], "total": 0, "page": 1, "limit": 20 }
```

`page` entier ≥ 1, `limit` entier 1..100 (sinon 400). `search` porte sur
nom/prénom/email (insensible à la casse) et téléphone.

### 8.4 `PATCH /api/admin/users/:id/block`

Réponse **200** :

```json
{
  "message": "Utilisateur x@y.sn bloqué avec succès.",
  "user": { "id": "…", "email": "…", "role": "…", "estPrincipal": false, "isBlocked": true }
}
```

Audit `USER_BLOCKED` (type `SUPER_ADMIN_SUSPENDU` ou `UTILISATEUR_BLOQUE`).
Erreurs : 404, 403 auto-suspension / principal / SUPER_ADMIN non principal.

### 8.5 `PATCH /api/admin/users/:id/unblock`

Même forme, `isBlocked = false`, message `débloqué`, audit `USER_UNBLOCKED`.

### 8.6 `GET /api/admin/tontines`

Réponse **200** : tableau (100 max, `createdAt` décroissant) de `TontineBase` +
`createur {id, nom, prenom, email}` + `_count {membres, transactions}`.

### 8.7 `POST /api/admin/tontines/:id/avertir-suppression`

➕ Alias obligatoire : `POST /api/admin/tontines/:id/avertir`
(le frontend appelle `/avertir`, le NestJS expose `/avertir-suppression`).

Réponse **200** :

```json
{ "suppressionDemandeeAt": "ISO", "delaiJours": 7, "supprimableLe": "ISO" }
```

Règles : date l'avertissement une seule fois (idempotent), notifie créateur et
membres (`WARNING`), audit `TONTINE_SUPPRESSION_AVERTIE`. Le délai vient de la
configuration (`DELAI_AVERTISSEMENT_SUPPRESSION_JOURS`, défaut 7).
Erreurs : 404.

### 8.8 `POST /api/admin/tontines/:id/supprimer`

Réponse **200** : `{ "message": "Tontine supprimée." }`

Règles : avertissement préalable obligatoire (400 sinon) ; délai écoulé (400
avec la date) ; **aucun argent engagé** (aucune transaction `EN_ATTENTE` ou
`REUSSIE`, aucun `PendingPayment` en attente, aucune amende) sinon 400.
Suppression transactionnelle des données liées puis de la tontine ;
notifications aux destinataires ; audit `TONTINE_SUPPRIMEE`.
Erreurs : 404, 400.

### 8.9 ➕ `GET /api/admin/audit?page=1&limit=20&action=…&acteurId=…`

Le NestJS écrit `AuditLog` mais n'expose **aucune route de lecture** ; le
cahier des charges demande un journal d'audit.

Réponse **200** :

```json
{
  "data": [
    { "id": "…", "action": "USER_BLOCKED", "cible": "…", "details": "{…}", "acteurId": "…", "createdAt": "ISO" }
  ],
  "total": 0,
  "page": 1,
  "limit": 20
}
```

---

## 9. Règles métier qui conditionnent les réponses

### 9.1 Argent et arrondis

- Montants en **entiers FCFA** (`PositiveBigIntegerField`), jamais de float.
- Taux stockés en points de base entiers ; calcul :
  `commission = montant × taux_bp // 10000` (division entière = arrondi
  inférieur), via **un seul utilitaire**.
- Commission prélevée **par cotisation** (3 % par défaut, paramétrable), jamais
  sur une amende ni sur un versement (0 % à la distribution).
- Amende = 10 % de la cotisation due après 24 h de grâce, **une seule fois**
  par tour, versée intégralement au bénéficiaire du tour, sans commission.
- Toute opération d'argent : `transaction.atomic()` +
  `select_for_update()` ; le montant est lu en base, jamais dans la requête.

### 9.2 Abonnements — grille cible (cahier des charges)

| Rôle | Essai gratuit | Limite pendant l'essai | Ensuite |
|---|---|---|---|
| MEMBER | 6 mois | 2 tontines | 500 F/mois ou 5 000 F/an |
| ADMIN_TONTINE | 6 mois | 3 tontines | 1 500 F/mois ou 10 000 F/an |
| SUPER_ADMIN | — | illimité, gratuit | gratuit |

Le frontend ne connaît que `GRATUIT`, `STANDARD`, `PREMIUM` : `STANDARD` est
mappé sur la formule mensuelle, `PREMIUM` sur l'annuelle, avec un prix
dépendant du rôle. La grille historique (1 tontine, 5 000/15 000, essai 14 j)
est **remplacée** ; c'est un écart volontaire, indiqué en § 10.

### 9.3 Arriéré

- La plus ancienne cotisation impayée se règle **d'abord**.
- Un paiement d'un tour plus récent est refusé 409 tant qu'un tour plus ancien
  est impayé (contrôle serveur, pas seulement affichage).
- L'amende n'est créée qu'au règlement de l'arriéré, une seule fois
  (contrainte d'unicité `(tontineMember, cycleConcerne)`).
- Un membre `EN_RETARD` redevient `ACTIF` après régularisation du tour courant.

### 9.4 Gouvernance SUPER_ADMIN

- 3 maximum (configurable), vérifié dans une transaction verrouillée.
- **Aucune route API** ne promeut en SUPER_ADMIN : seule une commande de
  gestion ou le seed le fait.
- Un seul principal (`estPrincipal`), désigné par
  `SUPER_ADMIN_PRINCIPAL_EMAIL`, protégé par un index unique partiel.
- Le principal ne peut être ni modifié, ni suspendu, ni rétrogradé, ni supprimé
  par un autre compte ; lui seul suspend/réactive un autre SUPER_ADMIN.
- Chaque création/désignation/suspension est auditée.

### 9.5 Notifications

- Notification in-app à chaque événement (demande, acceptation/refus, amende,
  versement, remboursement, avertissement/suppression, blocage…).
- Tâche quotidienne à **8 h** : rappel la veille, le jour de l'échéance, puis
  passage `EN_RETARD` et rappel après le délai de grâce. Rappels idempotents
  (jamais deux fois le même titre+message).
- Contacts support : `SUPPORT_1..3_NAME` / `_PHONE`, jamais de numéro réel dans
  le dépôt.

### 9.6 Dates UTC

- `dateDebut` = prochain `jourCotisation` à minuit UTC, au plus tôt demain.
- Échéance du tour N = `dateDebut + (N − 1) × 7 jours`.
- Aucun calcul en heure locale.

---

## 10. Écarts assumés entre NestJS et Django

| # | Sujet | NestJS (référence) | Django (cible) | Raison |
|---|---|---|---|---|
| 1 | Auth | JWT `Authorization` | session cookie + CSRF | exigence de sécurité |
| 2 | `/member/tontines` | sans `cycleCourantPaye`, `nombreTours` ; `prochainEcheance` décalée dans le futur | champs ajoutés ; échéance réelle du tour | exigence phases 7 |
| 3 | `/member/tontines/:id/payer` | à HEAD : `EN_ATTENTE`, ne finalise plus | simulation = webhook, finalise et renvoie la transaction | exigence phase 6 + régression HEAD |
| 4 | Arriéré | seul le tour `cycleActuel − 1` est examiné | toutes les cotisations impayées, la plus ancienne d'abord | exigence phases 5/7 |
| 5 | `/member/cotisations-dues` | absent | ajouté | exigence phase 7 |
| 6 | `/transactions` | `/member/transactions` seulement | alias `/api/transactions` + `tontineNom` | exigence phase 7 |
| 7 | `/member/demandes` | `tontine` peut être `null` | jamais `null` | exigence phase 7 |
| 8 | Abonnements | GRATUIT 1 tontine / STANDARD 5 000 / PREMIUM 15 000 / essai 14 j | grille § 9.2 (6 mois, 2/3 tontines, 500/5 000 et 1 500/10 000) | exigence phase 7 |
| 9 | 2FA SUPER_ADMIN | absente | TOTP obligatoire | exigence phase 3 |
| 10 | CSRF/logout | absents | ajoutés | session Django |
| 11 | Webhooks | header de signature, HMAC, anti-replay | identique (HMAC du corps brut, `compare_digest`, nonce Redis) | aucune régression |
| 12 | `/admin/tontines/:id/avertir` | route `avertir-suppression` | les deux routes | bug frontend existant |
| 13 | Journal d'audit | écriture seulement | + `GET /admin/audit` | exigence phase 7 |
| 14 | IDs | cuid | UUID en chaîne | équivalent fonctionnel |
| 15 | Montants JSON | parfois chaînes (`Decimal`) | toujours entiers | exigence FCFA entiers, compatible frontend |

---

## 11. Ce que le frontend consomme réellement

| Page / composant | Routes appelées |
|---|---|
| `login` | `POST /api/auth/login` |
| `register` | `POST /api/auth/register` |
| `verify-otp` | `POST /api/auth/verify-otp`, `POST /api/auth/resend-otp` |
| `MemberDashboard` | `GET /api/member/tontines`, `GET /api/member/tontines/:id`, `GET /api/member/transactions`, `GET /api/tontines`, `GET /api/member/demandes`, `GET /api/member/devenir-admin/tarif`, `POST /api/member/devenir-admin`, `POST /api/member/devenir-admin/confirmer`, `POST /api/tontines`, `POST /api/tontines/rejoindre-par-code`, `POST /api/tontines/:id/rejoindre`, `POST /api/member/tontines/:id/payer` |
| `tontines/[id]` | `GET /api/member/tontines/:id`, `GET /api/member/tontines`, `POST /api/member/tontines/:id/payer` |
| `transactions` | `GET /api/member/transactions` |
| `profil` | `GET/PATCH /api/member/profil`, `GET /api/subscriptions/plans`, `POST /api/subscriptions/changer-plan`, `POST /api/subscriptions/renouveler`, `GET /api/member/devenir-admin/tarif`, `POST /api/member/devenir-admin`, `POST /api/member/devenir-admin/confirmer` |
| `join/[code]` | `POST /api/tontines/rejoindre-par-code` |
| `admin-tontines` | `GET /api/tontines/admin/mes-tontines`, `GET /api/tontines/demandes/:id`, `POST /api/tontines`, `POST /api/tontines/:id/demarrer`, `POST /api/tontines/demandes/:id/accepter|refuser`, `POST /api/tontines/:id/membres/:userId/exclure` |
| `admin/dashboard` | `GET /api/admin/dashboard`, `GET /api/admin/dashboard/revenue-timeseries`, `GET /api/admin/users`, `GET /api/admin/tontines`, `POST /api/admin/tontines/:id/avertir|supprimer` |
| `admin/UsersTable` | `PATCH /api/admin/users/:id/block|unblock` |
| `NotificationsBell` / `NotificationsSection` | `GET /api/member/notifications`, `POST /api/member/notifications/:id/lu` |
| `SupportButton` | `GET /api/member/support-contacts` |
| `lib/api.ts` | `GET /api/member/profil` (rôle serveur) |

---

## 12. Hors contrat / non exposé

- Aucune route de promotion, rétrogradation ou suppression d'un SUPER_ADMIN.
- Aucune route de lecture ou d'écriture directe des `PendingPayment`.
- Aucun endpoint n'accepte `role`, `estPrincipal`, `isBlocked`, `statut`,
  `montant`, `montantCommission`, `montantNet` en écriture.
- Les webhooks ne sont jamais authentifiés par session ; uniquement par HMAC.
- Les paiements ne sont jamais validés à partir du retour navigateur.
