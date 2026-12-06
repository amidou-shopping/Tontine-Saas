"""Webhooks HMAC : signature, anti-replay, idempotence et cotisations."""

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from django.conf import settings

from apps.accounts.models import Role
from apps.core.api_errors import RequeteInvalide
from apps.payments.models import (
    PendingPayment,
    PendingPaymentStatut,
    Transaction,
    TransactionType,
)
from apps.payments.services import payer_cotisation_simule, traiter_webhook
from apps.tontines.models import (
    JourSemaine,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
)

pytestmark = pytest.mark.django_db


def _signature(corps: str, secret: str = "secret-webhook") -> str:
    return hmac.new(secret.encode(), corps.encode(), hashlib.sha256).hexdigest()


def _tontine(createur, utilisateurs, montant=10000):
    tontine = Tontine.objects.create(
        nom=f"Tontine {secrets.token_hex(4)}",
        montant_cotisation=montant,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=len(utilisateurs),
        statut=TontineStatus.ACTIVE,
        date_debut=datetime.now(timezone.utc) - timedelta(days=10),
        cycle_actuel=1,
        code_invitation=secrets.token_hex(4).upper(),
        createur=createur,
    )
    membres = [
        TontineMember.objects.create(
            tontine=tontine, user=utilisateur, ordre_passage=ordre
        )
        for ordre, utilisateur in enumerate(utilisateurs, start=1)
    ]
    return tontine, membres


def _initier_en_live(monkeypatch, tontine, utilisateur, provider="WAVE"):
    monkeypatch.setattr(settings, "PAYMENTS_MODE", "live")
    return payer_cotisation_simule(tontine.pk, utilisateur.pk, provider)


def _corps_paiement(reference, **extra):
    payload = {"reference": reference, "statut": "SUCCESS", **extra}
    return payload, json.dumps(payload, separators=(",", ":"))


@pytest.fixture(autouse=True)
def _secrets_webhooks(monkeypatch):
    monkeypatch.setattr(settings, "WAVE_WEBHOOK_SECRET", "secret-webhook")
    monkeypatch.setattr(settings, "ORANGE_MONEY_WEBHOOK_SECRET", "secret-orange")
    monkeypatch.setattr(settings, "PAYTECH_API_SECRET", "secret-paytech")
    monkeypatch.setattr(settings, "PAYTECH_API_KEY", "cle-paytech")


def test_signature_invalide_ne_finalise_rien(creer_utilisateur, monkeypatch):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre)
    payload, corps = _corps_paiement(initiation["referenceInterne"])

    with pytest.raises(RequeteInvalide, match="Signature de webhook invalide"):
        traiter_webhook("WAVE", corps, {"x-signature": _signature(corps, "mauvais")}, payload)

    pending = PendingPayment.objects.get(
        reference_interne=initiation["referenceInterne"]
    )
    assert pending.statut == PendingPaymentStatut.EN_ATTENTE
    assert Transaction.objects.filter(tontine=tontine, type=TransactionType.COTISATION).count() == 0


def test_webhook_cotisation_finalise_le_paiement_en_attente(
    creer_utilisateur, monkeypatch
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre)
    payload, corps = _corps_paiement(
        initiation["referenceInterne"], transaction_id="wave_ref_123"
    )

    resultat = traiter_webhook(
        "WAVE", corps, {"wave-signature": _signature(corps)}, payload
    )
    assert resultat == {
        "received": True,
        "statut": "REUSSIE",
        "type": TransactionType.COTISATION,
    }

    pending = PendingPayment.objects.get(
        reference_interne=initiation["referenceInterne"]
    )
    assert pending.statut == PendingPaymentStatut.REUSSIE
    assert pending.webhook_recu is True
    cotisation = Transaction.objects.get(
        tontine=tontine, type=TransactionType.COTISATION
    )
    assert cotisation.reference_externe == "wave_ref_123"
    assert cotisation.montant_net == 9700
    assert cotisation.montant_commission == 300


def test_webhook_echoue_marque_le_paiement_sans_ecrire_de_cotisation(
    creer_utilisateur, monkeypatch
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre)
    payload = {"reference": initiation["referenceInterne"], "statut": "FAILED"}
    corps = json.dumps(payload, separators=(",", ":"))

    resultat = traiter_webhook(
        "WAVE", corps, {"x-signature": _signature(corps)}, payload
    )
    assert resultat == {"received": True, "statut": "ECHOUEE"}
    pending = PendingPayment.objects.get(
        reference_interne=initiation["referenceInterne"]
    )
    assert pending.statut == PendingPaymentStatut.ECHOUEE
    assert Transaction.objects.filter(tontine=tontine).count() == 0


def test_nonce_anti_replay_et_webhook_deja_traite(creer_utilisateur, monkeypatch):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre)
    payload, corps = _corps_paiement(
        initiation["referenceInterne"], nonce="evt-unique-1"
    )
    en_tetes = {"x-signature": _signature(corps)}

    assert traiter_webhook("WAVE", corps, en_tetes, payload)["received"] is True
    rejoue = traiter_webhook("WAVE", corps, en_tetes, payload)
    assert rejoue == {"received": True, "message": "Webhook déjà reçu (nonce)."}
    assert Transaction.objects.filter(tontine=tontine, type=TransactionType.COTISATION).count() == 1

    sans_nonce = {"reference": initiation["referenceInterne"], "statut": "SUCCESS"}
    corps_sans_nonce = json.dumps(sans_nonce, separators=(",", ":"))
    deja = traiter_webhook(
        "WAVE",
        corps_sans_nonce,
        {"x-signature": _signature(corps_sans_nonce)},
        sans_nonce,
    )
    assert deja == {"received": True, "message": "Webhook déjà traité."}


def test_provider_du_webhook_doit_correspondre(creer_utilisateur, monkeypatch):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre, provider="WAVE")
    payload, corps = _corps_paiement(initiation["referenceInterne"])

    with pytest.raises(RequeteInvalide, match="provider du webhook ne correspond pas"):
        traiter_webhook(
            "ORANGE_MONEY",
            corps,
            {"x-signature": _signature(corps, "secret-orange")},
            payload,
        )


def test_reference_et_timestamp_sont_controles(creer_utilisateur, monkeypatch):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    _initier_en_live(monkeypatch, tontine, membre)

    sans_reference = {"statut": "SUCCESS"}
    corps = json.dumps(sans_reference, separators=(",", ":"))
    with pytest.raises(RequeteInvalide, match="Référence interne manquante"):
        traiter_webhook(
            "WAVE", corps, {"x-signature": _signature(corps)}, sans_reference
        )

    ancien = {"reference": "quelconque", "timestamp": int(datetime.now(timezone.utc).timestamp()) - 3600}
    corps_ancien = json.dumps(ancien, separators=(",", ":"))
    with pytest.raises(RequeteInvalide, match="Webhook trop ancien"):
        traiter_webhook(
            "WAVE",
            corps_ancien,
            {"x-signature": _signature(corps_ancien)},
            ancien,
        )


def test_paytech_verifie_aussi_lempreinte_de_la_cle_api(creer_utilisateur, monkeypatch):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre, provider="PAYTECH")
    empreinte = hashlib.sha256("cle-paytech".encode()).hexdigest()
    payload, corps = _corps_paiement(
        initiation["referenceInterne"], api_key_sha256=empreinte
    )

    assert traiter_webhook(
        "PAYTECH", corps, {"x-paytech-signature": _signature(corps, "secret-paytech")}, payload
    )["received"] is True

    faux = {
        "reference": "autre",
        "statut": "SUCCESS",
        "api_key_sha256": "a" * 64,
    }
    corps_faux = json.dumps(faux, separators=(",", ":"))
    with pytest.raises(RequeteInvalide, match="Signature de webhook invalide"):
        traiter_webhook(
            "PAYTECH",
            corps_faux,
            {"x-paytech-signature": _signature(corps_faux, "secret-paytech")},
            faux,
        )


def test_route_webhook_publique_utilise_le_corps_brut(
    creer_utilisateur, monkeypatch, client_api
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(createur, [membre, creer_utilisateur()])
    initiation = _initier_en_live(monkeypatch, tontine, membre)
    payload, corps = _corps_paiement(initiation["referenceInterne"])

    reponse = client_api.post(
        "/api/payments/webhook/WAVE",
        data=corps,
        content_type="application/json",
        HTTP_X_SIGNATURE=_signature(corps),
    )
    assert reponse.status_code == 200
    assert reponse.json() == {
        "received": True,
        "statut": "REUSSIE",
        "type": TransactionType.COTISATION,
    }
