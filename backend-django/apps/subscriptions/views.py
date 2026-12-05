"""Routes d'abonnement (`/api/subscriptions`, sans slash final)."""

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.permissions import EstAdminTontineOuSuperAdmin
from apps.subscriptions import services
from apps.subscriptions.serializers import (
    ChangerPlanSerializer,
    GrilleSerializer,
    SubscriptionSerializer,
)


@extend_schema(responses={200: SubscriptionSerializer})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def abonnement(request):
    return Response(services.obtenir_abonnement(request.user))


@extend_schema(responses={200: GrilleSerializer})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def plans(request):
    return Response(services.lire_parametres_abonnements(request.user.role))


@extend_schema(
    request=ChangerPlanSerializer,
    responses={200: SubscriptionSerializer},
)
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def changer_plan(request):
    serialiseur = ChangerPlanSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    resultat = services.changer_plan(
        request.user,
        serialiseur.validated_data["plan"],
        serialiseur.validated_data.get("periodicite"),
    )
    return Response(resultat)


@extend_schema(request=None, responses={200: SubscriptionSerializer})
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def renouveler(request):
    return Response(services.renouveler(request.user))


@extend_schema(request=None, responses={200: SubscriptionSerializer})
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def annuler(request):
    return Response(services.annuler(request.user))
