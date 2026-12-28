"""Routes d'authentification (`/api/auth`)."""

from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.serializers import (
    ChangementMotDePasseSerializer,
    CodeTotpSerializer,
    ConnexionSerializer,
    InscriptionSerializer,
    MotDePasseOublieSerializer,
    ReinitialisationMotDePasseSerializer,
    Reponse2faConfirmationSerializer,
    Reponse2faSetupSerializer,
    ReponseConnexionSerializer,
    ReponseCsrfSerializer,
    ReponseInscriptionSerializer,
    ReponseMessageSerializer,
    ReponseOtpSerializer,
    RenvoiOtpSerializer,
    VerificationOtpSerializer,
    serialiser_utilisateur,
)
from apps.accounts.services import auth as service_auth
from apps.accounts.services import password_reset as service_password_reset
from apps.core.permissions import EstSuperAdmin


@extend_schema(
    request=InscriptionSerializer,
    responses={201: ReponseInscriptionSerializer},
)
@api_view(["POST"])
@permission_classes([AllowAny])
def inscription(request):
    """Inscription publique : crée toujours un MEMBER non vérifié."""
    serialiseur = InscriptionSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    utilisateur = service_auth.inscrire(serialiseur.validated_data)
    return Response(
        {
            "message": (
                "Compte créé. Un code de vérification a été envoyé à votre "
                "adresse email."
            ),
            "userId": str(utilisateur.pk),
        },
        status=status.HTTP_201_CREATED,
    )


@extend_schema(
    request=VerificationOtpSerializer,
    responses={200: ReponseOtpSerializer},
)
@api_view(["POST"])
@permission_classes([AllowAny])
def verifier_code_otp(request):
    serialiseur = VerificationOtpSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    utilisateur = service_auth.verifier_otp(serialiseur.validated_data)
    return Response(
        {
            "message": "Adresse email vérifiée avec succès.",
            "userId": str(utilisateur.pk),
        }
    )


@extend_schema(
    request=RenvoiOtpSerializer,
    responses={200: ReponseMessageSerializer},
)
@api_view(["POST"])
@permission_classes([AllowAny])
def renvoyer_code_otp(request):
    serialiseur = RenvoiOtpSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    service_auth.renvoyer_otp(serialiseur.validated_data)
    return Response(
        {
            "message": (
                "Un nouveau code de vérification a été envoyé à votre adresse "
                "email."
            )
        }
    )


@extend_schema(
    request=ConnexionSerializer,
    responses={200: ReponseConnexionSerializer},
)
@api_view(["POST"])
@permission_classes([AllowAny])
def connexion(request):
    serialiseur = ConnexionSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    utilisateur = service_auth.connecter(request, serialiseur.validated_data)
    return Response(
        {
            "accessToken": None,
            "user": serialiser_utilisateur(utilisateur),
        }
    )


@extend_schema(responses={200: ReponseCsrfSerializer})
@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def jeton_csrf(request):
    return Response({"csrfToken": get_token(request)})


@extend_schema(request=None, responses={200: ReponseMessageSerializer})
@api_view(["POST"])
def deconnexion(request):
    service_auth.deconnecter(request)
    return Response({"message": "Déconnecté."})


@extend_schema(request=None, responses={200: Reponse2faSetupSerializer})
@api_view(["POST"])
@permission_classes([EstSuperAdmin])
def preparer_2fa(request):
    secret, url = service_auth.preparer_2fa(request.user)
    return Response({"otpauthUrl": url, "secret": secret})


@extend_schema(
    request=CodeTotpSerializer,
    responses={200: Reponse2faConfirmationSerializer},
)
@api_view(["POST"])
@permission_classes([EstSuperAdmin])
def confirmer_2fa(request):
    serialiseur = CodeTotpSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    codes = service_auth.confirmer_2fa(
        request.user, serialiseur.validated_data["code"]
    )
    return Response({"message": "2FA activée.", "recoveryCodes": codes})


@extend_schema(
    request=CodeTotpSerializer,
    responses={200: ReponseMessageSerializer},
)
@api_view(["POST"])
def desactiver_2fa(request):
    serialiseur = CodeTotpSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    service_auth.desactiver_2fa(
        request.user, serialiseur.validated_data["code"]
    )
    return Response({"message": "2FA désactivée."})


@extend_schema(request=MotDePasseOublieSerializer, responses={200: ReponseMessageSerializer})
@api_view(["POST"])
@permission_classes([AllowAny])
def mot_de_passe_oublie(request):
    serialiseur = MotDePasseOublieSerializer(data=request.data)
    # Réponse générique même si l'email est mal formé (anti-énumération).
    if serialiseur.is_valid():
        email = serialiseur.validated_data["email"]
    else:
        email = (request.data.get("email") or "") if isinstance(request.data, dict) else ""
    service_password_reset.demander_reinitialisation(request, email)
    return Response({"message": service_password_reset.MESSAGE_OUBLI})


@extend_schema(request=ReinitialisationMotDePasseSerializer, responses={200: ReponseMessageSerializer})
@api_view(["POST"])
@permission_classes([AllowAny])
def mot_de_passe_reinitialiser(request):
    serialiseur = ReinitialisationMotDePasseSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    service_password_reset.reinitialiser_mot_de_passe(
        request,
        uidb64=serialiseur.validated_data["uid"],
        token=serialiseur.validated_data["token"],
        nouveau_mot_de_passe=serialiseur.validated_data["newPassword"],
    )
    return Response({"message": service_password_reset.MESSAGE_REINITIALISE})


@extend_schema(request=ChangementMotDePasseSerializer, responses={200: ReponseMessageSerializer})
@api_view(["POST"])
def mot_de_passe_changer(request):
    serialiseur = ChangementMotDePasseSerializer(data=request.data)
    serialiseur.is_valid(raise_exception=True)
    service_password_reset.changer_mot_de_passe(
        request,
        mot_de_passe_actuel=serialiseur.validated_data["currentPassword"],
        nouveau_mot_de_passe=serialiseur.validated_data["newPassword"],
        code_totp=serialiseur.validated_data.get("codeTotp"),
    )
    return Response({"message": service_password_reset.MESSAGE_CHANGE})
