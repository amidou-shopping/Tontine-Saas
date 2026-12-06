"""Commande de vérification PostgreSQL + Redis (sans services réels)."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError

from apps.core.management.commands import verifier_services as module
from apps.core import startup


class _Curseur:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, requete):
        self.requete = requete

    def fetchone(self):
        return (1,)


class _Connexion:
    def cursor(self):
        return _Curseur()


class _ConnexionEnPanne:
    def cursor(self):
        raise OperationalError("connexion refusée")


class _Cache:
    def __init__(self):
        self.donnees = {}

    def set(self, cle, valeur, timeout=None):
        self.donnees[cle] = valeur

    def get(self, cle):
        return self.donnees.get(cle)


class _CacheEnPanne:
    def set(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def get(self, *args, **kwargs):
        return None


def test_services_disponibles(monkeypatch, capsys):
    monkeypatch.setattr(module, "connections", {"default": _Connexion()})
    monkeypatch.setattr(module, "cache", _Cache())

    call_command("verifier_services")

    sortie = capsys.readouterr().out
    assert "PostgreSQL et Redis sont disponibles." in sortie


def test_postgres_indisponible(monkeypatch):
    monkeypatch.setattr(
        module, "connections", {"default": _ConnexionEnPanne()}
    )

    with pytest.raises(CommandError, match="PostgreSQL indisponible"):
        call_command("verifier_services")


def test_redis_indisponible(monkeypatch):
    monkeypatch.setattr(module, "connections", {"default": _Connexion()})
    monkeypatch.setattr(module, "cache", _CacheEnPanne())

    with pytest.raises(CommandError, match="Redis indisponible"):
        call_command("verifier_services")


def test_demarrage_refuse_si_postgres_indisponible(monkeypatch):
    monkeypatch.setattr(
        startup, "connections", {"default": _ConnexionEnPanne()}
    )

    with pytest.raises(RuntimeError, match="PostgreSQL est indisponible"):
        startup.verifier_postgres_au_demarrage()


def test_controle_de_demarrage_desactivable(monkeypatch, settings):
    settings.VERIFIER_POSTGRES_AU_DEMARRAGE = False
    monkeypatch.setattr(
        startup, "connections", {"default": _ConnexionEnPanne()}
    )

    startup.verifier_postgres_au_demarrage()
