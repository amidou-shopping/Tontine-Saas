"""Vérifie que PostgreSQL et Redis sont réellement joignables.

Usage :
    python manage.py verifier_services

À exécuter après le déploiement (ou dans un job de pré-démarrage) pour obtenir
un échec clair au lieu d'une erreur per-requête. Aucun repli SQLite n'existe.
"""

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, connections


class Command(BaseCommand):
    help = "Vérifie la connexion PostgreSQL et Redis avec un message clair."

    def handle(self, *args, **options):
        self._verifier_postgres()
        self._verifier_redis()
        self.stdout.write(
            self.style.SUCCESS("PostgreSQL et Redis sont disponibles.")
        )

    def _verifier_postgres(self):
        try:
            with connections["default"].cursor() as curseur:
                curseur.execute("SELECT 1")
                curseur.fetchone()
        except OperationalError as exc:
            raise CommandError(f"PostgreSQL indisponible : {exc}") from exc

    def _verifier_redis(self):
        try:
            cache.set("verification-services", "ok", timeout=5)
            if cache.get("verification-services") != "ok":
                raise CommandError(
                    "Redis répond mais la valeur de vérification est absente."
                )
        except CommandError:
            raise
        except Exception as exc:
            # Toute erreur Redis (connexion, authentification, sérialisation)
            # doit produire un message d'exploitation explicite.
            raise CommandError(f"Redis indisponible : {exc}") from exc
