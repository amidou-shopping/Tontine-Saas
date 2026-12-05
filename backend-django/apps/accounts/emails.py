"""Envoi des emails transactionnels.

Le backend d'email est configuré par `EMAIL_BACKEND` (console en développement,
SMTP en production). Aucun code n'est journalisé explicitement par ce module :
le backend console affiche le corps du message, comme la référence NestJS.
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
    logger.info("Code de vérification envoyé à %s", email)
