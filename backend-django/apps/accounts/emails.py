"""Envoi des emails transactionnels.

Le backend d'email est configuré par `EMAIL_BACKEND` (console en développement,
SMTP en production). Aucun code n'est journalisé explicitement par ce module :
le backend console affiche le corps du message, comme la référence NestJS.
Les mots de passe et jetons de réinitialisation ne sont jamais journalisés.
"""

import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def envoyer_code_verification(email: str, code: str) -> None:
    objet = "Votre code de vérification Tontine SaaS"
    texte = (
        "Bonjour,\n\n"
        f"Votre code de vérification est : {code}\n"
        "Il est valable 5 minutes.\n\n"
        "Si vous n'êtes pas à l'origine de cette inscription, ignorez cet email.\n"
    )
    send_mail(
        subject=objet,
        message=texte,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
        fail_silently=False,
    )
    logger.info("Code de vérification envoyé à un compte.")


def construire_message_reinitialisation_mot_de_passe(lien: str) -> tuple[str, str]:
    """Message court, en français. Le lien contient le jeton : jamais journalisé."""
    objet = "Réinitialisation de votre mot de passe Tontine SaaS"
    texte = (
        "Bonjour,\n\n"
        "Pour réinitialiser votre mot de passe, ouvrez ce lien :\n"
        f"{lien}\n\n"
        "Ce lien est valable 30 minutes. Si vous n'êtes pas à l'origine de "
        "cette demande, ignorez cet email.\n"
    )
    return objet, texte


def construire_message_confirmation_mot_de_passe() -> tuple[str, str]:
    objet = "Votre mot de passe Tontine SaaS a été modifié"
    texte = (
        "Bonjour,\n\n"
        "Le mot de passe de votre compte Tontine SaaS a été modifié.\n"
        "Si vous n'êtes pas à l'origine de cette modification, contactez le support.\n"
    )
    return objet, texte
