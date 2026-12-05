"""Route `/api/member/tontines/:id/payer` : finalisation vs attente."""

import secrets
from datetime import datetime, timedelta, timezone

import pytest
from django.conf import settings

from apps.accounts.models import Role
from apps.payments.models import PendingPayment, Transaction, TransactionType
from apps.tontines.models import (
    JourSemaine,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
)

pytestmark = pytest.mark.django_db


def _tontine(createur, utilisateurs, montant=10000):
    tontine = Tontine.objects.create(
        nom=f"Tontine Paiement {secrets.token_hex(4)}",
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
    for ordre, utilisateur in enumerate(utilisateurs, start=1):
        TontineMember.objects.create(
            tontine=tontine, user=utilisateur, ordre_passage=ordre
        )
    return tontine


def test_simulation_finalise_et_renvoie_la_transaction(
    creer_utilisateur, client_api, monkeypatch
):
    monkeypatch.setattr(settings, "PAYMENTS_MODE", "simulation")
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine = _tontine(createur, [membre, creer_utilisateur()])
    client_api.force_login(membre)

    reponse = client_api.post(
        f"/api/member/tontines/{tontine.pk}/payer",
        {"provider": "WAVE"},
        format="json",
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["type"] == TransactionType.COTISATION
    assert corps["statut"] == "REUSSIE"
    assert corps["montantBrut"] == 10000
    assert corps["montantCommission"] == 300
    assert corps["montantNet"] == 9700
    assert corps["tontineId"] == str(tontine.pk)
    assert corps["tontineNom"] == tontine.nom
    assert Transaction.objects.filter(tontine=tontine, type=TransactionType.COTISATION).count() == 1
    assert PendingPayment.objects.filter(tontine=tontine).count() == 0


def test_live_renvoie_un_paiement_en_attente(
    creer_utilisateur, client_api, monkeypatch
):
    monkeypatch.setattr(settings, "PAYMENTS_MODE", "live")
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine = _tontine(createur, [membre, creer_utilisateur()])
    client_api.force_login(membre)

    reponse = client_api.post(
        f"/api/member/tontines/{tontine.pk}/payer",
        {"provider": "ORANGE_MONEY"},
        format="json",
    )
    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["statut"] == "EN_ATTENTE"
    assert corps["montant"] == 10000
    assert corps["cycle"] == 1
    pending = PendingPayment.objects.get(
        reference_interne=corps["referenceInterne"]
    )
    assert pending.provider == "ORANGE_MONEY"
    assert Transaction.objects.filter(tontine=tontine).count() == 0


def test_refuse_un_cycle_deja_paye(creer_utilisateur, client_api, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENTS_MODE", "simulation")
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine = _tontine(createur, [membre, creer_utilisateur()])
    client_api.force_login(membre)
    url = f"/api/member/tontines/{tontine.pk}/payer"

    assert client_api.post(url, {"provider": "WAVE"}, format="json").status_code == 200
    refus = client_api.post(
        url, {"provider": "WAVE", "cycleConcerne": 1}, format="json"
    )
    assert refus.status_code == 409
    assert "déjà payée" in refus.json()["message"]


def test_refuse_un_provider_inconnu(creer_utilisateur, client_api):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine = _tontine(createur, [membre, creer_utilisateur()])
    client_api.force_login(membre)

    reponse = client_api.post(
        f"/api/member/tontines/{tontine.pk}/payer",
        {"provider": "BITCOIN"},
        format="json",
    )
    assert reponse.status_code == 400
