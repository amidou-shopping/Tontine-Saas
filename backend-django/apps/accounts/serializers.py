"""Sérialiseurs d'authentification et représentation publique d'un compte."""

from rest_framework import serializers

from apps.accounts.models import User
from apps.core.serializers import SerializerStrict

MOTIF_TELEPHONE = r"^\+221[0-9]{9}$"
MESSAGE_TELEPHONE = "Numéro sénégalais requis, format +221XXXXXXXXX."
MOTIF_CODE = r"^[0-9]{6}$"


def serialiser_utilisateur(utilisateur: User) -> dict:
    """Forme exacte du bloc `user` renvoyé par la connexion NestJS."""
    return {
        "id": str(utilisateur.pk),
        "email": utilisateur.email,
        "telephone": utilisateur.telephone,
        "nom": utilisateur.nom,
        "prenom": utilisateur.prenom,
        "role": utilisateur.role,
        "estPrincipal": utilisateur.est_principal,
    }


class InscriptionSerializer(SerializerStrict):
    email = serializers.EmailField(
        error_messages={"invalid": "Email invalide."}
    )
    telephone = serializers.RegexField(
        MOTIF_TELEPHONE,
        error_messages={"invalid": MESSAGE_TELEPHONE},
    )
    password = serializers.CharField(
        min_length=8,
        trim_whitespace=False,
        error_messages={
            "min_length": "Le mot de passe doit contenir au moins 8 caractères."
        },
    )
    nom = serializers.CharField(max_length=120)
    prenom = serializers.CharField(max_length=120)


class ConnexionSerializer(SerializerStrict):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)
    codeTotp = serializers.RegexField(
        MOTIF_CODE,
        required=False,
        error_messages={"invalid": "Le code 2FA doit contenir 6 chiffres."},
    )


class VerificationOtpSerializer(SerializerStrict):
    userId = serializers.CharField()
    code = serializers.RegexField(
        MOTIF_CODE,
        error_messages={"invalid": "Le code OTP doit contenir 6 chiffres."},
    )


class RenvoiOtpSerializer(SerializerStrict):
    userId = serializers.CharField()


class CodeTotpSerializer(SerializerStrict):
    code = serializers.RegexField(
        MOTIF_CODE,
        error_messages={"invalid": "Le code 2FA doit contenir 6 chiffres."},
    )


class MotDePasseOublieSerializer(SerializerStrict):
    email = serializers.EmailField(error_messages={"invalid": "Email invalide."})


class ReinitialisationMotDePasseSerializer(SerializerStrict):
    uid = serializers.CharField()
    token = serializers.CharField()
    newPassword = serializers.CharField(trim_whitespace=False)


class ChangementMotDePasseSerializer(SerializerStrict):
    currentPassword = serializers.CharField(trim_whitespace=False)
    newPassword = serializers.CharField(trim_whitespace=False)
    codeTotp = serializers.RegexField(
        MOTIF_CODE,
        required=False,
        error_messages={"invalid": "Le code 2FA doit contenir 6 chiffres."},
    )


# --- Schémas de réponse (documentation OpenAPI ; aucune logique) -------------


class UtilisateurPublicSerializer(serializers.Serializer):
    id = serializers.CharField()
    email = serializers.EmailField()
    telephone = serializers.CharField()
    nom = serializers.CharField()
    prenom = serializers.CharField()
    role = serializers.CharField()
    estPrincipal = serializers.BooleanField()


class ReponseInscriptionSerializer(serializers.Serializer):
    message = serializers.CharField()
    userId = serializers.CharField()


class ReponseOtpSerializer(serializers.Serializer):
    message = serializers.CharField()
    userId = serializers.CharField()


class ReponseMessageSerializer(serializers.Serializer):
    message = serializers.CharField()


class ReponseConnexionSerializer(serializers.Serializer):
    accessToken = serializers.CharField(allow_null=True)
    user = UtilisateurPublicSerializer()


class ReponseCsrfSerializer(serializers.Serializer):
    csrfToken = serializers.CharField()


class Reponse2faSetupSerializer(serializers.Serializer):
    otpauthUrl = serializers.CharField()
    secret = serializers.CharField()


class Reponse2faConfirmationSerializer(serializers.Serializer):
    message = serializers.CharField()
    recoveryCodes = serializers.ListField(child=serializers.CharField())


__all__ = [
    "CodeTotpSerializer",
    "ConnexionSerializer",
    "InscriptionSerializer",
    "RenvoiOtpSerializer",
    "VerificationOtpSerializer",
    "serialiser_utilisateur",
]
