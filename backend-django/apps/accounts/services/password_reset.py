"""Réinitialisation et changement de mot de passe.

Règles de sécurité :
- réponse générique anti-énumération pour la demande d'oubli ;
- lien construit uniquement depuis FRONTEND_BASE_URL (jamais l'en-tête Host) ;
- jeton Django (PasswordResetTokenGenerator) + uid base64, jamais stocké en clair ;
- invalidation de toutes les sessions après réinitialisation/changement sensible ;
- aucune journalisation de secret (mot de passe, jeton, uid, URL).
"""

import logging

from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework.exceptions import ValidationError

from apps.accounts.models import Role, User
from apps.accounts.tasks import (
    envoyer_email_confirmation_mot_de_passe_change,
    envoyer_email_reinitialisation_mot_de_passe,
)
from apps.audit.models import AuditLog
from apps.core.api_errors import RequeteInvalide, TropDeRequetes

logger = logging.getLogger(__name__)

MESSAGE_OUBLI = (
    "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé."
)
MESSAGE_LIEN_INVALIDE = "Lien invalide ou expiré. Refaites une demande."
MESSAGE_REINITIALISE = "Votre mot de passe a été réinitialisé."
MESSAGE_CHANGE = "Votre mot de passe a été modifié."

# Limitation de débit (Redis/cache)
OUBLI_MAX_PAR_IP = 5
OUBLI_MAX_PAR_EMAIL = 3
OUBLI_FENETRE_SECONDS = 60 * 60
RESET_MAX_PAR_IP = 10
RESET_FENETRE_SECONDS = 60 * 60
CHANGEMENT_MAX_PAR_UTILISATEUR = 5
CHANGEMENT_FENETRE_SECONDS = 60 * 60

_generateur_jeton = PasswordResetTokenGenerator()


def _incrementer(cle: str, fenetre_secondes: int) -> int:
    if cache.add(cle, 1, timeout=fenetre_secondes):
        return 1
    try:
        return cache.incr(cle)
    except ValueError:
        cache.set(cle, 1, timeout=fenetre_secondes)
        return 1


def _ip_requete(request) -> str:
    forwarded = (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    if forwarded and getattr(settings, "DERRIERE_PROXY", False):
        return forwarded
    return request.META.get("REMOTE_ADDR") or "inconnue"


def _normaliser_email(email: str) -> str:
    return (email or "").strip().lower()


def verifier_limite_oubli(request, email: str) -> None:
    """Lève 429 en cas d'abus. La vue renvoie toujours le même message public."""
    ip = _ip_requete(request)
    cle_ip = f"pwd-reset:ip:{ip}"
    cle_email = f"pwd-reset:email:{_normaliser_email(email)}"
    nb_ip = _incrementer(cle_ip, OUBLI_FENETRE_SECONDS)
    nb_email = _incrementer(cle_email, OUBLI_FENETRE_SECONDS)
    if nb_ip > OUBLI_MAX_PAR_IP or nb_email > OUBLI_MAX_PAR_EMAIL:
        raise TropDeRequetes("Trop de tentatives. Réessayez plus tard.")


def verifier_limite_reinitialisation(request) -> None:
    ip = _ip_requete(request)
    nb = _incrementer(f"pwd-reset-confirm:ip:{ip}", RESET_FENETRE_SECONDS)
    if nb > RESET_MAX_PAR_IP:
        raise TropDeRequetes("Trop de tentatives. Réessayez plus tard.")


def verifier_limite_changement(utilisateur) -> None:
    nb = _incrementer(
        f"pwd-change:user:{utilisateur.pk}", CHANGEMENT_FENETRE_SECONDS
    )
    if nb > CHANGEMENT_MAX_PAR_UTILISATEUR:
        raise TropDeRequetes("Trop de tentatives. Réessayez plus tard.")


def _compte_eligible_pour_reinitialisation(utilisateur: User) -> bool:
    return (
        utilisateur.is_active
        and not utilisateur.is_blocked
        and utilisateur.is_verified
        and utilisateur.role != Role.SUPER_ADMIN
    )


def _construire_lien(uidb64: str, token: str) -> str:
    base = settings.FRONTEND_BASE_URL.rstrip("/")
    if not base:
        # DEBUG sans FRONTEND_BASE_URL : on refuse de générer un lien.
        raise RequeteInvalide(MESSAGE_LIEN_INVALIDE)
    return f"{base}/reinitialiser-mot-de-passe?uid={uidb64}&token={token}"


def demander_reinitialisation(request, email: str) -> None:
    """Déclenche l'envoi si le compte est éligible. Ne révèle jamais l'existence."""
    email_normalise = _normaliser_email(email)
    verifier_limite_oubli(request, email_normalise)
    if not email_normalise:
        return

    utilisateur = User.objects.filter(email__iexact=email_normalise).first()
    if utilisateur is None or not _compte_eligible_pour_reinitialisation(utilisateur):
        return

    uidb64 = urlsafe_base64_encode(force_bytes(utilisateur.pk))
    token = _generateur_jeton.make_token(utilisateur)
    lien = _construire_lien(uidb64, token)

    # Le lien (qui contient le jeton) n'est jamais journalisé.
    envoyer_email_reinitialisation_mot_de_passe.delay(utilisateur.email, lien)
    logger.info("Demande de réinitialisation de mot de passe traitée.")


def _obtenir_utilisateur_depuis_uid(uidb64: str):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        return User.objects.filter(pk=uid).first()
    except (TypeError, ValueError, OverflowError, DjangoValidationError):
        return None


def _valider_nouveau_mot_de_passe(mot_de_passe: str, utilisateur: User) -> None:
    try:
        validate_password(mot_de_passe, user=utilisateur)
    except DjangoValidationError as exc:
        raise ValidationError(list(exc.messages))


def invalider_sessions_utilisateur(utilisateur: User, *, conserver_cle: str | None = None) -> None:
    """Invalide toutes les sessions DB appartenant à l'utilisateur."""
    cle_utilisateur = str(utilisateur.pk)
    for session in Session.objects.filter(expire_date__gte=timezone.now()).iterator():
        donnees = session.get_decoded()
        if str(donnees.get("_auth_user_id")) == cle_utilisateur:
            if conserver_cle and session.session_key == conserver_cle:
                continue
            session.delete()


def reinitialiser_mot_de_passe(request, *, uidb64: str, token: str, nouveau_mot_de_passe: str) -> None:
    verifier_limite_reinitialisation(request)

    utilisateur = _obtenir_utilisateur_depuis_uid(uidb64)
    if utilisateur is None or not _compte_eligible_pour_reinitialisation(utilisateur):
        raise RequeteInvalide(MESSAGE_LIEN_INVALIDE)

    if not _generateur_jeton.check_token(utilisateur, token):
        raise RequeteInvalide(MESSAGE_LIEN_INVALIDE)

    _valider_nouveau_mot_de_passe(nouveau_mot_de_passe, utilisateur)

    utilisateur.set_password(nouveau_mot_de_passe)
    utilisateur.save(update_fields=["password", "updated_at"])
    invalider_sessions_utilisateur(utilisateur)

    AuditLog.objects.create(
        action="REINITIALISATION_MOT_DE_PASSE",
        cible=str(utilisateur.pk),
        details="Réinitialisation du mot de passe via lien e-mail.",
        acteur_id=str(utilisateur.pk),
    )
    envoyer_email_confirmation_mot_de_passe_change.delay(utilisateur.email)
    logger.info("Mot de passe réinitialisé pour un compte.")


def changer_mot_de_passe(request, *, mot_de_passe_actuel: str, nouveau_mot_de_passe: str, code_totp: str | None = None) -> None:
    utilisateur = request.user
    verifier_limite_changement(utilisateur)

    if not utilisateur.check_password(mot_de_passe_actuel):
        raise RequeteInvalide("Le mot de passe actuel est incorrect.")

    if mot_de_passe_actuel == nouveau_mot_de_passe:
        raise RequeteInvalide(
            "Le nouveau mot de passe doit être différent de l'actuel."
        )

    if utilisateur.role == Role.SUPER_ADMIN:
        from apps.accounts.services.totp import verifier_code

        if not code_totp:
            from apps.core.api_errors import DeuxFADemandee

            raise DeuxFADemandee()
        if not verifier_code(utilisateur.totp_secret, code_totp):
            from apps.core.api_errors import DeuxFAInvalide

            raise DeuxFAInvalide()

    _valider_nouveau_mot_de_passe(nouveau_mot_de_passe, utilisateur)

    utilisateur.set_password(nouveau_mot_de_passe)
    utilisateur.save(update_fields=["password", "updated_at"])

    # Conserver la session courante, invalider les autres.
    update_session_auth_hash(request, utilisateur)
    cle_courante = getattr(request.session, "session_key", None)
    invalider_sessions_utilisateur(utilisateur, conserver_cle=cle_courante)

    AuditLog.objects.create(
        action="CHANGEMENT_MOT_DE_PASSE",
        cible=str(utilisateur.pk),
        details="Changement du mot de passe depuis l'espace connecté.",
        acteur_id=str(utilisateur.pk),
    )
    envoyer_email_confirmation_mot_de_passe_change.delay(utilisateur.email)
    logger.info("Mot de passe modifié pour un compte connecté.")
