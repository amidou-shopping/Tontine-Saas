"""Gouvernance verrouillée des SUPER_ADMIN.

Aucune route HTTP ne doit appeler `creer_super_admin_depuis_seed_ou_cli` :
seuls le seed et la commande `creer_super_admin` le font. La fonction prend un
verrou consultatif PostgreSQL qui sérialise les créations concurrentes, puis
vérifie le plafond et l'unicité du principal dans la même transaction.
"""

import json
import os

from django.db import connection, transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.models import Role, User
from apps.audit.models import AuditLog
from apps.core.api_errors import Conflit
from apps.core.models import ParametresPlateforme

ORIGINES_AUTORISEES = {"SEED", "CLI"}


def lire_plafond_env() -> int | None:
    """Surcharge éventuelle du plafond par `MAX_SUPER_ADMINS`."""
    brut = os.environ.get("MAX_SUPER_ADMINS", "").strip()
    if not brut:
        return None
    try:
        nombre = int(brut)
    except ValueError as exc:
        raise ValidationError(
            "MAX_SUPER_ADMINS doit être un entier supérieur à 0."
        ) from exc
    if nombre < 1:
        raise ValidationError(
            "MAX_SUPER_ADMINS doit être un entier supérieur à 0."
        )
    return nombre


def lire_email_principal_env() -> str | None:
    """Adresse du principal, fournie au seed/CLI par l'environnement."""
    email = os.environ.get("SUPER_ADMIN_PRINCIPAL_EMAIL", "").strip()
    return email.lower() or None


def lire_nombre_max_super_admins() -> int:
    """Plafond effectif : variable d'environnement prioritaire, sinon base."""
    return lire_plafond_env() or ParametresPlateforme.charger().nombre_max_super_admins


def creer_super_admin_depuis_seed_ou_cli(
    utilisateur_id,
    *,
    est_principal: bool = False,
    origine: str,
) -> User:
    """Crée ou désigne un SUPER_ADMIN dans une transaction verrouillée.

    - refuse de rétrograder le principal existant ;
    - respecte le plafond (base ou `MAX_SUPER_ADMINS`) ;
    - garantit un seul principal ;
    - est idempotent (aucun doublon d'audit).
    """
    if origine not in ORIGINES_AUTORISEES:
        raise ValidationError("Origine d'élévation invalide.")

    with transaction.atomic():
        with connection.cursor() as curseur:
            curseur.execute(
                "SELECT pg_advisory_xact_lock(hashtext('plafond_super_admins'))"
            )

        utilisateur = (
            User.objects.select_for_update().filter(pk=utilisateur_id).first()
        )
        if utilisateur is None:
            raise NotFound("Utilisateur introuvable.")

        if utilisateur.est_principal and not est_principal:
            raise Conflit("Le SUPER_ADMIN principal ne peut pas être rétrogradé.")

        if utilisateur.role != Role.SUPER_ADMIN:
            maximum = lire_nombre_max_super_admins()
            nombre_actuel = User.objects.filter(role=Role.SUPER_ADMIN).count()
            if nombre_actuel >= maximum:
                raise Conflit(
                    f"Plafond de {maximum} SUPER_ADMIN atteint : "
                    "aucune nouvelle création n'est possible."
                )

        if est_principal:
            principal_actuel = (
                User.objects.filter(est_principal=True)
                .exclude(pk=utilisateur.pk)
                .first()
            )
            if principal_actuel is not None:
                raise Conflit(
                    "Le SUPER_ADMIN principal est déjà "
                    f"{principal_actuel.email}."
                )

        if (
            utilisateur.role == Role.SUPER_ADMIN
            and utilisateur.est_principal == est_principal
        ):
            return utilisateur

        utilisateur.role = Role.SUPER_ADMIN
        utilisateur.est_principal = est_principal
        utilisateur.save(update_fields=["role", "est_principal", "updated_at"])

        AuditLog.objects.create(
            action=(
                "SUPER_ADMIN_PRINCIPAL_DESIGNE"
                if est_principal
                else "SUPER_ADMIN_CREE_SEED_CLI"
            ),
            cible=str(utilisateur.pk),
            acteur_id=origine,
            details=json.dumps(
                {
                    "email": utilisateur.email,
                    "role": utilisateur.role,
                    "estPrincipal": utilisateur.est_principal,
                    "origine": origine,
                }
            ),
        )
        return utilisateur


def verifier_gestion_super_admin(cible: User, acteur: User, action: str) -> None:
    """Protège le principal et réserve la gestion d'un SUPER_ADMIN au principal."""
    if cible.pk == acteur.pk:
        raise PermissionDenied(
            "Un SUPER_ADMIN ne peut pas modifier son propre statut."
        )
    if cible.est_principal:
        raise PermissionDenied(
            "Le SUPER_ADMIN principal est protégé : il ne peut être ni modifié, "
            "ni suspendu, ni rétrogradé, ni supprimé par un autre compte."
        )
    if cible.role == Role.SUPER_ADMIN and not acteur.est_principal:
        verbe = "suspendre" if action == "SUSPENSION" else "réactiver"
        raise PermissionDenied(
            f"Seul le SUPER_ADMIN principal peut {verbe} un autre SUPER_ADMIN."
        )


def peut_seeder_compte_demo(environnement: str | None) -> bool:
    """Le compte de démonstration n'existe qu'en développement local."""
    return environnement is None or environnement == "development"
