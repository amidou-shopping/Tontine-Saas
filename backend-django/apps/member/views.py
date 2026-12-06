"""Routes de l'espace membre (`/api/member`, sans slash final)."""

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.member import services
from apps.member.serializers import (
    CotisationDueSerializer,
    NotificationSerializer,
    ProfilSerializer,
    ReponseContactsSupportSerializer,
    ReponseNotificationLueSerializer,
    ReponseProfilMajSerializer,
    TontineDashboardSerializer,
    TontineDetailSerializer,
    TransactionMembreSerializer,
    UpdateProfilSerializer,
)
from apps.tontines.serializers import DemandeAdhesionSerializer


@extend_schema(
    methods=["GET"],
    responses={200: ProfilSerializer},
)
@extend_schema(
    methods=["PATCH"],
    request=UpdateProfilSerializer,
    responses={200: ReponseProfilMajSerializer},
)
@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def profil(request):
    if request.method == "PATCH":
        serialiseur = UpdateProfilSerializer(data=request.data)
        serialiseur.is_valid(raise_exception=True)
        return Response(
            services.mettre_a_jour_profil(
                request.user.pk, serialiseur.validated_data
            )
        )
    return Response(services.obtenir_profil(request.user))


@extend_schema(responses={200: TontineDashboardSerializer(many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mes_tontines(request):
    return Response(services.lister_tontines(request.user))


@extend_schema(responses={200: TontineDetailSerializer})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detail_tontine(request, tontine_id):
    return Response(
        services.detail_tontine(request.user, tontine_id)
    )


@extend_schema(responses={200: TransactionMembreSerializer(many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mes_transactions(request):
    return Response(services.lister_transactions(request.user))


@extend_schema(responses={200: DemandeAdhesionSerializer(many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mes_demandes(request):
    return Response(services.lister_demandes(request.user))


@extend_schema(responses={200: NotificationSerializer(many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mes_notifications(request):
    return Response(services.lister_notifications(request.user))


@extend_schema(
    request=None,
    responses={200: ReponseNotificationLueSerializer},
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def marquer_notification_lue(request, notification_id):
    return Response(
        services.marquer_notification_lue(
            request.user.pk, notification_id
        )
    )


@extend_schema(responses={200: ReponseContactsSupportSerializer})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def support_contacts(request):
    return Response(services.contacts_support(request.user))


@extend_schema(responses={200: CotisationDueSerializer(many=True)})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def cotisations_dues(request):
    return Response(services.lister_cotisations_dues(request.user))
