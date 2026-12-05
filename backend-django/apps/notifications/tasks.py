"""Tâches Celery des notifications (cron quotidien de 8 h)."""

from celery import shared_task

from apps.payments.services import (
    verifier_echeances_et_relancer as _verifier_echeances,
)


@shared_task(name="notifications.verifier_echeances_et_relancer")
def verifier_echeances_et_relancer() -> int:
    """Envoie les rappels de la veille, du jour et de retard.

    La fonction métier est idempotente : un rappel déjà créé pour un tour et un
    moment donnés n'est jamais dupliqué.
    """
    return _verifier_echeances()
