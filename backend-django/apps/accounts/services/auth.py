"""Services d'authentification : inscription, OTP, session et 2FA.

Les règles reproduisent `backend/src/auth/auth.service.ts` :

- inscription publique toujours `MEMBER`, email et téléphone uniques ;
- code OTP à 6 chiffres, TTL 5 minutes, 5 tentatives, renvoi limité ;
- connexion limitée à 5 tentatives par email et 15 minutes ;
- compte bloqué et email non vérifié refusés ;
- SUPER_ADMIN : code TOTP obligatoire en plus du mot de passe.
"""

import logging
import uuid
from functools import lru_cache

from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, transaction
from django.db.models import Q
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.accounts.models import CodeRecuperation, Role, User
from apps.accounts.services import otp as service_otp
from apps.accounts.services.totp import (
    construire_otpauth_url,
    generer_codes_recuperation,
    generer_secret,
    hacher_code_recuperation,
    verifier_code,
)
from apps.core.api_errors import (
    Conflit,
    DeuxFADemandee,
    DeuxFAInvalide,
    RequeteInvalide,
)

logger = logging.getLogger(__name__)

MESSAGE_CODE_INTROUVABLE = (
    "Code expiré ou introuvable. Demandez un nouveau code."
)


@lru_cache(maxsize=1)
def _hachage_factice() -> str:
    """Hash jetable pour comparer un mot de passe quand le compte n'existe pas.

    Évite de révéler l'existence d'un email par une différence de temps de
    réponse (même intention que la référence NestJS).
    """
    return make_password("mot-de-passe-factice-inexistant")


def _identifiant_uuid(valeur, message: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(valeur))
    except (ValueError, TypeError, AttributeError) as exc:
        raise RequeteInvalide(message) from exc


def inscrire(donnees: dict) -> User:
    """Crée un MEMBER non vérifié et envoie le premier code OTP."""
    email = donnees["email"]
    telephone = donnees["telephone"]

    if User.objects.filter(Q(email=email) | Q(telephone=telephone)).exists():
        raise Conflit(
            "Un compte existe déjà avec cet email ou ce numéro."
        )

    try:
        with transaction.atomic():
            utilisateur = User.objects.create_user(
                email=email,
                telephone=telephone,
                password=donnees["password"],
                nom=donnees["nom"],
                prenom=donnees["prenom"],
                role=Role.MEMBER,
                is_verified=False,
            )
            service_otp.envoyer_otp(utilisateur, est_initial=True)
    except IntegrityError as exc:
        raise Conflit(
            "Un compte existe déjà avec cet email ou ce numéro."
        ) from exc

    return utilisateur


def verifier_otp(donnees: dict) -> User:
    """Consomme le code et marque l'adresse email comme vérifiée."""
    identifiant = _identifiant_uuid(donnees["userId"], MESSAGE_CODE_INTROUVABLE)
    service_otp.verifier_otp(identifiant, donnees["code"])

    utilisateur = User.objects.filter(pk=identifiant).first()
    if utilisateur is None:
        raise RequeteInvalide(MESSAGE_CODE_INTROUVABLE)

    if not utilisateur.is_verified:
        utilisateur.is_verified = True
        utilisateur.save(update_fields=["is_verified", "updated_at"])
    return utilisateur


def renvoyer_otp(donnees: dict) -> None:
    """Renvoie un code, sous réserve du compte non encore vérifié."""
    identifiant = _identifiant_uuid(donnees["userId"], "Utilisateur introuvable.")
    utilisateur = User.objects.filter(pk=identifiant).first()
    if utilisateur is None:
        raise RequeteInvalide("Utilisateur introuvable.")
    if utilisateur.is_verified:
        raise RequeteInvalide("Cette adresse email est déjà vérifiée.")
    service_otp.envoyer_otp(utilisateur)


def _verifier_2fa(utilisateur: User, code: str | None) -> None:
    if not code:
        raise DeuxFADemandee()
    if (
        not utilisateur.totp_secret
        or not utilisateur.totp_actif
        or not verifier_code(utilisateur.totp_secret, code)
    ):
        raise DeuxFAInvalide()


def connecter(request, donnees: dict) -> User:
    """Valide les identifiants, la 2FA, puis ouvre une session Django."""
    email = donnees["email"].strip().lower()
    service_otp.verifier_limite_connexion(email)

    utilisateur = User.objects.filter(email=email).first()
    mot_de_passe_valide = (
        check_password(donnees["password"], utilisateur.password)
        if utilisateur is not None
        else check_password(donnees["password"], _hachage_factice())
    )

    if utilisateur is None or not mot_de_passe_valide:
        raise AuthenticationFailed("Identifiants invalides.")
    if utilisateur.is_blocked:
        raise AuthenticationFailed("Compte suspendu. Contactez le support.")
    if not utilisateur.is_verified:
        raise AuthenticationFailed(
            "Veuillez d'abord vérifier votre adresse email."
        )

    if utilisateur.role == Role.SUPER_ADMIN:
        _verifier_2fa(utilisateur, donnees.get("codeTotp"))

    service_otp.reinitialiser_limite_connexion(email)
    django_login(
        request._request,
        utilisateur,
        backend="apps.core.backends.TontineModelBackend",
    )
    return utilisateur


def deconnecter(request) -> None:
    django_logout(request._request)


def preparer_2fa(utilisateur: User) -> tuple[str, str]:
    """Retourne le secret et l'URL de provisioning.

    Un secret déjà actif n'est jamais remplacé silencieusement : le même est
    renvoyé, ce qui rend l'appel idempotent pour un SUPER_ADMIN enrôlé par CLI.
    """
    if not utilisateur.totp_secret:
        utilisateur.totp_secret = generer_secret()
        utilisateur.save(update_fields=["totp_secret", "updated_at"])
    return (
        utilisateur.totp_secret,
        construire_otpauth_url(utilisateur.totp_secret, utilisateur.email),
    )


def confirmer_2fa(utilisateur: User, code: str) -> list[str]:
    """Active la 2FA et remplace les codes de récupération."""
    if not utilisateur.totp_secret:
        raise RequeteInvalide(
            "Aucun secret 2FA. Lancez la configuration avant de confirmer."
        )
    if not verifier_code(utilisateur.totp_secret, code):
        raise RequeteInvalide("Code 2FA invalide.")

    codes = generer_codes_recuperation()
    with transaction.atomic():
        utilisateur.totp_actif = True
        utilisateur.save(update_fields=["totp_actif", "updated_at"])
        CodeRecuperation.objects.filter(user=utilisateur).delete()
        CodeRecuperation.objects.bulk_create(
            [
                CodeRecuperation(
                    user=utilisateur,
                    code_hash=hacher_code_recuperation(code_recovery),
                )
                for code_recovery in codes
            ]
        )
    return codes


def desactiver_2fa(utilisateur: User, code: str) -> None:
    """Désactive la 2FA, sauf pour un SUPER_ADMIN où elle est obligatoire."""
    if utilisateur.role == Role.SUPER_ADMIN:
        raise PermissionDenied(
            "La 2FA est obligatoire pour un SUPER_ADMIN."
        )
    if not utilisateur.totp_actif or not utilisateur.totp_secret:
        raise RequeteInvalide("La 2FA n'est pas activée.")
    if not verifier_code(utilisateur.totp_secret, code):
        raise RequeteInvalide("Code 2FA invalide.")

    with transaction.atomic():
        utilisateur.totp_actif = False
        # Remise à zéro volontaire : la 2FA est désactivée.
        utilisateur.totp_secret = ""  # nosec B105
        utilisateur.save(
            update_fields=["totp_actif", "totp_secret", "updated_at"]
        )
        CodeRecuperation.objects.filter(user=utilisateur).delete()
