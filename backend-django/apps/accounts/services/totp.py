"""Génération et vérification des codes TOTP (2FA SUPER_ADMIN)."""

import secrets

import pyotp
from django.contrib.auth.hashers import make_password

ISSUER = "Tontine SaaS"
NOMBRE_CODES_RECUPERATION = 10


def generer_secret() -> str:
    return pyotp.random_base32()


def construire_otpauth_url(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def verifier_code(secret: str, code: str) -> bool:
    if not secret or not code:
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def generer_codes_recuperation(
    nombre: int = NOMBRE_CODES_RECUPERATION,
) -> list[str]:
    """Codes de secours affichés une seule fois, jamais stockés en clair."""
    return [secrets.token_hex(4).upper() for _ in range(nombre)]


def hacher_code_recuperation(code: str) -> str:
    return make_password(code)
