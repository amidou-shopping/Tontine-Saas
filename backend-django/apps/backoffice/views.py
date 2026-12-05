"""Routes du back-office SUPER_ADMIN (`/api/admin`, sans slash final)."""

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.services.backoffice import (
    bloquer_utilisateur,
    debloquer_utilisateur,
)
from apps.backoffice import services
from apps.backoffice.serializers import (
    AuditLogListSerializer,
    DashboardSerializer,
    ReponseAvertissementSerializer,
    ReponseBlocageSerializer,
    ReponseMessageBackofficeSerializer,
    RevenueTimeseriesSerializer,
    TontineBackofficeSerializer,
    UserAdminListSerializer,
    serialiser_utilisateur_bref,
)
from apps.core.api_errors import RequeteInvalide
from apps.core.permissions import EstSuperAdmin


def _pagination(request):
    page_brute = request.query_params.get("page", "1")
    limit_brute = request.query_params.get("limit", "20")
    try:
        page = int(page_brute)
    except (TypeError, ValueError) as exc:
        raise RequeteInvalide(
            "Le numéro de page doit être un entier positif."
        ) from exc
    if page < 1:
        raise RequeteInvalide(
            "Le numéro de page doit être un entier positif."
        )
    try:
        limit = int(limit_brute)
    except (TypeError, ValueError) as exc:
        raise RequeteInvalide(
            "La limite doit être un entier compris entre 1 et 100."
        ) from exc
    if limit < 1 or limit > 100:
        raise RequeteInvalide(
            "La limite doit être un entier compris entre 1 et 100."
        )
    return page, limit


@extend_schema(
    parameters=[
        OpenApiParameter("dateDebut", str, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("dateFin", str, OpenApiParameter.QUERY, required=False),
    ],
    responses={200: DashboardSerializer},
)
@api_view(["GET"])
@permission_classes([EstSuperAdmin])
def dashboard(request):
    return Response(
        services.dashboard(
            request.query_params.get("dateDebut"),
            request.query_params.get("dateFin"),
        )
    )


@extend_schema(
    parameters=[
        OpenApiParameter("dateDebut", str, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("dateFin", str, OpenApiParameter.QUERY, required=False),
    ],
    responses={200: RevenueTimeseriesSerializer},
)
@api_view(["GET"])
@permission_classes([EstSuperAdmin])
def revenue_timeseries(request):
    return Response(
        services.revenue_timeseries(
            request.query_params.get("dateDebut"),
            request.query_params.get("dateFin"),
        )
    )


@extend_schema(
    parameters=[
        OpenApiParameter("page", int, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("limit", int, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("search", str, OpenApiParameter.QUERY, required=False),
    ],
    responses={200: UserAdminListSerializer},
)
@api_view(["GET"])
@permission_classes([EstSuperAdmin])
def users(request):
    page, limit = _pagination(request)
    return Response(
        services.lister_utilisateurs(
            page, limit, request.query_params.get("search")
        )
    )


@extend_schema(request=None, responses={200: ReponseBlocageSerializer})
@api_view(["PATCH"])
@permission_classes([EstSuperAdmin])
def block_user(request, user_id):
    utilisateur = bloquer_utilisateur(
        acteur_id=request.user.pk, cible_id=user_id
    )
    return Response(
        {
            "message": (
                f"Utilisateur {utilisateur.email} bloqué avec succès."
            ),
            "user": serialiser_utilisateur_bref(utilisateur),
        }
    )


@extend_schema(request=None, responses={200: ReponseBlocageSerializer})
@api_view(["PATCH"])
@permission_classes([EstSuperAdmin])
def unblock_user(request, user_id):
    utilisateur = debloquer_utilisateur(
        acteur_id=request.user.pk, cible_id=user_id
    )
    return Response(
        {
            "message": (
                f"Utilisateur {utilisateur.email} débloqué avec succès."
            ),
            "user": serialiser_utilisateur_bref(utilisateur),
        }
    )


@extend_schema(responses={200: TontineBackofficeSerializer(many=True)})
@api_view(["GET"])
@permission_classes([EstSuperAdmin])
def tontines(request):
    return Response(services.lister_tontines())


@extend_schema(
    request=None,
    responses={200: ReponseAvertissementSerializer},
)
@api_view(["POST"])
@permission_classes([EstSuperAdmin])
def avertir_suppression(request, tontine_id):
    return Response(
        services.avertir_suppression(tontine_id, request.user.pk)
    )


@extend_schema(
    request=None,
    responses={200: ReponseMessageBackofficeSerializer},
)
@api_view(["POST"])
@permission_classes([EstSuperAdmin])
def supprimer_tontine(request, tontine_id):
    return Response(
        services.supprimer_tontine(tontine_id, request.user.pk)
    )


@extend_schema(
    parameters=[
        OpenApiParameter("page", int, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("limit", int, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("action", str, OpenApiParameter.QUERY, required=False),
        OpenApiParameter("acteurId", str, OpenApiParameter.QUERY, required=False),
    ],
    responses={200: AuditLogListSerializer},
)
@api_view(["GET"])
@permission_classes([EstSuperAdmin])
def audit(request):
    page, limit = _pagination(request)
    return Response(
        services.lister_audit(
            page,
            limit,
            request.query_params.get("action"),
            request.query_params.get("acteurId"),
        )
    )
