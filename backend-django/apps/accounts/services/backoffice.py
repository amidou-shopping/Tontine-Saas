"""Actions de back-office sur les comptes, avec audit.

Les vues de la phase 7 se contenteront d'appeler ces fonctions : la règle de
gouvernance et l'écriture d'audit restent ainsi testables sans HTTP.
"""

import json

from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.accounts.models import Role, User
from apps.accounts.services.super_admins import verifier_gestion_super_admin
from apps.audit.models import AuditLog


def _details(cible: User, type_action: str) -> str:
    return json.dumps(
        {
            "role": cible.role,
            "estPrincipal": cible.est_principal,
            "type": type_action,
        }
    )


def bloquer_utilisateur(*, acteur_id, cible_id) -> User:
    """Suspend un compte sous les règles de protection du principal."""
    with transaction.atomic():
        cible = User.objects.select_for_update().filter(pk=cible_id).first()
        if cible is None:
            raise NotFound("Utilisateur introuvable.")
        acteur = User.objects.get(pk=acteur_id)
        verifier_gestion_super_admin(cible, acteur, "SUSPENSION")

        cible.is_blocked = True
        cible.save(update_fields=["is_blocked", "updated_at"])

        type_action = (
            "SUPER_ADMIN_SUSPENDU"
            if cible.role == Role.SUPER_ADMIN
            else "UTILISATEUR_BLOQUE"
        )
        AuditLog.objects.create(
            action="USER_BLOCKED",
            cible=str(cible.pk),
            acteur_id=str(acteur.pk),
            details=_details(cible, type_action),
        )
        return cible


def debloquer_utilisateur(*, acteur_id, cible_id) -> User:
    """Réactive un compte sous les mêmes règles de protection."""
    with transaction.atomic():
        cible = User.objects.select_for_update().filter(pk=cible_id).first()
        if cible is None:
            raise NotFound("Utilisateur introuvable.")
        acteur = User.objects.get(pk=acteur_id)
        verifier_gestion_super_admin(cible, acteur, "REACTIVATION")

        cible.is_blocked = False
        cible.save(update_fields=["is_blocked", "updated_at"])

        type_action = (
            "SUPER_ADMIN_REACTIVE"
            if cible.role == Role.SUPER_ADMIN
            else "UTILISATEUR_DEBLOQUE"
        )
        AuditLog.objects.create(
            action="USER_UNBLOCKED",
            cible=str(cible.pk),
            acteur_id=str(acteur.pk),
            details=_details(cible, type_action),
        )
        return cible
