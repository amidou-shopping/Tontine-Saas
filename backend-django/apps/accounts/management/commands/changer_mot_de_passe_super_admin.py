"""Changement du mot de passe d'un SUPER_ADMIN hors serveur (CLI uniquement).

Le mot de passe n'est jamais passé en argument de commande (visible dans
l'historique et les processus). Il est lu depuis
`NOUVEAU_MOT_DE_PASSE_SUPER_ADMIN` ou saisi sans écho.
"""

import getpass
import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Role, User
from apps.accounts.services.password_reset import invalider_sessions_utilisateur
from apps.audit.models import AuditLog

VARIABLE_MOT_DE_PASSE = "NOUVEAU_MOT_DE_PASSE_SUPER_ADMIN"


class Command(BaseCommand):
    help = "Change le mot de passe d'un SUPER_ADMIN (jamais via l'API)."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Adresse email du SUPER_ADMIN.")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        utilisateur = User.objects.filter(email__iexact=email).first()
        if utilisateur is None:
            raise CommandError("SUPER_ADMIN introuvable pour cette adresse email.")
        if utilisateur.role != Role.SUPER_ADMIN:
            raise CommandError("Ce compte n'est pas un SUPER_ADMIN.")

        mot_de_passe = os.environ.get(VARIABLE_MOT_DE_PASSE, "").strip()
        source_env = bool(mot_de_passe)
        if not mot_de_passe:
            mot_de_passe = getpass.getpass(
                "Nouveau mot de passe SUPER_ADMIN (saisie sans écho) : "
            )
            confirmation = getpass.getpass("Confirmez le nouveau mot de passe : ")
            if mot_de_passe != confirmation:
                raise CommandError("Les deux mots de passe ne correspondent pas.")
        elif not mot_de_passe.strip():
            raise CommandError("Le mot de passe ne peut pas être vide.")

        try:
            validate_password(mot_de_passe, user=utilisateur)
        except DjangoValidationError as exc:
            raise CommandError(" ; ".join(exc.messages))

        utilisateur.set_password(mot_de_passe)
        utilisateur.save(update_fields=["password", "updated_at"])
        invalider_sessions_utilisateur(utilisateur)

        AuditLog.objects.create(
            action="MOT_DE_PASSE_SUPER_ADMIN_MODIFIE",
            cible=str(utilisateur.pk),
            details="Changement CLI du mot de passe SUPER_ADMIN.",
            acteur_id="CLI",
        )
        self.stdout.write(
            "Mot de passe du SUPER_ADMIN modifié ; sessions invalidées et 2FA conservée."
        )
