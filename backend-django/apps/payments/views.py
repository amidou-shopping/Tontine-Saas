"""Routes de paiement : initiation, confirmation et webhooks HMAC."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.payments import services
from apps.payments.serializers import (
    ConfirmerPassageAdminSerializer,
    InitierPassageAdminSerializer,
    PayerCotisationSerializer,
    ReponsePaiementEnAttenteSerializer,
    ReponsePassageAdminSerializer,
    ReponseWebhookSerializer,
    TarifPassageAdminSerializer,
    TransactionSerializer,
    serialiser_transaction,
)


@extend_schema(
    request=PayerCotisationSerializer,
    responses={
        200: TransactionSerializer,
        201: ReponsePaiementEnAttenteSerializer,
    },
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def payer_cotisation(request, tontine_id):
    """Finalise en simulation, ou crée un paiement en attente en mode live."""
    serialiseur = PayerCotisationSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    donnees = serialiseur.validated_data

    resultat = services.payer_cotisation_simule(
        tontine_id,
        request.user.pk,
        donnees["provider"],
        cycle_demande=donnees.get("cycleConcerne"),
    )
    if hasattr(resultat, "type"):
        return Response(serialiser_transaction(resultat), status=status.HTTP_200_OK)
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(responses={200: TarifPassageAdminSerializer})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tarif_passage_admin(request):
    return Response(
        {"fraisPassageAdminFcfa": services.lire_frais_passage_admin()}
    )


@extend_schema(
    request=InitierPassageAdminSerializer,
    responses={201: ReponsePassageAdminSerializer},
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def devenir_admin(request):
    serialiseur = InitierPassageAdminSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    donnees = serialiseur.validated_data
    resultat = services.initier_passage_admin(
        request.user.pk,
        donnees["provider"],
        telephone=donnees.get("telephone"),
    )
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(
    request=ConfirmerPassageAdminSerializer,
    responses={200: ReponsePassageAdminSerializer},
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def confirmer_devenir_admin(request):
    serialiseur = ConfirmerPassageAdminSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    resultat = services.confirmer_passage_admin(
        request.user.pk, serialiseur.validated_data["referenceInterne"]
    )
    return Response(resultat)


@extend_schema(
    request=OpenApiTypes.OBJECT,
    responses={200: ReponseWebhookSerializer},
)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def webhook(request, provider):
    """Route publique : la seule preuve est le HMAC calculé sur le corps brut."""
    corps_brut = request.body.decode("utf-8")
    resultat = services.traiter_webhook(
        provider, corps_brut, request.headers, request.data
    )
    return Response(resultat)
