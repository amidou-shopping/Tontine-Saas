"""Tests de réinitialisation et changement de mot de passe."""

import re

import pyotp
import pytest
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.contrib.sessions.models import Session
from django.core import mail
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db

URL_OUBLI = "/api/auth/mot-de-passe-oublie"
URL_RESET = "/api/auth/mot-de-passe-reinitialiser"
URL_CHANGE = "/api/auth/mot-de-passe-changer"
URL_LOGIN = "/api/auth/login"
URL_CSRF = "/api/auth/csrf"
MESSAGE_OUBLI = "Si un compte existe pour cette adresse, un e-mail vient d'être envoyé."
MESSAGE_LIEN_INVALIDE = "Lien invalide ou expiré. Refaites une demande."


def _uid(user):
    return urlsafe_base64_encode(force_bytes(user.pk))


def _token(user):
    return PasswordResetTokenGenerator().make_token(user)


def _extraire_lien_reset():
    corps = mail.outbox[-1].body
    match = re.search(r"(https?://\S+/reinitialiser-mot-de-passe\S+)", corps)
    assert match, "Lien de réinitialisation absent de l'email."
    return match.group(1)


def _connecter(client: APIClient, email: str, password: str, code_totp=None):
    payload = {"email": email, "password": password}
    if code_totp:
        payload["codeTotp"] = code_totp
    return client.post(URL_LOGIN, payload, format="json")


def _auth_client(utilisateur: User, mot_de_passe="MotDePasse123!"):
    client = APIClient()
    # get csrf
    rep = client.get(URL_CSRF)
    assert rep.status_code == 200
    token = rep.json()["csrfToken"]
    client.credentials(HTTP_X_CSRFTOKEN=token)
    # login
    rep = _connecter(client, utilisateur.email, mot_de_passe)
    assert rep.status_code == 200, rep.content
    # refresh csrf after login
    rep = client.get(URL_CSRF)
    client.credentials(HTTP_X_CSRFTOKEN=rep.json()["csrfToken"])
    return client


def _creer_super_admin_2fa(creer_utilisateur):
    user = creer_utilisateur(role=Role.SUPER_ADMIN)
    user.totp_secret = pyotp.random_base32()
    user.totp_actif = True
    user.save(update_fields=["totp_secret", "totp_actif", "updated_at"])
    return user


def test_oubli_compte_existant_envoie_email_et_reponse_generique(client_api, creer_utilisateur):
    user = creer_utilisateur(email="reset-ok@example.com")
    mail.outbox.clear()

    rep = client_api.post(URL_OUBLI, {"email": user.email}, format="json")

    assert rep.status_code == 200
    assert rep.json() == {"message": MESSAGE_OUBLI}
    assert len(mail.outbox) == 1
    lien = _extraire_lien_reset()
    assert "uid=" in lien and "token=" in lien
    assert lien.startswith("http://localhost:3000/reinitialiser-mot-de-passe")


@pytest.mark.parametrize(
    "cas",
    ["inconnu", "suspendu", "non_verifie", "inactif", "super_admin", "mal_forme"],
)
def test_oubli_reponse_generique_sans_email(client_api, creer_utilisateur, cas):
    mail.outbox.clear()
    if cas == "inconnu":
        email = "nexistepas@example.com"
    elif cas == "suspendu":
        email = creer_utilisateur(email="sus@example.com", is_blocked=True).email
    elif cas == "non_verifie":
        email = creer_utilisateur(email="nv@example.com", is_verified=False).email
    elif cas == "inactif":
        email = creer_utilisateur(email="ina@example.com", is_active=False).email
    elif cas == "super_admin":
        email = creer_utilisateur(email="sa@example.com", role=Role.SUPER_ADMIN).email
    else:
        email = "pas-un-email"

    rep = client_api.post(URL_OUBLI, {"email": email}, format="json")

    assert rep.status_code == 200
    assert rep.json() == {"message": MESSAGE_OUBLI}
    assert len(mail.outbox) == 0


def test_oubli_ne_journalise_pas_le_secret(client_api, creer_utilisateur, caplog):
    user = creer_utilisateur(email="log@example.com")
    mail.outbox.clear()
    with caplog.at_level("INFO"):
        rep = client_api.post(URL_OUBLI, {"email": user.email}, format="json")
    assert rep.status_code == 200
    # le token/lien ne doit pas apparaître dans les logs
    lien = _extraire_lien_reset()
    token = re.search(r"token=([^&\s]+)", lien).group(1)
    for record in caplog.records:
        assert token not in record.getMessage()
        assert "uid=" not in record.getMessage() or MESSAGE_OUBLI in record.getMessage()


def test_oubli_throttle_ip(client_api, creer_utilisateur, settings):
    # 5 demandes/heure/IP
    for i in range(5):
        email = creer_utilisateur(email=f"t{i}@example.com").email
        rep = client_api.post(URL_OUBLI, {"email": email}, format="json")
        assert rep.status_code == 200
    rep = client_api.post(URL_OUBLI, {"email": "encore@example.com"}, format="json")
    assert rep.status_code == 429


def test_oubli_throttle_email(client_api, creer_utilisateur):
    user = creer_utilisateur(email="throttle-email@example.com")
    for i in range(3):
        rep = client_api.post(URL_OUBLI, {"email": user.email}, format="json")
        assert rep.status_code == 200
    rep = client_api.post(URL_OUBLI, {"email": user.email}, format="json")
    assert rep.status_code == 429


def test_reinitialisation_succes_invalide_sessions_et_confirme(client_api, creer_utilisateur):
    user = creer_utilisateur(email="okreset@example.com")
    ancien_hash = user.password
    # créer une session existante
    client_api.force_login(user)
    assert Session.objects.count() >= 1

    mail.outbox.clear()
    rep = client_api.post(URL_OUBLI, {"email": user.email}, format="json")
    assert rep.status_code == 200
    lien = _extraire_lien_reset()
    uid = re.search(r"uid=([^&]+)", lien).group(1)
    token = re.search(r"token=([^&\s]+)", lien).group(1)

    rep = client_api.post(
        URL_RESET,
        {"uid": uid, "token": token, "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 200
    assert rep.json() == {"message": "Votre mot de passe a été réinitialisé."}

    user.refresh_from_db()
    assert user.password != ancien_hash
    assert user.check_password("NouveauMotDePasse123!")
    # sessions invalidées
    assert Session.objects.count() == 0
    # audit sans secret
    log = AuditLog.objects.get(action="REINITIALISATION_MOT_DE_PASSE", cible=str(user.pk))
    assert "NouveauMotDePasse123" not in (log.details or "")
    assert token not in (log.details or "")
    # email de confirmation envoyé
    assert len(mail.outbox) == 2  # reset + confirmation
    assert "modifié" in mail.outbox[-1].body.lower() or "modifi" in mail.outbox[-1].subject.lower()


def test_reinitialisation_token_invalide(client_api, creer_utilisateur):
    user = creer_utilisateur(email="badtoken@example.com")
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": "mauvais-token", "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 400
    assert rep.json()["message"] == MESSAGE_LIEN_INVALIDE


def test_reinitialisation_uid_invalide(client_api):
    rep = client_api.post(
        URL_RESET,
        {"uid": "not-a-uid", "token": "x", "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 400
    assert rep.json()["message"] == MESSAGE_LIEN_INVALIDE


def test_reinitialisation_refuse_super_admin(client_api, creer_utilisateur):
    user = creer_utilisateur(email="sa-reset@example.com", role=Role.SUPER_ADMIN)
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": _token(user), "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 400
    assert rep.json()["message"] == MESSAGE_LIEN_INVALIDE
    user.refresh_from_db()
    assert user.check_password("MotDePasse123!")


def test_reinitialisation_refuse_mot_de_passe_faible(client_api, creer_utilisateur):
    user = creer_utilisateur(email="weak@example.com")
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": _token(user), "newPassword": "123"},
        format="json",
    )
    assert rep.status_code == 400
    user.refresh_from_db()
    assert user.check_password("MotDePasse123!")


def test_reinitialisation_jeton_usage_unique(client_api, creer_utilisateur):
    user = creer_utilisateur(email="once@example.com")
    token = _token(user)
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": token, "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 200
    # reuse same token
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": token, "newPassword": "EncoreUnAutre123!"},
        format="json",
    )
    assert rep.status_code == 400
    assert rep.json()["message"] == MESSAGE_LIEN_INVALIDE
    user.refresh_from_db()
    assert user.check_password("NouveauMotDePasse123!")


def test_reinitialisation_pas_de_connexion_auto(client_api, creer_utilisateur):
    user = creer_utilisateur(email="nologin@example.com")
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": _token(user), "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 200
    # no session cookie set / no auth
    rep2 = client_api.get("/api/member/profil")
    assert rep2.status_code in (401, 403)


def test_reinitialisation_throttle_ip(client_api, creer_utilisateur):
    for i in range(10):
        user = creer_utilisateur(email=f"rt{i}@example.com")
        rep = client_api.post(
            URL_RESET,
            {"uid": _uid(user), "token": "bad", "newPassword": "NouveauMotDePasse123!"},
            format="json",
        )
        assert rep.status_code == 400
    user = creer_utilisateur(email="rt-last@example.com")
    rep = client_api.post(
        URL_RESET,
        {"uid": _uid(user), "token": "bad", "newPassword": "NouveauMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 429


def test_changement_mot_de_passe_succes(creer_utilisateur):
    user = creer_utilisateur(email="change@example.com")
    client = _auth_client(user)
    mail.outbox.clear()

    rep = client.post(
        URL_CHANGE,
        {"currentPassword": "MotDePasse123!", "newPassword": "AutreMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 200
    assert rep.json() == {"message": "Votre mot de passe a été modifié."}
    user.refresh_from_db()
    assert user.check_password("AutreMotDePasse123!")
    # session courante reste valide
    rep = client.get("/api/member/profil")
    assert rep.status_code == 200
    # audit
    assert AuditLog.objects.filter(action="CHANGEMENT_MOT_DE_PASSE", cible=str(user.pk)).exists()
    assert len(mail.outbox) == 1


def test_changement_refuse_mauvais_mot_de_passe_actuel(creer_utilisateur):
    user = creer_utilisateur(email="badcur@example.com")
    client = _auth_client(user)
    rep = client.post(
        URL_CHANGE,
        {"currentPassword": "Mauvais123!", "newPassword": "AutreMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 400
    user.refresh_from_db()
    assert user.check_password("MotDePasse123!")


def test_changement_refuse_mot_de_passe_identique(creer_utilisateur):
    user = creer_utilisateur(email="same@example.com")
    client = _auth_client(user)
    rep = client.post(
        URL_CHANGE,
        {"currentPassword": "MotDePasse123!", "newPassword": "MotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 400


def test_changement_super_admin_exige_totp(creer_utilisateur):
    user = _creer_super_admin_2fa(creer_utilisateur)
    client = APIClient()
    rep = client.get(URL_CSRF)
    client.credentials(HTTP_X_CSRFTOKEN=rep.json()["csrfToken"])
    rep = _connecter(client, user.email, "MotDePasse123!", code_totp=pyotp.TOTP(user.totp_secret).now())
    assert rep.status_code == 200
    rep = client.get(URL_CSRF)
    client.credentials(HTTP_X_CSRFTOKEN=rep.json()["csrfToken"])

    rep = client.post(
        URL_CHANGE,
        {"currentPassword": "MotDePasse123!", "newPassword": "AutreMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 401
    assert rep.json().get("code") == "2FA_REQUIRED"

    rep = client.post(
        URL_CHANGE,
        {"currentPassword": "MotDePasse123!", "newPassword": "AutreMotDePasse123!", "codeTotp": "000000"},
        format="json",
    )
    assert rep.status_code == 401
    assert rep.json().get("code") == "2FA_INVALIDE"

    rep = client.post(
        URL_CHANGE,
        {
            "currentPassword": "MotDePasse123!",
            "newPassword": "AutreMotDePasse123!",
            "codeTotp": pyotp.TOTP(user.totp_secret).now(),
        },
        format="json",
    )
    assert rep.status_code == 200
    user.refresh_from_db()
    assert user.check_password("AutreMotDePasse123!")


def test_changement_invalide_autres_sessions(creer_utilisateur):
    user = creer_utilisateur(email="sessions@example.com")
    old_client = _auth_client(user)
    # old_client session is active
    new_client = _auth_client(user)
    # change password from new_client
    rep = new_client.post(
        URL_CHANGE,
        {"currentPassword": "MotDePasse123!", "newPassword": "AutreMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 200
    # new session still works
    assert new_client.get("/api/member/profil").status_code == 200
    # old session invalidated
    assert old_client.get("/api/member/profil").status_code in (401, 403)


def test_changement_throttle_utilisateur(creer_utilisateur):
    user = creer_utilisateur(email="throttle-change@example.com")
    client = _auth_client(user)
    for i in range(5):
        rep = client.post(
            URL_CHANGE,
            {"currentPassword": "mauvais", "newPassword": "AutreMotDePasse123!"},
            format="json",
        )
        assert rep.status_code == 400
    rep = client.post(
        URL_CHANGE,
        {"currentPassword": "mauvais", "newPassword": "AutreMotDePasse123!"},
        format="json",
    )
    assert rep.status_code == 429
