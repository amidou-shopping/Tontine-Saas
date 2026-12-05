# Tontine SaaS — MVP

Application complète de gestion de tontines : back-office Super-Admin,
dashboard membre, authentification par OTP, cotisations hebdomadaires à jour
choisi, règles financières atomiques (commission, amendes, arriéré),
gouvernance des rôles, abonnements SaaS, notifications et paiements simulés
(Wave / Orange Money / PayTech / PayDunya).

Le backend de référence est **Django 5 + Django REST Framework**.
Le dossier `backend/` (NestJS et essais FastAPI) est conservé comme
spécification historique : il n'est plus utilisé ni maintenu. Les dossiers
`backend/` et l'ancien code FastAPI ne doivent pas être modifiés.

## Stack

| Composant | Technologie | Port |
|---|---|---|
| Frontend | Next.js 16 (App Router), React 19 | 3000 |
| Backend | Django 5 + DRF, PostgreSQL | 8000 |
| Base de données | PostgreSQL 16 (Docker) | 5433 |
| Cache / files | Redis 7 (Docker) | 6379 |
| Tâches planifiées | Celery + Celery beat (8 h UTC) | — |

Les montants sont des **entiers FCFA** (`PositiveBigIntegerField`), jamais des
flottants. Toute opération d'argent s'exécute dans `transaction.atomic()` avec
`select_for_update()` et relit le montant en base.

## Structure

```
tontine-saas/
├── docker-compose.yml          # PostgreSQL (5433) + Redis (6379)
├── backend-django/             # API Django officielle (port 8000)
│   ├── config/                 # settings, URLs, Celery, WSGI/ASGI
│   ├── apps/
│   │   ├── accounts/           # utilisateur UUID, OTP, session, 2FA, rôles
│   │   ├── tontines/           # tontines, membres, demandes, cycles
│   │   ├── payments/           # transactions, amendes, webhooks HMAC
│   │   ├── subscriptions/      # abonnements et grille tarifaire
│   │   ├── member/             # routes /api/member
│   │   ├── backoffice/         # routes /api/admin
│   │   ├── notifications/      # notifications in-app, tâche 8 h
│   │   └── audit/              # journal d'audit
│   ├── tests/                  # 219 tests pytest
│   └── .env.example
├── frontend/                   # Next.js (port 3000)
│   ├── app/                    # pages login, register, dashboard, admin…
│   ├── components/
│   ├── lib/api.ts              # fetch session Django + CSRF
│   └── next.config.js          # rewrite /api/* → Django
├── backend/                    # historique NestJS/FastAPI — ne pas utiliser
└── docs/
    ├── contrat-api.md          # contrat des routes et codes d'erreur
    └── parite-tests.md         # parité Jest → pytest
```

## Démarrage rapide (Windows / PowerShell)

### 1. PostgreSQL + Redis

```powershell
# À la racine du dépôt, créez un .env local (ignoré par Git) :
"POSTGRES_PASSWORD=changez-moi`nREDIS_PASSWORD=changez-moi" | Set-Content .env
docker compose up -d

# Base dédiée au backend Django (ne réutilisez pas une base existante)
docker exec tontine-saas-db psql -U tontine -c "CREATE DATABASE tontine_saas_django;"
```

### 2. Backend Django

```powershell
cd backend-django
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Éditez `backend-django/.env` :

- `DJANGO_SECRET_KEY` : 50 caractères minimum, générée localement.
- `DATABASE_URL=postgresql://tontine:MOT_DE_PASSE@localhost:5433/tontine_saas_django`
- `REDIS_URL=redis://:MOT_DE_PASSE_REDIS@localhost:6379/1`
- `PRIX_*`, `LIMITE_*`, `DUREE_*` : valeurs de la grille d'abonnement.

Pour un développement local en **HTTP** (sans certificat), ajoutez :

```dotenv
DJANGO_DEBUG=True
SECURE_SSL_REDIRECT=False
SESSION_COOKIE_SECURE=False
CSRF_COOKIE_SECURE=False
SECURE_HSTS_SECONDS=0
```

> Si votre Redis local n'a pas de mot de passe, utilisez
> `REDIS_URL=redis://localhost:6379/1`.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py verifier_services
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```

Documentation OpenAPI (si `API_DOCS_ENABLED=True`) :
`http://localhost:8000/api/docs`.

### 3. Frontend Next.js (second terminal)

```powershell
cd frontend
Copy-Item .env.local.example .env.local     # API_URL=http://localhost:8000
npm install
npm run dev
```

Ouvrez **http://localhost:3000** : vous arrivez sur `/login`.

## Comptes et SUPER_ADMIN

Aucune route HTTP ne peut promouvoir un compte en `SUPER_ADMIN`. La création
passe uniquement par la commande CLI (elle initialise aussi la 2FA TOTP) :

```powershell
cd backend-django
$env:SUPER_ADMIN_PASSWORD = "un-mot-de-passe-fort"
$env:SUPER_ADMIN_PRINCIPAL_EMAIL = "admin@exemple.com"
.\.venv\Scripts\python.exe manage.py creer_super_admin admin@exemple.com
```

La commande affiche une URL `otpauth://` à scanner. Le secret n'est affiché
qu'à la création. Un `SUPER_ADMIN` doit ensuite fournir `codeTotp` à chaque
connexion (401 `2FA_REQUIRED`, puis `2FA_INVALIDE` si le code est faux).

- 3 SUPER_ADMIN maximum (`MAX_SUPER_ADMINS`), un seul principal.
- Le principal ne peut être ni rétrogradé, ni suspendu, ni supprimé.
- Chaque création, blocage ou déblocage est journalisé dans `audit_logs`.

## Authentification : session Django + CSRF

- Le frontend appelle `/api/*` ; `next.config.js` redirige côté serveur vers
  Django (`API_URL`, `http://localhost:8000` par défaut). Pas de CORS navigateur.
- `POST /api/auth/login` ouvre une session Django : cookie `sessionid`
  `HttpOnly`, `Secure`, `SameSite=Lax`, et renvoie `accessToken: null` pour
  rester compatible avec les composants existants.
- Les lectures utilisent automatiquement le cookie de session
  (`credentials: 'include'`). Les écritures ajoutent l'en-tête `X-CSRFToken`
  obtenu via `GET /api/auth/csrf`.
- `POST /api/auth/logout` détruit la session côté serveur ; un appel ultérieur
  renvoie 401.
- Un `403` CSRF est renvoyé au format JSON du contrat.
- Le rôle affiché et les gardes frontend sont vérifiés via
  `GET /api/member/profil` ; les endpoints restent protégés côté serveur.

## Configuration principale

Toutes les valeurs par défaut (taux, plafonds, prix, durées) sont portées par
`ParametresPlateforme` et les migrations. Les variables d'environnement sont
des **surcharges facultatives** : vide = valeur en base.

| Variable | Rôle |
|---|---|
| `DJANGO_SECRET_KEY` | Obligatoire, 50 caractères minimum |
| `DJANGO_DEBUG` | `False` par défaut ; `True` uniquement en local |
| `DATABASE_URL` | PostgreSQL uniquement (aucun repli SQLite) |
| `REDIS_URL` | Cache, throttling, OTP, nonces de webhooks |
| `FRONTEND_URL`, `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS` | `http://localhost:3000` |
| `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS` | Sécurité HTTPS (production) |
| `PAYMENTS_MODE` | `simulation` (local) ou `live` (webhooks HMAC obligatoires) |
| `TAUX_COMMISSION_POINTS_BASE` | 300 (3 %) |
| `TAUX_AMENDE_POINTS_BASE` | 1000 (10 %) |
| `DELAI_GRACE_HEURES` | 24 |
| `FRAIS_PASSAGE_ADMIN` | 1000 FCFA |
| `PRIX_MEMBER_MENSUEL_FCFA` / `PRIX_MEMBER_ANNUEL_FCFA` | 500 / 5 000 FCFA |
| `PRIX_ADMIN_MENSUEL_FCFA` / `PRIX_ADMIN_ANNUEL_FCFA` | 1 500 / 10 000 FCFA |
| `DUREE_ESSAI_JOURS` / `DUREE_ABONNEMENT_JOURS` | 180 / 30 jours |
| `WAVE_WEBHOOK_SECRET`, `ORANGE_MONEY_WEBHOOK_SECRET`, `PAYTECH_WEBHOOK_SECRET` | HMAC des webhooks (jamais dans le dépôt) |
| `EMAIL_BACKEND` | Console en local ; SMTP réel en production |

Les secrets, numéros réels et fichiers de base ne doivent jamais être
commités : `.env`, `.env.local`, `*.db` et `*.sqlite*` sont ignorés par Git.

## Règles métier (résumé)

- **Tontines** : fréquence hebdomadaire au `jourCotisation` choisi ; adhésion
  sur demande ; démarrage avec exactement `nombreMaxMembres` membres ; tirage
  au sort de l'ordre de passage ; clôture de cycle atomique.
- **Finances** : commission de 3 % par cotisation, amende de 10 % après 24 h
  de grâce (une seule fois par membre et par cycle), arriéré réglé de la plus
  ancienne cotisation à la plus récente, remboursement des membres exclus à la
  clôture.
- **Abonnements** : `STANDARD` mensuel, `PREMIUM` annuel ; `MEMBER`
  500 / 5 000 F, `ADMIN_TONTINE` 1 500 / 10 000 F, essai unique de 180 jours ;
  après expiration, les tontines en cours continuent mais les nouvelles
  créations/adhésions sont bloquées.
- **Paiements** : en mode simulation, la cotisation est finalisée
  immédiatement ; en mode live, un `PendingPayment` n'est confirmé que par un
  webhook signé (HMAC-SHA256 sur le corps brut, anti-replay 5 minutes,
  idempotence). Le montant vient toujours de la base.
- **Notifications** : rappels veille / jour / retard idempotents, tâche Celery
  planifiée à 8 h UTC ; commande de repli `manage.py verifier_echeances`.
- **Gouvernance** : le créateur devient membre d'office ; exclusion réservée au
  propriétaire ou au Super-Admin ; suppression après avertissement de 7 jours,
  jamais avec de l'argent engagé.

Le détail des routes et codes d'erreur est dans
[`docs/contrat-api.md`](docs/contrat-api.md) et
[`backend-django/README.md`](backend-django/README.md).

## Vérifications

```powershell
# Backend Django
cd backend-django
.\.venv\Scripts\python.exe -m pytest                  # 219 tests
.\.venv\Scripts\python.exe manage.py makemigrations --check
.\.venv\Scripts\python.exe manage.py spectacular --validate
.\.venv\Scripts\python.exe manage.py check --deploy   # 0 avertissement
.\.venv\Scripts\python.exe -m bandit -c pyproject.toml -r apps config manage.py
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt

# Frontend
cd frontend
npm run typecheck
npm run test                                          # 14 tests (3 fichiers)
```

Les tests backend utilisent `config.settings_test` (PostgreSQL dédié, cache
local en mémoire, HTTPS désactivé pour le client de test). Aucun repli SQLite.

Un scénario end-to-end a été exécuté sur le flux réel
`Next (:3000) → Django (:8000)` : login, persistance de session, refus d'une
écriture sans CSRF, `PATCH` profil avec CSRF, création/démarrage d'une tontine,
paiement simulé d'une cotisation et logout avec invalidation de session.

## Ce qui reste volontairement simplifié

- Les paiements de cotisation et d'abonnement sont confirmés immédiatement en
  mode simulation ; le flux webhook réel est implémenté et testé mais nécessite
  les secrets des providers pour être activé.
- Les SMS et WhatsApp sont simulés dans les logs ; les codes OTP partent par
  email (SMTP configurable, sinon console en local).
- Le tirage au sort utilise `secrets` sans tiers de confiance externe : à
  remplacer par une source d'aléa auditable pour une grande tontine.
- Les contacts support sont limités à trois, configurés par variables
  d'environnement.
- Le dossier `backend/` (NestJS/FastAPI) est conservé pour référence et n'est
  plus démarré.
