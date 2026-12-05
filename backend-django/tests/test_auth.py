"""Authentification : inscription, OTP, session, CSRF et 2FA TOTP."""

import re
import uuid

import pyotp
import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import CodeRecuperation, Role, User
from apps.accounts.services import otp as service_otp

pytestmark = pytest.mark.django_db

URL_INSCRIPTION = "/api/auth/register"
URL_VERIFICATION = "/api/auth/verify-otp"
URL_RENVOI = "/api/auth/resend-otp"
URL_CONNEXION = "/api/auth/login"
URL_DECONNEXION = "/api/auth/logout"
URL_CSRF = "/api/auth/csrf"


def _identifiants(email=None):
    suffixe = uuid.uuid4().hex[:10]
    return {
        "email": email or f"membre-{suffixe}@example.com",
        "telephone": f"+22177{uuid.uuid4().int % 10_000_000:07d}",
        "password": "MotDePasse123!",
        "nom": "Ndiaye",
        "prenom": "Awa",
    }


def _code_du_dernier_mail() -> str:
    corps = mail.outbox[-1].body
    resultat = re.search(r"\b(\d{6})\b", corps)
    assert resultat is not None, "Aucun code OTP à six chiffres dans l'email."
    return resultat.group(1)


def _inscrire(client_api, **extra):
    donnees = _identifiants()
    donnees.update(extra)
    reponse = client_api.post(URL_INSCRIPTION, donnees, format="json")
    assert reponse.status_code == 201, reponse.content
    return donnees


def _code_totp(utilisateur) -> str:
    return pyotp.TOTP(utilisateur.totp_secret).now()


def _creer_super_admin_avec_2fa(creer_utilisateur):
    utilisateur = creer_utilisateur(role=Role.SUPER_ADMIN)
    utilisateur.totp_secret = pyotp.random_base32()
    utilisateur.totp_actif = True
    utilisateur.save(update_fields=["totp_secret", "totp_actif", "updated_at"])
    return utilisateur


def test_inscription_cree_un_member_non_verifie_et_envoie_l_otp(client_api):
    donnees = _inscrire(client_api)

    reponse = client_api.post(URL_INSCRIPTION, donnees, format="json")
    assert reponse.status_code == 409
    assert (
        reponse.json()["message"]
        == "Un compte existe déjà avec cet email ou ce numéro."
    )

    utilisateur = User.objects.get(email=donnees["email"])
    assert utilisateur.role == Role.MEMBER
    assert utilisateur.is_verified is False
    assert utilisateur.est_principal is False
    assert utilisateur.check_password(donnees["password"]) is True
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [donnees["email"]]
    assert re.fullmatch(r"\d{6}", _code_du_dernier_mail())


def test_inscription_repond_le_contrat_et_ne_divulgue_aucun_secret(client_api):
    donnees = _identifiants()
    reponse = client_api.post(URL_INSCRIPTION, donnees, format="json")

    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["userId"] == str(User.objects.get(email=donnees["email"]).pk)
    assert corps["message"] == (
        "Compte créé. Un code de vérification a été envoyé à votre adresse email."
    )
    assert "password" not in corps
    assert "passwordHash" not in corps
    assert "role" not in corps


def test_inscription_refuse_les_champs_non_declares(client_api):
    donnees = _identifiants()
    donnees["role"] = Role.SUPER_ADMIN

    reponse = client_api.post(URL_INSCRIPTION, donnees, format="json")

    assert reponse.status_code == 400
    assert any("role" in message for message in reponse.json()["message"])
    assert not User.objects.filter(email=donnees["email"]).exists()


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("email", "pas-un-email"),
        ("telephone", "771234567"),
        ("telephone", "+22177123456"),
        ("password", "court"),
    ],
)
def test_inscription_valide_les_formats(client_api, champ, valeur):
    donnees = _identifiants()
    donnees[champ] = valeur

    reponse = client_api.post(URL_INSCRIPTION, donnees, format="json")

    assert reponse.status_code == 400
    assert not User.objects.filter(email=donnees["email"]).exists()


def test_inscription_refuse_un_telephone_deja_utilise(client_api):
    premier = _inscrire(client_api)
    donnees = _identifiants()
    donnees["telephone"] = premier["telephone"]

    reponse = client_api.post(URL_INSCRIPTION, donnees, format="json")

    assert reponse.status_code == 409


def test_verification_otp_active_le_compte(client_api):
    donnees = _inscrire(client_api)
    utilisateur = User.objects.get(email=donnees["email"])
    code = _code_du_dernier_mail()

    reponse = client_api.post(
        URL_VERIFICATION,
        {"userId": str(utilisateur.pk), "code": code},
        format="json",
    )

    assert reponse.status_code == 200
    assert reponse.json() == {
        "message": "Adresse email vérifiée avec succès.",
        "userId": str(utilisateur.pk),
    }
    utilisateur.refresh_from_db()
    assert utilisateur.is_verified is True
    assert cache.get(f"{service_otp.PREFIXE_OTP}{utilisateur.pk}") is None


def test_verification_otp_refuse_un_code_incorrect_puis_limite(client_api):
    donnees = _inscrire(client_api)
    utilisateur = User.objects.get(email=donnees["email"])
    bon_code = _code_du_dernier_mail()
    mauvais_code = "000000" if bon_code != "000000" else "111111"

    for _ in range(service_otp.VERIFICATION_MAX):
        reponse = client_api.post(
            URL_VERIFICATION,
            {"userId": str(utilisateur.pk), "code": mauvais_code},
            format="json",
        )
        assert reponse.status_code == 400
        assert reponse.json()["message"] == "Code incorrect."

    reponse = client_api.post(
        URL_VERIFICATION,
        {"userId": str(utilisateur.pk), "code": mauvais_code},
        format="json",
    )
    assert reponse.status_code == 429

    # Même le bon code est bloqué pendant la fenêtre de 15 minutes.
    reponse = client_api.post(
        URL_VERIFICATION,
        {"userId": str(utilisateur.pk), "code": bon_code},
        format="json",
    )
    assert reponse.status_code == 429


def test_verification_otp_inconnu_ou_expire(client_api):
    reponse = client_api.post(
        URL_VERIFICATION,
        {"userId": str(uuid.uuid4()), "code": "123456"},
        format="json",
    )
    assert reponse.status_code == 400
    assert "Code expiré ou introuvable" in reponse.json()["message"]

    reponse = client_api.post(
        URL_VERIFICATION,
        {"userId": "pas-un-uuid", "code": "123456"},
        format="json",
    )
    assert reponse.status_code == 400


def test_verification_otp_valide_le_format_du_code(client_api):
    donnees = _inscrire(client_api)
    utilisateur = User.objects.get(email=donnees["email"])

    reponse = client_api.post(
        URL_VERIFICATION,
        {"userId": str(utilisateur.pk), "code": "12345"},
        format="json",
    )

    assert reponse.status_code == 400
    assert any(
        "6 chiffres" in message for message in reponse.json()["message"]
    )


def test_renvoi_otp_respecte_le_delai_puis_le_quota_horaire(client_api):
    donnees = _inscrire(client_api)
    utilisateur = User.objects.get(email=donnees["email"])

    reponse = client_api.post(
        URL_RENVOI, {"userId": str(utilisateur.pk)}, format="json"
    )
    assert reponse.status_code == 429
    assert "attendre 60 secondes" in reponse.json()["message"]

    for _ in range(service_otp.RESEND_MAX_PAR_HEURE):
        cache.delete(f"{service_otp.PREFIXE_DERNIER_ENVOI}{utilisateur.pk}")
        reponse = client_api.post(
            URL_RENVOI, {"userId": str(utilisateur.pk)}, format="json"
        )
        assert reponse.status_code == 200

    cache.delete(f"{service_otp.PREFIXE_DERNIER_ENVOI}{utilisateur.pk}")
    reponse = client_api.post(
        URL_RENVOI, {"userId": str(utilisateur.pk)}, format="json"
    )
    assert reponse.status_code == 429
    assert "Trop de demandes" in reponse.json()["message"]


def test_renvoi_otp_refuse_un_compte_inconnu_ou_deja_verifie(
    client_api, creer_utilisateur
):
    reponse = client_api.post(
        URL_RENVOI, {"userId": str(uuid.uuid4())}, format="json"
    )
    assert reponse.status_code == 400
    assert reponse.json()["message"] == "Utilisateur introuvable."

    verifie = creer_utilisateur()
    reponse = client_api.post(
        URL_RENVOI, {"userId": str(verifie.pk)}, format="json"
    )
    assert reponse.status_code == 400
    assert reponse.json()["message"] == "Cette adresse email est déjà vérifiée."


def test_connexion_ouvre_une_session_et_renvoie_le_profil(
    client_api, creer_utilisateur
):
    utilisateur = creer_utilisateur()

    reponse = client_api.post(
        URL_CONNEXION,
        {"email": utilisateur.email, "password": "MotDePasse123!"},
        format="json",
    )

    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["accessToken"] is None
    assert corps["user"] == {
        "id": str(utilisateur.pk),
        "email": utilisateur.email,
        "telephone": utilisateur.telephone,
        "nom": utilisateur.nom,
        "prenom": utilisateur.prenom,
        "role": Role.MEMBER,
        "estPrincipal": False,
    }
    assert "password" not in corps["user"]
    assert client_api.session["_auth_user_id"] == str(utilisateur.pk)
    cookie = reponse.cookies["sessionid"]
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"


def test_connexion_refuse_identifiants_invalides_compte_bloque_ou_non_verifie(
    client_api, creer_utilisateur
):
    utilisateur = creer_utilisateur()

    reponse = client_api.post(
        URL_CONNEXION,
        {"email": utilisateur.email, "password": "MauvaisMotDePasse!"},
        format="json",
    )
    assert reponse.status_code == 401
    assert reponse.json()["message"] == "Identifiants invalides."

    reponse = client_api.post(
        URL_CONNEXION,
        {"email": "inconnu@example.com", "password": "MotDePasse123!"},
        format="json",
    )
    assert reponse.status_code == 401
    assert reponse.json()["message"] == "Identifiants invalides."

    non_verifie = creer_utilisateur(is_verified=False)
    reponse = client_api.post(
        URL_CONNEXION,
        {"email": non_verifie.email, "password": "MotDePasse123!"},
        format="json",
    )
    assert reponse.status_code == 401
    assert reponse.json()["message"] == (
        "Veuillez d'abord vérifier votre adresse email."
    )

    bloque = creer_utilisateur(is_blocked=True)
    reponse = client_api.post(
        URL_CONNEXION,
        {"email": bloque.email, "password": "MotDePasse123!"},
        format="json",
    )
    assert reponse.status_code == 401
    assert reponse.json()["message"] == (
        "Compte suspendu. Contactez le support."
    )


def test_connexion_refuse_un_champ_non_declare(client_api, creer_utilisateur):
    utilisateur = creer_utilisateur()

    reponse = client_api.post(
        URL_CONNEXION,
        {
            "email": utilisateur.email,
            "password": "MotDePasse123!",
            "role": Role.SUPER_ADMIN,
        },
        format="json",
    )

    assert reponse.status_code == 400
    assert "_auth_user_id" not in client_api.session


def test_connexion_limite_les_tentatives_puis_reinitialise_apres_succes(
    client_api, creer_utilisateur
):
    utilisateur = creer_utilisateur()
    mauvais = {"email": utilisateur.email, "password": "Mauvais123!"}

    for _ in range(service_otp.LOGIN_MAX):
        assert (
            client_api.post(URL_CONNEXION, mauvais, format="json").status_code
            == 401
        )

    reponse = client_api.post(
        URL_CONNEXION,
        {"email": utilisateur.email, "password": "MotDePasse123!"},
        format="json",
    )
    assert reponse.status_code == 429

    cache.delete(f"{service_otp.PREFIXE_TENTATIVES_LOGIN}{utilisateur.email}")
    reponse = client_api.post(
        URL_CONNEXION,
        {"email": utilisateur.email, "password": "MotDePasse123!"},
        format="json",
    )
    assert reponse.status_code == 200
    assert (
        cache.get(f"{service_otp.PREFIXE_TENTATIVES_LOGIN}{utilisateur.email}")
        is None
    )


def test_connexion_super_admin_exige_un_code_totp(
    client_api, creer_utilisateur
):
    super_admin = _creer_super_admin_avec_2fa(creer_utilisateur)
    identifiants = {
        "email": super_admin.email,
        "password": "MotDePasse123!",
    }

    reponse = client_api.post(URL_CONNEXION, identifiants, format="json")
    assert reponse.status_code == 401
    assert reponse.json()["code"] == "2FA_REQUIRED"
    assert "_auth_user_id" not in client_api.session

    identifiants["codeTotp"] = "000000"
    if _code_totp(super_admin) == "000000":
        identifiants["codeTotp"] = "111111"
    reponse = client_api.post(URL_CONNEXION, identifiants, format="json")
    assert reponse.status_code == 401
    assert reponse.json()["code"] == "2FA_INVALIDE"

    identifiants["codeTotp"] = _code_totp(super_admin)
    reponse = client_api.post(URL_CONNEXION, identifiants, format="json")
    assert reponse.status_code == 200
    assert reponse.json()["user"]["role"] == Role.SUPER_ADMIN
    assert client_api.session["_auth_user_id"] == str(super_admin.pk)


def test_connexion_super_admin_sans_secret_actif_refusee(
    client_api, creer_utilisateur
):
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    super_admin.totp_secret = pyotp.random_base32()
    super_admin.totp_actif = False
    super_admin.save(update_fields=["totp_secret", "totp_actif", "updated_at"])

    reponse = client_api.post(
        URL_CONNEXION,
        {
            "email": super_admin.email,
            "password": "MotDePasse123!",
            "codeTotp": pyotp.TOTP(super_admin.totp_secret).now(),
        },
        format="json",
    )

    assert reponse.status_code == 401
    assert reponse.json()["code"] == "2FA_INVALIDE"


def test_jeton_csrf_pose_le_cookie(client_api):
    reponse = client_api.get(URL_CSRF)

    assert reponse.status_code == 200
    jeton = reponse.json()["csrfToken"]
    assert isinstance(jeton, str) and len(jeton) > 20
    assert "csrftoken" in reponse.cookies


def test_csrf_obligatoire_pour_une_ecriture_authentifiee(creer_utilisateur):
    utilisateur = creer_utilisateur()
    client = APIClient(enforce_csrf_checks=True)

    assert (
        client.post(
            URL_CONNEXION,
            {"email": utilisateur.email, "password": "MotDePasse123!"},
            format="json",
        ).status_code
        == 200
    )

    reponse = client.post(URL_DECONNEXION, {}, format="json")
    assert reponse.status_code == 403
    assert reponse.json()["statusCode"] == 403

    jeton = client.get(URL_CSRF).json()["csrfToken"]
    reponse = client.post(
        URL_DECONNEXION,
        {},
        format="json",
        HTTP_X_CSRFTOKEN=jeton,
    )
    assert reponse.status_code == 200
    assert reponse.json() == {"message": "Déconnecté."}


def test_deconnexion_exige_une_session(client_api):
    reponse = client_api.post(URL_DECONNEXION, {}, format="json")
    assert reponse.status_code == 401


def test_deconnexion_refusee_si_le_compte_est_bloque_apres_connexion(
    client_api, creer_utilisateur
):
    utilisateur = creer_utilisateur()
    assert (
        client_api.post(
            URL_CONNEXION,
            {"email": utilisateur.email, "password": "MotDePasse123!"},
            format="json",
        ).status_code
        == 200
    )

    User.objects.filter(pk=utilisateur.pk).update(is_blocked=True)

    reponse = client_api.post(URL_DECONNEXION, {}, format="json")
    assert reponse.status_code == 401


def test_deconnexion_supprime_la_session(client_api, creer_utilisateur):
    utilisateur = creer_utilisateur()
    client_api.post(
        URL_CONNEXION,
        {"email": utilisateur.email, "password": "MotDePasse123!"},
        format="json",
    )

    reponse = client_api.post(URL_DECONNEXION, {}, format="json")

    assert reponse.status_code == 200
    assert client_api.session.get("_auth_user_id") is None


def test_2fa_setup_confirme_et_desactive(client_api, creer_utilisateur):
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    client_api.force_login(super_admin)

    reponse = client_api.post("/api/auth/2fa/setup", {}, format="json")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["otpauthUrl"].startswith("otpauth://totp/")
    assert len(corps["secret"]) >= 16
    super_admin.refresh_from_db()
    assert super_admin.totp_secret == corps["secret"]

    bon_code = pyotp.TOTP(super_admin.totp_secret).now()
    mauvais_code = "000000" if bon_code != "000000" else "111111"
    reponse = client_api.post(
        "/api/auth/2fa/confirm", {"code": mauvais_code}, format="json"
    )
    assert reponse.status_code == 400
    assert reponse.json()["message"] == "Code 2FA invalide."

    code = pyotp.TOTP(super_admin.totp_secret).now()
    reponse = client_api.post(
        "/api/auth/2fa/confirm", {"code": code}, format="json"
    )
    assert reponse.status_code == 200
    codes = reponse.json()["recoveryCodes"]
    assert len(codes) == 10
    assert reponse.json()["message"] == "2FA activée."
    super_admin.refresh_from_db()
    assert super_admin.totp_actif is True
    assert CodeRecuperation.objects.filter(user=super_admin).count() == 10
    assert not CodeRecuperation.objects.filter(
        code_hash__in=codes
    ).exists()

    # Le setup est idempotent : il renvoie le même secret.
    encore = client_api.post("/api/auth/2fa/setup", {}, format="json")
    assert encore.json()["secret"] == super_admin.totp_secret

    reponse = client_api.post(
        "/api/auth/2fa/disable", {"code": code}, format="json"
    )
    assert reponse.status_code == 403
    assert "obligatoire" in reponse.json()["message"]


def test_2fa_setup_reserve_au_super_admin(client_api, creer_utilisateur):
    membre = creer_utilisateur()
    client_api.force_login(membre)

    reponse = client_api.post("/api/auth/2fa/setup", {}, format="json")

    assert reponse.status_code == 403
    assert reponse.json()["message"] == "Réservé au SUPER_ADMIN."


def test_2fa_setup_exige_une_session(client_api):
    reponse = client_api.post("/api/auth/2fa/setup", {}, format="json")
    assert reponse.status_code == 401


def test_membre_peut_desactiver_sa_2fa(client_api, creer_utilisateur):
    membre = creer_utilisateur()
    membre.totp_secret = pyotp.random_base32()
    membre.totp_actif = True
    membre.save(update_fields=["totp_secret", "totp_actif", "updated_at"])
    client_api.force_login(membre)

    reponse = client_api.post(
        "/api/auth/2fa/disable",
        {"code": pyotp.TOTP(membre.totp_secret).now()},
        format="json",
    )

    assert reponse.status_code == 200
    assert reponse.json() == {"message": "2FA désactivée."}
    membre.refresh_from_db()
    assert membre.totp_actif is False
    assert membre.totp_secret == ""


def test_desactivation_2fa_refusee_si_inactive(client_api, creer_utilisateur):
    membre = creer_utilisateur()
    client_api.force_login(membre)

    reponse = client_api.post(
        "/api/auth/2fa/disable", {"code": "123456"}, format="json"
    )

    assert reponse.status_code == 400
    assert reponse.json()["message"] == "La 2FA n'est pas activée."
