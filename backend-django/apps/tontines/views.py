"""Routes des tontines (`/api/tontines`, sans slash final)."""

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.core.permissions import EstAdminTontineOuSuperAdmin
from apps.tontines import services
from apps.tontines.serializers import (
    AjouterMembreSerializer,
    CreateTontineSerializer,
    DemandeAdhesionDetailSerializer,
    DemandeAdhesionSerializer,
    RepondreDemandeSerializer,
    RejoindreParCodeSerializer,
    ReponseDemandeCreeeSerializer,
    ReponseDemandeTraiteeSerializer,
    ReponseMembreRechercheSerializer,
    ReponseMessageTontineSerializer,
    TontineAdminSerializer,
    TontineAvecCreateurSerializer,
    TontineBaseSerializer,
    serialiser_demande,
    serialiser_tontine_admin,
    serialiser_tontine_avec_createur,
    serialiser_tontine_base,
)


@extend_schema(
    methods=["GET"],
    responses={200: TontineAvecCreateurSerializer(many=True)},
)
@extend_schema(
    methods=["POST"],
    request=CreateTontineSerializer,
    responses={201: TontineBaseSerializer},
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def collection(request):
    """`GET` : découverte. `POST` : création réservée aux administrateurs."""
    if request.method == "POST":
        permission = EstAdminTontineOuSuperAdmin()
        if not permission.has_permission(request, None):
            raise PermissionDenied(permission.message)
        return _creer(request)
    return _lister(request)


def _lister(request):
    """Découverte des tontines en attente de membres."""
    tontines = services.lister()
    return Response(
        [serialiser_tontine_avec_createur(tontine) for tontine in tontines]
    )


@extend_schema(responses={200: TontineAdminSerializer(many=True)})
@api_view(["GET"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def mes_tontines(request):
    """Tontines créées par l'administrateur connecté."""
    tontines = services.mes_tontines_admin(request.user.pk)
    return Response(
        [serialiser_tontine_admin(tontine) for tontine in tontines]
    )


def _creer(request):
    serialiseur = CreateTontineSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    tontine = services.creer(request.user.pk, serialiseur.validated_data)
    return Response(
        serialiser_tontine_base(tontine), status=status.HTTP_201_CREATED
    )


@extend_schema(
    request=RejoindreParCodeSerializer,
    responses={201: ReponseDemandeCreeeSerializer},
)
@api_view(["POST"])
def rejoindre_par_code(request):
    serialiseur = RejoindreParCodeSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    resultat = services.rejoindre_par_code(
        serialiseur.validated_data["codeInvitation"], request.user.pk
    )
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(
    request=None,
    responses={201: ReponseDemandeCreeeSerializer},
)
@api_view(["POST"])
def rejoindre(request, tontine_id):
    resultat = services.rejoindre(tontine_id, request.user.pk)
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(responses={200: DemandeAdhesionDetailSerializer})
@api_view(["GET"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def lire_demande(request, demande_id):
    return Response(services.lire_demande(demande_id, request.user.pk))


@extend_schema(responses={200: DemandeAdhesionSerializer(many=True)})
@api_view(["GET"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def lister_demandes(request, tontine_id):
    demandes = services.lister_demandes(tontine_id, request.user.pk)
    return Response(
        [serialiser_demande(demande) for demande in demandes]
    )


@extend_schema(
    request=None,
    responses={201: ReponseDemandeTraiteeSerializer},
)
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def accepter_demande(request, demande_id):
    resultat = services.repondre_demande(
        demande_id, request.user.pk, True
    )
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(
    request=RepondreDemandeSerializer,
    responses={201: ReponseDemandeTraiteeSerializer},
)
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def refuser_demande(request, demande_id):
    serialiseur = RepondreDemandeSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    resultat = services.repondre_demande(
        demande_id,
        request.user.pk,
        False,
        serialiseur.validated_data.get("motifRefus"),
    )
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(
    request=None,
    responses={201: ReponseMessageTontineSerializer},
)
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def exclure_membre(request, tontine_id, user_id):
    resultat = services.exclure_membre(
        tontine_id,
        user_id,
        request.user.pk,
        request.user.role == Role.SUPER_ADMIN,
    )
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(
    request=None,
    responses={201: TontineBaseSerializer},
)
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def demarrer(request, tontine_id):
    tontine = services.demarrer(
        tontine_id,
        request.user.pk,
        request.user.role == Role.SUPER_ADMIN,
    )
    return Response(
        serialiser_tontine_base(tontine), status=status.HTTP_201_CREATED
    )


@extend_schema(
    request=AjouterMembreSerializer,
    responses={201: ReponseMessageTontineSerializer},
)
@api_view(["POST"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def ajouter_membre(request, tontine_id):
    serialiseur = AjouterMembreSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    resultat = services.ajouter_membre(
        tontine_id,
        serialiseur.validated_data["userId"],
        request.user.pk,
        request.user.role == Role.SUPER_ADMIN,
    )
    return Response(resultat, status=status.HTTP_201_CREATED)


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="q",
            type=str,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Recherche sur nom, prénom, email ou téléphone.",
        )
    ],
    responses={200: ReponseMembreRechercheSerializer(many=True)},
)
@api_view(["GET"])
@permission_classes([EstAdminTontineOuSuperAdmin])
def rechercher_membres(request, tontine_id):
    resultat = services.rechercher_membres(
        tontine_id,
        request.query_params.get("q", ""),
        request.user.pk,
        request.user.role == Role.SUPER_ADMIN,
    )
    return Response(resultat)
