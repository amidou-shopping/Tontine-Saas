"""Authentification par session Django, avec un 401 explicite.

DRF renvoie normalement 403 quand aucun en-tête d'authentification n'est
disponible. Le contrat impose 401 pour une session absente ou expirée : on
fournit donc un en-tête d'authentification symbolique pour déclencher 401.
"""

from rest_framework.authentication import SessionAuthentication


class SessionAuthenticationTontine(SessionAuthentication):
    """Session Django + CSRF, avec un statut 401 quand la session manque."""

    def authenticate_header(self, request):
        return "Session"
