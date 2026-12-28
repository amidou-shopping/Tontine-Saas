"""Configuration Django du backend tontine-saas.

Toutes les valeurs sensibles viennent de l'environnement (django-environ).
Aucun secret n'est écrit dans ce fichier. Le démarrage échoue explicitement si
la configuration obligatoire est absente, si la clé est trop courte ou si la
base ciblée n'est pas PostgreSQL : aucun repli SQLite n'est possible.
"""

from pathlib import Path

import environ
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_READ_DOTENV=(bool, True),
    DERRIERE_PROXY=(bool, False),
    API_DOCS_ENABLED=(bool, False),
    CELERY_TASK_ALWAYS_EAGER=(bool, False),
)

if env.bool("DJANGO_READ_DOTENV"):
    env.read_env(BASE_DIR / ".env")

# ---------------------------------------------------------------------------
# Sécurité de base
# ---------------------------------------------------------------------------

SECRET_KEY = env("DJANGO_SECRET_KEY", default=None)
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY est obligatoire. Définissez-la dans l'environnement "
        "ou dans backend-django/.env (50 caractères minimum)."
    )
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY doit contenir au moins 50 caractères pour que "
        "`manage.py check --deploy` ne signale aucun avertissement."
    )

DEBUG = env.bool("DJANGO_DEBUG", default=False)

ALLOWED_HOSTS = [
    hote.strip()
    for hote in env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
    if hote.strip()
]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS ne peut pas être vide : indiquez au moins un hôte."
    )

FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000").rstrip("/")
CSRF_TRUSTED_ORIGINS = [
    origine.strip()
    for origine in env.list("CSRF_TRUSTED_ORIGINS", default=[FRONTEND_URL])
    if origine.strip()
]
CORS_ALLOWED_ORIGINS = [
    origine.strip()
    for origine in env.list("CORS_ALLOWED_ORIGINS", default=[FRONTEND_URL])
    if origine.strip()
]
CORS_ALLOW_CREDENTIALS = True

# Les cookies de session ne sont jamais lisibles en JavaScript. Le cookie CSRF,
# lui, doit rester lisible par le frontend pour alimenter l'en-tête X-CSRFToken.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=not DEBUG)
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=not DEBUG)

# Le passage derrière un reverse proxy TLS est opt-in : accepter aveuglément
# X-Forwarded-Proto permettrait à un client de contourner la redirection HTTPS.
DERRIERE_PROXY = env.bool("DERRIERE_PROXY", default=False)
SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https") if DERRIERE_PROXY else None
)

SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=not DEBUG)
SECURE_HSTS_SECONDS = env.int(
    "SECURE_HSTS_SECONDS", default=0 if DEBUG else 31536000
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS", default=not DEBUG
)
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=not DEBUG)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.tontines",
    "apps.payments",
    "apps.subscriptions",
    "apps.notifications",
    "apps.member",
    "apps.audit",
    "apps.backoffice",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------------------
# Base de données : PostgreSQL uniquement
# ---------------------------------------------------------------------------

DATABASES = {"default": env.db("DATABASE_URL")}
if DATABASES["default"].get("ENGINE") != "django.db.backends.postgresql":
    raise ImproperlyConfigured(
        "DATABASE_URL doit pointer vers PostgreSQL (postgresql://...). "
        "Tout autre moteur, notamment SQLite, est refusé."
    )
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"].setdefault("OPTIONS", {})["connect_timeout"] = env.int(
    "DB_CONNECT_TIMEOUT", default=5
)

# ---------------------------------------------------------------------------
# Cache, sessions, files d'attente
# ---------------------------------------------------------------------------

REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/1")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": env("CACHE_KEY_PREFIX", default="tontine-django"),
        "TIMEOUT": 300,
    }
}

SESSION_ENGINE = "django.contrib.sessions.backends.db"

CELERY_BROKER_URL = env("CELERY_BROKER_URL", default=REDIS_URL)
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default=REDIS_URL)
CELERY_TIMEZONE = "UTC"
CELERY_TASK_ALWAYS_EAGER = env.bool(
    "CELERY_TASK_ALWAYS_EAGER", default=DEBUG
)
CELERY_BEAT_SCHEDULE = {
    "rappels-cotisations-8h": {
        "task": "notifications.verifier_echeances_et_relancer",
        "schedule": crontab(hour=8, minute=0),
    }
}

# ---------------------------------------------------------------------------
# Authentification et mots de passe
# ---------------------------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"

# La session recharge l'utilisateur en base à chaque requête (rôle et statut
# toujours à jour). Le backend refuse aussi les comptes bloqués.
AUTHENTICATION_BACKENDS = [
    "apps.core.backends.TontineModelBackend",
]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.MinimumLengthValidator"
        ),
        "OPTIONS": {"min_length": 8},
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.CommonPasswordValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.NumericPasswordValidator"
        )
    },
]

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------

_DEFAULT_RENDERERS = ["rest_framework.renderers.JSONRenderer"]
if DEBUG:
    _DEFAULT_RENDERERS.append("rest_framework.renderers.BrowsableAPIRenderer")

REST_FRAMEWORK = {
    # Session Django uniquement : le JWT n'est plus accepté.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.core.authentication.SessionAuthenticationTontine",
    ],
    # Toute route est privée par défaut ; les rares routes publiques déclarent
    # explicitement AllowAny (santé, inscription, OTP, connexion, webhooks).
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": _DEFAULT_RENDERERS,
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "300/min",
        "auth": "5/min",
        "otp": "3/hour",
        "paiement": "20/min",
        "mot_de_passe_oublie": "5/hour",
        "mot_de_passe_reinitialiser": "10/hour",
        "mot_de_passe_changer": "5/hour",
    },
    "EXCEPTION_HANDLER": "apps.core.exceptions.exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # Les montants FCFA seront des entiers ; aucun Decimal ne doit être
    # sérialisé en chaîne comme le faisait Prisma.
    "COERCE_DECIMAL_TO_STRING": False,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Tontine SaaS API",
    "DESCRIPTION": (
        "API du backend Django. Contrat compatible avec le frontend existant "
        "(routes /api/*, camelCase, montants FCFA entiers)."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": "/api",
    "COMPONENT_SPLIT_REQUEST": True,
    "SORT_OPERATIONS": False,
}

API_DOCS_ENABLED = env.bool("API_DOCS_ENABLED", default=DEBUG)

# ---------------------------------------------------------------------------
# Réinitialisation du mot de passe
# ---------------------------------------------------------------------------

FRONTEND_BASE_URL = env(
    "FRONTEND_BASE_URL", default="http://localhost:3000" if DEBUG else ""
).rstrip("/")
if not FRONTEND_BASE_URL and not DEBUG:
    raise ImproperlyConfigured(
        "FRONTEND_BASE_URL est obligatoire en production pour construire le "
        "lien de réinitialisation du mot de passe."
    )
PASSWORD_RESET_TIMEOUT = env.int("PASSWORD_RESET_TIMEOUT", default=1800)

# ---------------------------------------------------------------------------
# Divers
# ---------------------------------------------------------------------------

APPEND_SLASH = False

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

DATA_UPLOAD_MAX_MEMORY_SIZE = 1 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 1 * 1024 * 1024

# Email transactionnel : console par défaut (le code OTP apparaît dans les
# logs de développement). Un vrai SMTP se configure par variables.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = env("SMTP_HOST", default="")
EMAIL_PORT = env.int("SMTP_PORT", default=587)
EMAIL_HOST_USER = env("SMTP_USER", default="")
EMAIL_HOST_PASSWORD = env("SMTP_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("SMTP_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="noreply@example.invalid")

PAYMENTS_MODE = env("PAYMENTS_MODE", default="simulation").lower()
if PAYMENTS_MODE not in {"simulation", "live"}:
    raise ImproperlyConfigured(
        "PAYMENTS_MODE doit valoir « simulation » ou « live »."
    )

# Passerelles : les secrets de webhook sont obligatoires en mode live pour
# qu'aucune confirmation ne puisse être acceptée sans signature valide.
WAVE_API_KEY = env("WAVE_API_KEY", default="")
WAVE_WEBHOOK_SECRET = env("WAVE_WEBHOOK_SECRET", default="")
ORANGE_MONEY_CLIENT_ID = env("ORANGE_MONEY_CLIENT_ID", default="")
ORANGE_MONEY_CLIENT_SECRET = env("ORANGE_MONEY_CLIENT_SECRET", default="")
ORANGE_MONEY_WEBHOOK_SECRET = env("ORANGE_MONEY_WEBHOOK_SECRET", default="")
PAYTECH_API_KEY = env("PAYTECH_API_KEY", default="")
PAYTECH_API_SECRET = env("PAYTECH_API_SECRET", default="")
PAYTECH_WEBHOOK_SECRET = env("PAYTECH_WEBHOOK_SECRET", default="")
if PAYMENTS_MODE == "live" and not any(
    (
        WAVE_WEBHOOK_SECRET,
        ORANGE_MONEY_WEBHOOK_SECRET,
        PAYTECH_API_SECRET,
    )
):
    raise ImproperlyConfigured(
        "PAYMENTS_MODE=live exige au moins un secret de webhook "
        "(WAVE_WEBHOOK_SECRET, ORANGE_MONEY_WEBHOOK_SECRET ou PAYTECH_API_SECRET)."
    )

# Contrôle explicite de PostgreSQL à l'import de WSGI/ASGI. Désactivable pour
# des environnements de diagnostic, jamais recommandé en production.
VERIFIER_POSTGRES_AU_DEMARRAGE = env.bool(
    "VERIFIER_POSTGRES_AU_DEMARRAGE", default=True
)

CSRF_FAILURE_VIEW = "apps.core.views.csrf_failure"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {
            "format": "{asctime} {levelname} {name}: {message}",
            "style": "{",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "simple",
        }
    },
    "root": {
        "handlers": ["console"],
        "level": env("LOG_LEVEL", default="INFO"),
    },
}
