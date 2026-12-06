"""Équivalent pytest de `backend/test/passage-admin.spec.ts`."""

import hashlib
import hmac
import json

import pytest
from django.conf import settings
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import Role
from apps.audit.models import AuditLog
from apps.core.api_errors import Conflit
from apps.payments.models import (
    PendingPayment,
    PendingPaymentStatut,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from apps.payments.services import (
    confirmer_passage_admin,
    initier_passage_admin,
    traiter_webhook,
)
from apps.subscriptions.models import PlanAbonnement, Subscription

pytestmark = pytest.mark.django_db


def _signature(corps: str, secret: str = "secret-webhook") -> str:
    return hmac.new(secret.encode(), corps.encode(), hashlib.sha256).hexdigest()


def test_tarif_lit_1000_f_et_accepte_la_surcharge(creer_utilisateur, monkeypatch):
    utilisateur = creer_utilisateur()
    monkeypatch.delenv("FRAIS_PASSAGE_ADMIN", raising=False)

    par_defaut = initier_passage_admin(utilisateur.pk, "WAVE")
    assert par_defaut["montant"] == 1000

    PendingPayment.objects.filter(user=utilisateur).delete()
    monkeypatch.setenv("FRAIS_PASSAGE_ADMIN", "2500")
    surcharge = initier_passage_admin(utilisateur.pk, "WAVE")
    assert surcharge["montant"] == 2500


def test_initiation_ne_change_pas_le_role_et_refuse_un_double_paiement(
    creer_utilisateur,
):
    utilisateur = creer_utilisateur()
    initiation = initier_passage_admin(utilisateur.pk, "WAVE")

    utilisateur.refresh_from_db()
    assert utilisateur.role == Role.MEMBER
    pending = PendingPayment.objects.get(
        reference_interne=initiation["referenceInterne"]
    )
    assert pending.type == TransactionType.PASSAGE_ADMIN
    assert pending.montant_brut == 1000

    with pytest.raises(Conflit, match="déjà en cours"):
        initier_passage_admin(utilisateur.pk, "WAVE")


def test_initiation_exige_un_telephone_verifie(creer_utilisateur):
    utilisateur = creer_utilisateur(is_verified=False)
    with pytest.raises(PermissionDenied, match="téléphone doit être vérifié"):
        initier_passage_admin(utilisateur.pk, "WAVE")


def test_confirmation_atomique_et_idempotente(creer_utilisateur):
    utilisateur = creer_utilisateur()
    initiation = initier_passage_admin(utilisateur.pk, "WAVE")

    confirmation = confirmer_passage_admin(
        utilisateur.pk, initiation["referenceInterne"]
    )
    assert confirmation["role"] == Role.ADMIN_TONTINE
    assert confirmation["montant"] == 1000

    utilisateur.refresh_from_db()
    assert utilisateur.role == Role.ADMIN_TONTINE
    transactions = Transaction.objects.filter(
        user=utilisateur, type=TransactionType.PASSAGE_ADMIN
    )
    assert transactions.count() == 1
    assert transactions[0].statut == TransactionStatus.REUSSIE
    assert transactions[0].tontine_id is None

    abonnement = Subscription.objects.get(user=utilisateur)
    assert abonnement.plan == PlanAbonnement.GRATUIT
    assert AuditLog.objects.filter(action="PASSAGE_ADMIN_PAYE").count() == 1

    rejouee = confirmer_passage_admin(utilisateur.pk, initiation["referenceInterne"])
    assert "déjà confirmé" in rejouee["message"]
    assert Transaction.objects.filter(user=utilisateur).count() == 1
    assert AuditLog.objects.filter(action="PASSAGE_ADMIN_PAYE").count() == 1

    with pytest.raises(Conflit, match="déjà administrateur"):
        initier_passage_admin(utilisateur.pk, "WAVE")


def test_confirmation_refuse_un_autre_utilisateur(creer_utilisateur):
    utilisateur = creer_utilisateur()
    intrus = creer_utilisateur()
    initiation = initier_passage_admin(utilisateur.pk, "WAVE")

    with pytest.raises(NotFound, match="introuvable"):
        confirmer_passage_admin(intrus.pk, initiation["referenceInterne"])

    intrus.refresh_from_db()
    assert intrus.role == Role.MEMBER


def test_webhook_confirme_le_role_et_ignore_un_webhook_rejoue(
    creer_utilisateur, monkeypatch
):
    monkeypatch.setattr(settings, "WAVE_WEBHOOK_SECRET", "secret-webhook")
    utilisateur = creer_utilisateur()
    initiation = initier_passage_admin(utilisateur.pk, "WAVE")
    payload = {
        "reference": initiation["referenceInterne"],
        "statut": "SUCCESS",
        "transaction_id": "wave_webhook_ref",
    }
    corps = json.dumps(payload, separators=(",", ":"))
    en_tetes = {"wave-signature": _signature(corps)}

    premier = traiter_webhook("WAVE", corps, en_tetes, payload)
    assert premier == {
        "received": True,
        "statut": "REUSSIE",
        "type": TransactionType.PASSAGE_ADMIN,
    }
    utilisateur.refresh_from_db()
    assert utilisateur.role == Role.ADMIN_TONTINE
    transaction = Transaction.objects.get(
        user=utilisateur, type=TransactionType.PASSAGE_ADMIN
    )
    assert transaction.reference_externe == "wave_webhook_ref"

    rejoue = traiter_webhook("WAVE", corps, en_tetes, payload)
    assert rejoue["received"] is True
    assert Transaction.objects.filter(user=utilisateur).count() == 1
    assert AuditLog.objects.filter(action="PASSAGE_ADMIN_PAYE").count() == 1


def test_routes_passerelles_admin(creer_utilisateur, client_api):
    utilisateur = creer_utilisateur()
    client_api.force_login(utilisateur)

    tarif = client_api.get("/api/member/devenir-admin/tarif")
    assert tarif.status_code == 200
    assert tarif.json() == {"fraisPassageAdminFcfa": 1000}

    initiation = client_api.post(
        "/api/member/devenir-admin", {"provider": "WAVE"}, format="json"
    )
    assert initiation.status_code == 201
    assert initiation.json()["statut"] == "EN_ATTENTE"
    utilisateur.refresh_from_db()
    assert utilisateur.role == Role.MEMBER

    confirmation = client_api.post(
        "/api/member/devenir-admin/confirmer",
        {"referenceInterne": initiation.json()["referenceInterne"]},
        format="json",
    )
    assert confirmation.status_code == 200
    assert confirmation.json()["role"] == Role.ADMIN_TONTINE
