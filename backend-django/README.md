# Backend Django — tontine-saas

Backend Django 5 + Django REST Framework, PostgreSQL et Redis. Il expose le
contrat décrit dans [`../docs/contrat-api.md`](../docs/contrat-api.md) sur le
port **8000**, avec des routes `/api/*` **sans slash final**.

## Prérequis

- Python 3.12 ou plus récent (testé avec Python 3.14 et Django 5.2.19).
- PostgreSQL (le `docker-compose.yml` racine fournit le serveur sur le port
  5433).
- Redis (port 6379).

## Installation locale

```powershell
# Depuis backend-django/
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Éditez .env : DJANGO_SECRET_KEY (50 caractères minimum), DATABASE_URL, etc.
```

> **Développement local en HTTP.** `.env.example` cible la production (HTTPS
> obligatoire). Pour tester sur `http://localhost:8000`, décommentez dans `.env` :
> `DJANGO_DEBUG=True`, `SECURE_SSL_REDIRECT=False`, `SESSION_COOKIE_SECURE=False`,
> `CSRF_COOKIE_SECURE=False` et `SECURE_HSTS_SECONDS=0`.
>
> Le frontend Next.js redirige `/api/*` vers `http://localhost:8000/api/*` par
> défaut (`API_URL`) ; `CSRF_TRUSTED_ORIGINS` contient déjà
> `http://localhost:3000`.

Créez la base Django sur le serveur PostgreSQL existant (une base neuve, sans
toucher à celle du NestJS) :

```powershell
docker exec tontine-saas-db psql -U tontine -c "CREATE DATABASE tontine_saas_django;"
```

Vérifiez la configuration et les services :

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py verifier_services
```

Démarrage :

```powershell
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

> Le modèle utilisateur personnalisé (`accounts.User`) est créé par la
> migration `accounts.0001_initial`. Appliquez les migrations sur une base
> **neuve** : ne réutilisez pas la base du NestJS.

```powershell
.\.venv\Scripts\python.exe manage.py migrate
```

## SUPER_ADMIN (seed/CLI uniquement)

Aucune route HTTP ne peut élever un compte en `SUPER_ADMIN`. Le seul chemin est
la commande suivante, exécutée hors serveur :

```powershell
$env:SUPER_ADMIN_PASSWORD = "un-mot-de-passe-fort"
$env:SUPER_ADMIN_PRINCIPAL_EMAIL = "admin@exemple.com"
.\.venv\Scripts\python.exe manage.py creer_super_admin admin@exemple.com
```

- `MAX_SUPER_ADMINS` (ou `nombre_max_super_admins` en base) plafonne les
  créations ; la vérification est sérialisée par un verrou consultatif
  PostgreSQL.
- Un seul compte peut être principal (`est_principal`), protégé par un index
  unique partiel. Le principal ne peut être ni rétrogradé, ni suspendu, ni
  réactivé par un autre compte ; lui seul gère les autres SUPER_ADMIN.
- Chaque création/désignation et chaque blocage/déblocage est journalisé dans
  `audit_logs`.
- La commande initialise la 2FA TOTP du compte et affiche une URL
  `otpauth://` à scanner. Le secret n'est affiché qu'à la création.

## Authentification (`/api/auth`)

Routes publiques : `POST /register`, `POST /verify-otp`, `POST /resend-otp`,
`POST /login`, `GET /csrf`. Routes authentifiées : `POST /logout`,
`POST /2fa/setup`, `POST /2fa/confirm`, `POST /2fa/disable`.

- L'inscription crée toujours un `MEMBER` non vérifié. Un code à 6 chiffres est
  envoyé par email (backend console en développement, `mail.outbox` en test).
- OTP : TTL 5 minutes, 5 tentatives / 15 minutes, 60 secondes entre deux
  renvois, 3 renvois / heure.
- Connexion : 5 tentatives / 15 minutes par email, message identique pour un
  email inconnu et un mot de passe faux. Un compte bloqué ou non vérifié est
  refusé.
- `POST /login` ouvre une session Django (`sessionid`, `HttpOnly`, `Secure`,
  `SameSite=Lax`) et renvoie `accessToken: null` pour rester compatible avec le
  frontend. Les écritures authentifiées exigent l'en-tête `X-CSRFToken` fourni
  par `GET /api/auth/csrf`.
- Un `SUPER_ADMIN` doit fournir `codeTotp` en plus du mot de passe ; sinon la
  réponse est 401 avec `code: "2FA_REQUIRED"`, puis `"2FA_INVALIDE"` si le code
  est faux. La désactivation de la 2FA lui est interdite (403).

## Tontines (`/api/tontines`)

Routes authentifiées (session Django + CSRF) :

| Méthode | Route | Accès |
| --- | --- | --- |
| `GET` | `/api/tontines` | découverte des tontines `EN_ATTENTE` |
| `POST` | `/api/tontines` | `ADMIN_TONTINE` / `SUPER_ADMIN` |
| `GET` | `/api/tontines/admin/mes-tontines` | administrateur |
| `POST` | `/api/tontines/rejoindre-par-code` | tout compte connecté |
| `POST` | `/api/tontines/{id}/rejoindre` | tout compte connecté |
| `GET` | `/api/tontines/{id}/demandes` | propriétaire uniquement |
| `GET` | `/api/tontines/demandes/{id}` | propriétaire uniquement |
| `POST` | `/api/tontines/demandes/{id}/accepter` | propriétaire uniquement |
| `POST` | `/api/tontines/demandes/{id}/refuser` | propriétaire uniquement |
| `POST` | `/api/tontines/{id}/membres/{userId}/exclure` | propriétaire ou Super-Admin |
| `POST` | `/api/tontines/{id}/demarrer` | propriétaire ou Super-Admin |
| `POST` | `/api/tontines/{id}/ajouter-membre` | propriétaire ou Super-Admin |
| `GET` | `/api/tontines/{id}/membres-recherchables` | propriétaire ou Super-Admin |

- Création réservée aux administrateurs ; un `MEMBER` est refusé même avec un
  abonnement. Le contrôle d'abonnement est serveur (`peut_creer_tontine`) :
  essai `GRATUIT` limité (2 tontines `MEMBER`, 3 `ADMIN_TONTINE`), formules
  `STANDARD`/`PREMIUM` illimitées, `SUPER_ADMIN` toujours autorisé.
- Le créateur devient membre d'office (rang 1, `ACTIF`) dans la même
  transaction ; un code d'invitation 8 hexadécimales est généré.
- La fréquence est toujours `HEBDOMADAIRE` et la commission vient des paramètres
  plateforme : ces valeurs du corps de requête sont ignorées.
- Toute adhésion passe par une **demande**. Le demandeur est notifié de la
  décision, le propriétaire de chaque nouvelle demande. Accepter attribue le
  rang suivant ; une demande déjà traitée renvoie 409.
- `lireDemande` et `listerDemandes` n'accordent aucun contournement
  Super-Admin : seul le créateur de la tontine y accède.
- Le démarrage exige exactement `nombreMaxMembres` membres, tire l'ordre de
  passage au sort (Fisher-Yates) et fixe `dateDebut` au prochain jour de
  cotisation à minuit UTC (au plus tôt demain), avec `cycleActuel = 1`.
- L'exclusion passe le membre en `EXCLU`, refuse les demandes en attente,
  journalise `MEMBRE_EXCLU` et notifie l'intéressé. Le créateur ne peut pas
  être exclu.
- Les montants sont des entiers FCFA (`PositiveBigIntegerField`) ; les dates
  sont renvoyées en ISO 8601 UTC suffixé `Z`.

## Règles financières

Les calculs sont centralisés dans `apps/core/money.py` et `apps/core/finances.py`
(utilitaire d'arrondi unique), les écritures dans `apps/payments/services.py`.
Les routes de paiement sont décrites plus bas ; le montant est toujours relu en
base.

- Commission : `montant × taux_points_base // 10000`, prélevée **par
  cotisation**, arrondie à l'entier inférieur ; une transaction `COTISATION`
  (`montantNet = brut - commission`) et une transaction `COMMISSION` miroir
  sont créées. Aucune commission sur une amende ni sur un versement.
- Amende : 10 % de la cotisation **due**, uniquement après
  `échéance + délaiGraceHeures` (strictement au-delà), une seule fois par
  `(membre, cycle)` grâce à la contrainte `unique_amende_par_membre_et_cycle`.
  Elle est versée au bénéficiaire du tour en cours.
- Arriéré : **toutes** les cotisations impayées sont prises en compte, la plus
  ancienne d'abord (durcissement par rapport au NestJS qui ne regardait que le
  tour précédent). Payer un tour plus récent renvoie 409.
- Clôture : dès que tous les participants ont payé le tour, la cagnotte versée
  est la somme des `montantNet` des cotisations **et** amendes du cycle, sans
  filtre sur le membre. Dernier cycle → `TERMINEE`, sinon `cycleActuel + 1`.
- Remboursement : à la clôture, chaque membre exclu reçoit une seule transaction
  `REMBOURSEMENT` (net de ses cotisations et amendes, sans commission,
  `provider = VIREMENT`).
- Toute opération d'argent est dans `transaction.atomic()` avec
  `select_for_update()` sur la tontine puis le membre. Les taux sont relus dans
  `ParametresPlateforme` à chaque paiement ; les surcharges d'environnement
  `TAUX_COMMISSION_POINTS_BASE`, `TAUX_AMENDE_POINTS_BASE`,
  `DELAI_GRACE_HEURES` et `FRAIS_PASSAGE_ADMIN` sont validées (entiers).
- `verifier_echeances_et_relancer(maintenant)` envoie les rappels idempotents
  (veille / jour même / retard) et passe les membres en `EN_RETARD` après le
  délai de grâce ; la tâche planifiée de 8 h est branchée via Celery beat.

## Paiements et webhooks

- `apps/payments/signature.py` porte `verifierHmacSha256` : HMAC-SHA256 sur le
  **corps brut**, comparaison à temps constant, formats `<hex>` / `sha256=` /
  `v1=` / `t=<secs>,v1=` et anti-replay à ± 5 minutes.
- `apps/payments/providers.py` reproduit les quatre providers (WAVE,
  ORANGE_MONEY, PAYTECH, PAYDUNYA). Comme dans le NestJS, l'initiation est
  simulée (aucun appel HTTP sortant) ; PayTech vérifie aussi
  `api_key_sha256`. Les secrets sont lus dans la configuration.
- `apps/payments/services.py` ajoute `initier_passage_admin`,
  `confirmer_passage_admin` et `traiter_webhook`. Le rôle n'est modifié
  qu'après confirmation ; transaction, `PendingPayment`, rôle, abonnement
  gratuit et audit sont atomiques et idempotents. Les nonces webhook sont
  mémorisés dans le cache (`webhook:nonce:<provider>:<nonce>`, 5 min).
- Routes : `POST /api/member/tontines/:id/payer`, `GET
  /api/member/devenir-admin/tarif`, `POST /api/member/devenir-admin`, `POST
  /api/member/devenir-admin/confirmer` et `POST
  /api/payments/webhook/:provider` (public, HMAC uniquement).
- `PAYMENTS_MODE=simulation` finalise immédiatement et renvoie la transaction ;
  `live` crée un `PendingPayment` confirmé uniquement par webhook. Le montant
  vient toujours de la base, jamais du corps de requête.
- Tests ajoutés : `tests/test_signature.py`, `tests/test_passage_admin.py`,
  `tests/test_paiements_webhook.py`, `tests/test_payer_api.py`.

## Espace membre (`/api/member`)

| Méthode | Route | Contenu |
| --- | --- | --- |
| `GET` | `/api/member/profil` | profil complet du compte connecté |
| `PATCH` | `/api/member/profil` | nom, prénom, téléphone (champs explicites) |
| `GET` | `/api/member/tontines` | tontines du membre avec `codeInvitation`, `cycleCourantPaye`, `nombreTours`, `arriere` réel et `prochainEcheance` |
| `GET` | `/api/member/tontines/{id}` | détail, membres et ordre de passage |
| `GET` | `/api/member/transactions` | historique ; alias `GET /api/transactions` avec `tontineNom` |
| `GET` | `/api/member/demandes` | demandes envoyées ; `tontine` n'est jamais `null` |
| `GET` | `/api/member/cotisations-dues` | toutes les cotisations impayées, de la plus ancienne à la plus récente ; `peutPayer` vrai uniquement pour la plus ancienne de chaque tontine |
| `GET` | `/api/member/notifications` | notifications in-app |
| `POST` | `/api/member/notifications/{id}/lu` | marque une notification comme lue |
| `GET` | `/api/member/support-contacts` | contacts `SUPPORT_1..3_*` avec lien `wa.me` |

## Abonnements (`/api/subscriptions`)

| Méthode | Route | Contenu |
| --- | --- | --- |
| `GET` | `/api/subscriptions` | abonnement courant (synthétique `GRATUIT` sans ligne) |
| `GET` | `/api/subscriptions/plans` | grille effective, surcharges d'environnement incluses |
| `POST` | `/api/subscriptions/changer-plan` | `MEMBER` interdit ; un seul essai gratuit de 180 jours |
| `POST` | `/api/subscriptions/renouveler` | refuse sans paiement confirmé par une passerelle |
| `POST` | `/api/subscriptions/annuler` | désactivation immédiate |

- Grille cible : `MEMBER` 500 F/mois ou 5 000 F/an (2 tontines en essai),
  `ADMIN_TONTINE` 1 500 F/mois ou 10 000 F/an (3 tontines), `SUPER_ADMIN`
  gratuit et illimité. `STANDARD` = mensuel, `PREMIUM` = annuel.
- Surcharges `PRIX_*_FCFA`, `LIMITE_TONTINES_*`, `DUREE_*` lues dans
  l'environnement, validées en entiers ; les variables par rôle priment sur les
  variables génériques.
- Après expiration, les tontines en cours continuent mais aucune création ni
  adhésion nouvelle n'est acceptée (`peut_creer_tontine`,
  `peut_rejoindre_tontine`).

## Back-office (`/api/admin`)

| Méthode | Route | Accès |
| --- | --- | --- |
| `GET` | `/api/admin/dashboard` | `SUPER_ADMIN` (agrégats, GMV) |
| `GET` | `/api/admin/dashboard/revenue-timeseries` | `SUPER_ADMIN` |
| `GET` | `/api/admin/users` | `SUPER_ADMIN` (pagination, recherche) |
| `PATCH` | `/api/admin/users/{id}/block` | `SUPER_ADMIN` |
| `PATCH` | `/api/admin/users/{id}/unblock` | `SUPER_ADMIN` |
| `GET` | `/api/admin/tontines` | `SUPER_ADMIN` |
| `POST` | `/api/admin/tontines/{id}/avertir-suppression` | avertissement idempotent (alias `/avertir`) |
| `POST` | `/api/admin/tontines/{id}/supprimer` | après 7 jours, jamais avec de l'argent engagé |
| `GET` | `/api/admin/audit` | journal d'audit filtrable |

## Notifications et tâches planifiées

- `apps/notifications/tasks.py` expose la tâche Celery
  `notifications.taches.verifier_echeances`, planifiée à **8 h UTC** par
  `config/celery.py`.
- Sans worker, la commande de repli applique exactement la même logique :

```powershell
.\.venv\Scripts\python.exe manage.py verifier_echeances
```

- Worker et beat :

```powershell
.\.venv\Scripts\celery.exe -A config worker -l INFO
.\.venv\Scripts\celery.exe -A config beat -l INFO
```

- Les rappels sont idempotents (titre + message) : un second passage le même
  jour ne crée pas de doublon.

## Rattrapage du créateur-membre

Si une tontine a été créée avant la règle « le créateur est membre d'office »,
la commande additive et idempotente la complète sans toucher aux cycles en
cours :

```powershell
.\.venv\Scripts\python.exe manage.py rattraper_createur_membre
```

Seules les tontines `EN_ATTENTE` au cycle 1 reçoivent le membre `ACTIF` ; les
autres sont signalées dans `audit_logs`
(`RATTRAPAGE_CREATEUR_CYCLE_EN_COURS`) sans modification.

## Tests et qualité

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m bandit -c pyproject.toml -r apps config manage.py
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt
.\.venv\Scripts\python.exe manage.py check --deploy
```

Les tests utilisent `config.settings_test` :
- même base PostgreSQL (base de test dédiée), **aucun repli SQLite** ;
- cache local en mémoire pour ne pas dépendre de Redis ;
- redirections HTTPS désactivées pour le client de test.

## Sécurité déjà en place

- `DJANGO_SECRET_KEY` obligatoire (50 caractères minimum), `DEBUG=False` par
  défaut.
- PostgreSQL imposé : toute autre URL (SQLite incluse) fait échouer le
  démarrage.
- Argon2 en premier, validateurs de mot de passe Django.
- Session `HttpOnly`, `Secure`, `SameSite=Lax` ; CSRF actif avec jeton lisible
  par le frontend ; 403 JSON en cas d'échec CSRF.
- Redirection HTTPS, HSTS, `nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: same-origin` en production.
- DRF : `IsAuthenticated` par défaut, session Django uniquement, throttling
  anonyme/authentifié, parseur JSON uniquement, erreurs au format NestJS.
- `manage.py check --deploy` sans avertissement.

## Structure

```
backend-django/
├── config/              # settings, URLs, Celery, WSGI/ASGI, settings de test
├── apps/
│   ├── core/            # santé, erreurs, auth session, paramètres plateforme
│   ├── accounts/        # utilisateur UUID, rôles, OTP/session, 2FA, gouvernance
│   ├── tontines/        # tontines, membres, demandes, commande de rattrapage
│   ├── payments/        # transactions, amendes, paiements en attente
│   ├── subscriptions/   # abonnements et grille tarifaire
│   ├── notifications/   # notifications in-app, tâche 8 h
│   ├── audit/           # journal d'audit
│   ├── member/          # routes /api/member
│   └── backoffice/      # routes /api/admin
├── tests/
└── docs/                # contrat et parité (à la racine du dépôt)
```
