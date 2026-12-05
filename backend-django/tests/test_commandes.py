"""Commande de création des SUPER_ADMIN (hors API)."""

from io import StringIO

import pyotp
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import Role, User
from apps.audit.models import AuditLog


@pytest.mark.django_db
def test_commande_cree_le_principal(monkeypatch):
    monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "MotDePasseSolide123!")
    monkeypatch.setenv("SUPER_ADMIN_PRINCIPAL_EMAIL", "boss@example.com")
    sortie = StringIO()

    call_command("creer_super_admin", "boss@example.com", stdout=sortie)

    compte = User.objects.get(email="boss@example.com")
    assert compte.role == Role.SUPER_ADMIN
    assert compte.est_principal is True
    assert compte.is_verified is True
    assert compte.check_password("MotDePasseSolide123!") is True
    assert len(compte.totp_secret) >= 16
    assert compte.totp_actif is True
    assert pyotp.TOTP(compte.totp_secret).now()
    assert "SUPER_ADMIN principal créé" in sortie.getvalue()
    assert "otpauth://totp/" in sortie.getvalue()

    audit = AuditLog.objects.get(cible=str(compte.pk))
    assert audit.action == "SUPER_ADMIN_PRINCIPAL_DESIGNE"
    assert audit.acteur_id == "CLI"


@pytest.mark.django_db
def test_commande_refuse_sans_mot_de_passe(monkeypatch):
    monkeypatch.delenv("SUPER_ADMIN_PASSWORD", raising=False)

    with pytest.raises(CommandError, match="SUPER_ADMIN_PASSWORD"):
        call_command("creer_super_admin", "sans-mdp@example.com")


@pytest.mark.django_db
def test_commande_refuse_sans_email(monkeypatch):
    monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "MotDePasseSolide123!")
    monkeypatch.delenv("SUPER_ADMIN_PRINCIPAL_EMAIL", raising=False)

    with pytest.raises(CommandError, match="Email requis"):
        call_command("creer_super_admin")
