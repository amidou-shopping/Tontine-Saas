"""Vues transverses : santé, erreurs JSON et échec CSRF."""

import logging

from django.http import JsonResponse
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

logger = logging.getLogger(__name__)


@extend_schema(exclude=True)
@api_view(["GET"])
@permission_classes([AllowAny])
def sante(request):
    """Sonde de vie : ne touche ni PostgreSQL ni Redis."""
    return Response({"status": "ok", "service": "tontine-saas"})


def not_found(request, exception=None):
    """404 JSON pour toutes les routes inconnues."""
    return JsonResponse(
        {
            "statusCode": 404,
            "message": "Ressource introuvable.",
            "error": "Not Found",
        },
        status=404,
    )


def server_error(request):
    """500 JSON générique : aucun détail technique n'est exposé."""
    logger.error("Erreur interne non gérée sur %s", request.path)
    return JsonResponse(
        {
            "statusCode": 500,
            "message": "Erreur interne du serveur.",
            "error": "Internal Server Error",
        },
        status=500,
    )


def csrf_failure(request, reason=""):
    """403 JSON quand le jeton CSRF est absent ou invalide."""
    logger.warning("Échec CSRF sur %s : %s", request.path, reason)
    return JsonResponse(
        {
            "statusCode": 403,
            "message": "Jeton CSRF invalide ou absent. Rechargez la page.",
            "error": "Forbidden",
        },
        status=403,
    )
