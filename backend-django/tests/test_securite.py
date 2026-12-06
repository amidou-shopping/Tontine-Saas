"""Vérifie les réglages de sécurité effectifs et les refus de démarrage."""

import json
import os
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
SECRET_TEST = "cle-de-test-uniquement-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
DATABASE_TEST = "postgresql://tontine:tontine@localhost:5433/tontine_saas_django_test"

_VARIABLES_A_NETTOYER = (
    "DJANGO_SETTINGS_MODULE",
    "DJANGO_SECRET_KEY",
    "DJANGO_DEBUG",
    "DJANGO_READ_DOTENV",
    "DJANGO_ALLOWED_HOSTS",
    "DATABASE_URL",
    "REDIS_URL",
    "SECURE_SSL_REDIRECT",
    "SESSION_COOKIE_SECURE",
    "CSRF_COOKIE_SECURE",
    "SECURE_HSTS_SECONDS",
)

_CODE_SETTINGS = """
import json
import django

django.setup()

from django.conf import settings

print(json.dumps({
    "DEBUG": settings.DEBUG,
    "SESSION_COOKIE_HTTPONLY": settings.SESSION_COOKIE_HTTPONLY,
    "SESSION_COOKIE_SECURE": settings.SESSION_COOKIE_SECURE,
    "SESSION_COOKIE_SAMESITE": settings.SESSION_COOKIE_SAMESITE,
    "CSRF_COOKIE_HTTPONLY": settings.CSRF_COOKIE_HTTPONLY,
    "CSRF_COOKIE_SECURE": settings.CSRF_COOKIE_SECURE,
    "CSRF_COOKIE_SAMESITE": settings.CSRF_COOKIE_SAMESITE,
    "SECURE_SSL_REDIRECT": settings.SECURE_SSL_REDIRECT,
    "SECURE_HSTS_SECONDS": settings.SECURE_HSTS_SECONDS,
    "SECURE_HSTS_INCLUDE_SUBDOMAINS": settings.SECURE_HSTS_INCLUDE_SUBDOMAINS,
    "SECURE_HSTS_PRELOAD": settings.SECURE_HSTS_PRELOAD,
    "SECURE_CONTENT_TYPE_NOSNIFF": settings.SECURE_CONTENT_TYPE_NOSNIFF,
    "SECURE_REFERRER_POLICY": settings.SECURE_REFERRER_POLICY,
    "X_FRAME_OPTIONS": settings.X_FRAME_OPTIONS,
    "APPEND_SLASH": settings.APPEND_SLASH,
    "PASSWORD_HASHER": settings.PASSWORD_HASHERS[0],
    "AUTHENTICATION_CLASSES": settings.REST_FRAMEWORK[
        "DEFAULT_AUTHENTICATION_CLASSES"
    ],
    "PERMISSION_CLASSES": settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"],
    "THROTTLE_CLASSES": settings.REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"],
    "DB_ENGINE": settings.DATABASES["default"]["ENGINE"],
    "CACHE_BACKEND": settings.CACHES["default"]["BACKEND"],
    "MIDDLEWARE": settings.MIDDLEWARE,
}))
"""


def _environnement(**surcharges):
    env = os.environ.copy()
    for cle in _VARIABLES_A_NETTOYER:
        env.pop(cle, None)

    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings",
            "DJANGO_READ_DOTENV": "False",
            "DJANGO_SECRET_KEY": SECRET_TEST,
            "DATABASE_URL": DATABASE_TEST,
            "REDIS_URL": "redis://localhost:6379/15",
            "PYTHONPATH": str(RACINE),
        }
    )

    for cle, valeur in surcharges.items():
        if valeur is None:
            env.pop(cle, None)
        else:
            env[cle] = valeur
    return env


def _executer(code, **surcharges):
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(RACINE),
        env=_environnement(**surcharges),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_reglages_de_production_effectifs():
    resultat = _executer(_CODE_SETTINGS)

    assert resultat.returncode == 0, resultat.stderr
    reglages = json.loads(resultat.stdout)

    assert reglages["DEBUG"] is False
    assert reglages["SESSION_COOKIE_HTTPONLY"] is True
    assert reglages["SESSION_COOKIE_SECURE"] is True
    assert reglages["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert reglages["CSRF_COOKIE_HTTPONLY"] is False
    assert reglages["CSRF_COOKIE_SECURE"] is True
    assert reglages["CSRF_COOKIE_SAMESITE"] == "Lax"
    assert reglages["SECURE_SSL_REDIRECT"] is True
    assert reglages["SECURE_HSTS_SECONDS"] == 31536000
    assert reglages["SECURE_HSTS_INCLUDE_SUBDOMAINS"] is True
    assert reglages["SECURE_HSTS_PRELOAD"] is True
    assert reglages["SECURE_CONTENT_TYPE_NOSNIFF"] is True
    assert reglages["SECURE_REFERRER_POLICY"] == "same-origin"
    assert reglages["X_FRAME_OPTIONS"] == "DENY"
    assert reglages["APPEND_SLASH"] is False

    assert reglages["PASSWORD_HASHER"].endswith("Argon2PasswordHasher")
    assert reglages["AUTHENTICATION_CLASSES"] == [
        "apps.core.authentication.SessionAuthenticationTontine"
    ]
    assert reglages["PERMISSION_CLASSES"] == [
        "rest_framework.permissions.IsAuthenticated"
    ]
    assert "rest_framework.throttling.AnonRateThrottle" in reglages[
        "THROTTLE_CLASSES"
    ]
    assert reglages["DB_ENGINE"] == "django.db.backends.postgresql"
    assert (
        reglages["CACHE_BACKEND"]
        == "django.core.cache.backends.redis.RedisCache"
    )
    assert "django.middleware.csrf.CsrfViewMiddleware" in reglages["MIDDLEWARE"]


def test_secret_key_obligatoire():
    resultat = _executer("import django; django.setup()", DJANGO_SECRET_KEY=None)

    assert resultat.returncode != 0
    assert "DJANGO_SECRET_KEY" in resultat.stderr


def test_secret_key_trop_courte_refusee():
    resultat = _executer(
        "import django; django.setup()", DJANGO_SECRET_KEY="trop-courte"
    )

    assert resultat.returncode != 0
    assert "50" in resultat.stderr


def test_database_url_obligatoire():
    resultat = _executer("import django; django.setup()", DATABASE_URL=None)

    assert resultat.returncode != 0
    assert "DATABASE_URL" in resultat.stderr


def test_sqlite_refuse():
    resultat = _executer(
        "import django; django.setup()",
        DATABASE_URL="sqlite:///interdit.db",
    )

    assert resultat.returncode != 0
    assert "PostgreSQL" in resultat.stderr


def test_check_deploy_sans_avertissement():
    resultat = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--no-color"],
        cwd=str(RACINE),
        env=_environnement(),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    sortie = resultat.stdout + resultat.stderr
    assert resultat.returncode == 0, sortie
    assert "no issues" in sortie.lower(), sortie
