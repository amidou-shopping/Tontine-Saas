"""Création d'un SUPER_ADMIN hors serveur (jamais via l'API).

Exemples :

    python manage.py creer_super_admin admin@exemple.com
    python manage.py creer_super_admin autre@exemple.com --principal

Le mot de passe vient de `--password` ou de `SUPER_ADMIN_PASSWORD`. L'adresse
principale vient de `SUPER_ADMIN_PRINCIPAL_EMAIL` si aucun email n'est fourni.
Le plafond (`MAX_SUPER_ADMINS` ou table) est vérifié dans la transaction.
"""

import os
import secrets

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, User
from apps.accounts.services.super_admins import (
    creer_super_admin_depuis_seed_ou_cli,
    lire_email_principal_env,
)
from apps.accounts.services.totp import construire_otpauth_url, generer_secret


def _telephone_unique() -> str:
    for _ in range(20):
        candidat = f"+22177{secrets.randbelow(10_000_000):07d}"
        if not User.objects.filter(telephone=candidat).exists():
            return candidat
    raise CommandError(
        "Impossible de générer un numéro de téléphone unique pour le compte."
    )


class Command(BaseCommand):
    help = "Crée ou désigne un SUPER_ADMIN (seed/CLI uniquement)."

    def add_arguments(self, parser):
        parser.add_argument(
            "email",
            nargs="?",
            help="Adresse email (défaut : SUPER_ADMIN_PRINCIPAL_EMAIL).",
        )
        parser.add_argument(
            "--principal",
            action="store_true",
            help="Désigne ce compte comme SUPER_ADMIN principal.",
        )
        parser.add_argument(
            "--password",
            help="Mot de passe (défaut : SUPER_ADMIN_PASSWORD).",
        )

    def handle(self, *args, **options):
        email = (options.get("email") or lire_email_principal_env() or "").strip()
        email = email.lower()
        if not email:
            raise CommandError(
                "Email requis : python manage.py creer_super_admin "
                "admin@exemple.com (ou définir SUPER_ADMIN_PRINCIPAL_EMAIL)."
            )

        mot_de_passe = options.get("password") or os.environ.get(
            "SUPER_ADMIN_PASSWORD", ""
        )
        mot_de_passe = mot_de_passe.strip()
        if not mot_de_passe:
            raise CommandError(
                "SUPER_ADMIN_PASSWORD doit être défini pour créer un SUPER_ADMIN."
            )

        email_principal = lire_email_principal_env()
        est_principal = bool(options.get("principal")) or email == email_principal

        with transaction.atomic():
            compte = User.objects.filter(email=email).first()
            if compte is None:
                compte = User.objects.create_user(
                    email=email,
                    telephone=_telephone_unique(),
                    password=mot_de_passe,
                    nom="Admin",
                    prenom="Plateforme",
                    role=Role.MEMBER,
                    is_verified=True,
                )
            resultat = creer_super_admin_depuis_seed_ou_cli(
                compte.pk,
                est_principal=est_principal,
                origine="CLI",
            )
            secret_cree = not resultat.totp_secret
            if secret_cree:
                resultat.totp_secret = generer_secret()
            if not resultat.totp_actif:
                resultat.totp_actif = True
            resultat.save(
                update_fields=["totp_secret", "totp_actif", "updated_at"]
            )

        prefixe = "principal " if resultat.est_principal else ""
        self.stdout.write(
            self.style.SUCCESS(f"SUPER_ADMIN {prefixe}créé : {resultat.email}")
        )
        if secret_cree:
            self.stdout.write(
                "Enrôlez la 2FA avec cette URL (secret affiché une seule fois) :"
            )
            self.stdout.write(
                construire_otpauth_url(resultat.totp_secret, resultat.email)
            )
