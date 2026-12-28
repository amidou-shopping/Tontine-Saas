"""Configuration d'exécution des tests.

Le module fixe un environnement minimal avant d'importer les settings réels,
puis désactive uniquement ce qui gênerait les tests HTTP locaux (redirection
HTTPS et cookies sécurisés). La base reste PostgreSQL : aucun repli SQLite.
"""

import os

os.environ.setdefault(
    "DJANGO_SECRET_KEY",
    "cle-de-test-uniquement-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
)
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://tontine:tontine@localhost:5433/tontine_saas_django_test",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("DJANGO_READ_DOTENV", "False")
os.environ.setdefault("DJANGO_DEBUG", "False")
os.environ.setdefault("SECURE_SSL_REDIRECT", "False")
os.environ.setdefault("SESSION_COOKIE_SECURE", "False")
os.environ.setdefault("CSRF_COOKIE_SECURE", "False")
os.environ.setdefault("FRONTEND_BASE_URL", "http://localhost:3000")
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "True")

from .settings import *  # noqa: E402,F401,F403

# Le client de test parle en HTTP sur "testserver".
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = ["http://testserver", "http://localhost:3000"]
CORS_ALLOWED_ORIGINS = ["http://localhost:3000"]

# Hachage rapide : les tests ne mesurent pas la robustesse d'Argon2.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Le cache local évite de dépendre d'un Redis réel pour les tests HTTP.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "tests-tontine-django",
    }
}

# Les codes OTP sont capturés dans `mail.outbox` au lieu d'être imprimés.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Aucune redirection ni en-tête HSTS pendant les tests.
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
