"""Permissions applicatives relues depuis la base à chaque requête."""

from rest_framework.permissions import BasePermission

from apps.accounts.models import Role


class EstSuperAdmin(BasePermission):
    message = "Réservé au SUPER_ADMIN."

    def has_permission(self, request, view) -> bool:
        utilisateur = request.user
        return bool(
            utilisateur
            and utilisateur.is_authenticated
            and utilisateur.role == Role.SUPER_ADMIN
        )


class EstAdminTontineOuSuperAdmin(BasePermission):
    message = "Réservé aux administrateurs de tontine."

    def has_permission(self, request, view) -> bool:
        utilisateur = request.user
        return bool(
            utilisateur
            and utilisateur.is_authenticated
            and utilisateur.role in {Role.ADMIN_TONTINE, Role.SUPER_ADMIN}
        )
