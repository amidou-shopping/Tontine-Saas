"""Fabriques partagées par les tests."""

import secrets

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import Role, User


def telephone_aleatoire() -> str:
    return f"+22177{secrets.randbelow(10_000_000):07d}"


@pytest.fixture(autouse=True)
def _vider_cache_et_boite_mail():
    """Isole les compteurs OTP/connexion et les emails entre les tests."""
    from django.core import mail

    cache.clear()
    mail.outbox.clear()
    yield
    cache.clear()
    mail.outbox.clear()


@pytest.fixture
def client_api():
    return APIClient()


@pytest.fixture
def creer_utilisateur(db):
    """Crée un utilisateur unique et vérifié (mot de passe de test)."""

    def _creer(role=Role.MEMBER, **extra):
        email = extra.pop("email", f"utilisateur-{secrets.token_hex(6)}@example.com")
        telephone = extra.pop("telephone", telephone_aleatoire())
        return User.objects.create_user(
            email=email,
            telephone=telephone,
            password=extra.pop("password", "MotDePasse123!"),
            nom=extra.pop("nom", "Nom"),
            prenom=extra.pop("prenom", "Prenom"),
            role=role,
            is_verified=extra.pop("is_verified", True),
            **extra,
        )

    return _creer
