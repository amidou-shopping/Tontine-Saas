"""Commande de repli si Celery beat n'est pas disponible.

Usage : `python manage.py verifier_echeances`
"""

from django.core.management.base import BaseCommand

from apps.payments.services import verifier_echeances_et_relancer


class Command(BaseCommand):
    help = (
        "Vérifie les échéances de cotisation et envoie les rappels "
        "idempotents (veille, jour même, retard)."
    )

    def handle(self, *args, **options):
        nombre = verifier_echeances_et_relancer()
        self.stdout.write(
            self.style.SUCCESS(f"{nombre} rappel(s) traité(s).")
        )
