"""Tâches Celery d'envoi d'e-mails liés au mot de passe.

Les tâches ne journalisent ni le lien, ni le jeton, ni le mot de passe.
"""

from celery import shared_task
from django.core.mail import send_mail

from apps.accounts.emails import (
    construire_message_confirmation_mot_de_passe,
    construire_message_reinitialisation_mot_de_passe,
)


@shared_task(name="accounts.envoyer_email_reinitialisation_mot_de_passe")
def envoyer_email_reinitialisation_mot_de_passe(email: str, lien: str) -> None:
    objet, message = construire_message_reinitialisation_mot_de_passe(lien)
    send_mail(
        subject=objet,
        message=message,
        from_email=None,
        recipient_list=[email],
        fail_silently=False,
    )


@shared_task(name="accounts.envoyer_email_confirmation_mot_de_passe_change")
def envoyer_email_confirmation_mot_de_passe_change(email: str) -> None:
    objet, message = construire_message_confirmation_mot_de_passe()
    send_mail(
        subject=objet,
        message=message,
        from_email=None,
        recipient_list=[email],
        fail_silently=False,
    )
