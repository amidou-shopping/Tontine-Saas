"""Back-office SUPER_ADMIN : dashboard, revenus, utilisateurs et tontines.

Équivalents pytest de la partie back-office du contrat (§ 8) : agrégations
FCFA entières, pagination 1..100, gouvernance du principal, avertissement
idempotent, suppression sécurisée et journal d'audit lisible.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from freezegun import freeze_time

from apps.accounts.models import Role, User
from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.payments.models import (
    PaymentProvider,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from apps.tontines.models import (
    JourSemaine,
    MemberStatus,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
)

pytestmark = pytest.mark.django_db

URL_DASHBOARD = "/api/admin/dashboard"
URL_REVENUS = "/api/admin/dashboard/revenue-timeseries"
URL_USERS = "/api/admin/users"
URL_TONTINES = "/api/admin/tontines"
URL_AUDIT = "/api/admin/audit"

JANVIER = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
FEVRIER = datetime(2026, 2, 15, 12, 0, tzinfo=timezone.utc)


def _transaction(
    utilisateur,
    *,
    type_transaction,
    montant,
    commission=0,
    statut=TransactionStatus.REUSSIE,
    tontine=None,
):
    return Transaction.objects.create(
        type=type_transaction,
        statut=statut,
        montant_brut=montant,
        montant_commission=commission,
        montant_net=montant - commission,
        user=utilisateur,
        tontine=tontine,
        provider=PaymentProvider.WAVE,
    )


def _tontine(createur, *, statut=TontineStatus.ACTIVE, nom=None, membres=0):
    tontine = Tontine.objects.create(
        nom=nom or f"Tontine {secrets.token_hex(4)}",
        montant_cotisation=10000,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=max(membres, 2),
        statut=statut,
        code_invitation=secrets.token_hex(6).upper(),
        createur=createur,
    )
    for index in range(membres):
        utilisateur = User.objects.create_user(
            email=f"membre-{secrets.token_hex(6)}@example.com",
            telephone=f"+22177{secrets.randbelow(10_000_000):07d}",
            password="MotDePasse123!",
            nom="Membre",
            prenom=str(index),
        )
        TontineMember.objects.create(
            tontine=tontine,
            user=utilisateur,
            ordre_passage=index + 1,
        )
    return tontine


def _super_admin(creer_utilisateur, *, principal=False):
    return creer_utilisateur(
        role=Role.SUPER_ADMIN, est_principal=principal
    )


# --- Accès et dashboard -----------------------------------------------------


def test_backoffice_reserve_au_super_admin(client_api, creer_utilisateur):
    membre = creer_utilisateur()
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    super_admin = _super_admin(creer_utilisateur, principal=True)

    for route in (URL_DASHBOARD, URL_REVENUS, URL_USERS, URL_TONTINES, URL_AUDIT):
        client_api.force_login(membre)
        assert client_api.get(route).status_code == 403
        client_api.force_login(admin)
        assert client_api.get(route).status_code == 403

    client_api.force_login(super_admin)
    for route in (URL_DASHBOARD, URL_REVENUS, URL_USERS, URL_TONTINES, URL_AUDIT):
        assert client_api.get(route).status_code == 200


def test_dashboard_agrege_commissions_abonnements_et_gmv(
    client_api, creer_utilisateur
):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    membre = creer_utilisateur()
    _tontine(super_admin, statut=TontineStatus.ACTIVE)
    _tontine(super_admin, statut=TontineStatus.EN_ATTENTE)

    with freeze_time(JANVIER):
        _transaction(
            membre,
            type_transaction=TransactionType.COMMISSION,
            montant=300,
            commission=300,
        )
        _transaction(
            membre,
            type_transaction=TransactionType.ABONNEMENT,
            montant=5000,
        )
        _transaction(
            membre,
            type_transaction=TransactionType.COTISATION,
            montant=10000,
            commission=300,
        )
        _transaction(
            membre,
            type_transaction=TransactionType.COTISATION,
            montant=9999,
            commission=300,
            statut=TransactionStatus.ECHOUEE,
        )
    with freeze_time(FEVRIER):
        _transaction(
            membre,
            type_transaction=TransactionType.COMMISSION,
            montant=700,
            commission=700,
        )

    client_api.force_login(super_admin)
    reponse = client_api.get(
        URL_DASHBOARD,
        {
            "dateDebut": "2026-01-01",
            "dateFin": "2026-01-31T23:59:59Z",
        },
    )

    assert reponse.status_code == 200, reponse.content
    donnees = reponse.json()
    assert donnees["chiffreAffaires"] == {
        "total": 5300,
        "commissions": 300,
        "abonnements": 5000,
    }
    assert donnees["gmv"] == {
        "montantTotal": 10000,
        "nombreTransactions": 1,
    }
    assert donnees["utilisateurs"] == {
        "total": User.objects.count(),
        "bloques": 0,
    }
    assert donnees["tontinesActives"] == 1
    assert donnees["periode"] == {
        "dateDebut": "2026-01-01",
        "dateFin": "2026-01-31T23:59:59Z",
    }


def test_dashboard_refuse_une_date_invalide(client_api, creer_utilisateur):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    client_api.force_login(super_admin)

    reponse = client_api.get(URL_DASHBOARD, {"dateDebut": "pas-une-date"})

    assert reponse.status_code == 400
    assert "Date invalide" in reponse.json()["message"]


def test_revenue_timeseries_agrege_par_jour(client_api, creer_utilisateur):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    membre = creer_utilisateur()

    with freeze_time(datetime(2026, 1, 10, 10, tzinfo=timezone.utc)):
        _transaction(
            membre,
            type_transaction=TransactionType.COMMISSION,
            montant=300,
            commission=300,
        )
        _transaction(
            membre,
            type_transaction=TransactionType.COMMISSION,
            montant=200,
            commission=200,
        )
    with freeze_time(datetime(2026, 1, 12, 10, tzinfo=timezone.utc)):
        _transaction(
            membre,
            type_transaction=TransactionType.ABONNEMENT,
            montant=5000,
        )

    client_api.force_login(super_admin)
    reponse = client_api.get(URL_REVENUS)

    assert reponse.status_code == 200
    assert reponse.json() == {
        "data": [
            {"date": "2026-01-10", "commissions": 500, "abonnements": 0},
            {"date": "2026-01-12", "commissions": 0, "abonnements": 5000},
        ]
    }


# --- Utilisateurs -----------------------------------------------------------


def test_users_pagination_recherche_et_validation(
    client_api, creer_utilisateur
):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    awa = creer_utilisateur(
        nom="Awa", prenom="Ndiaye", email="awa@example.com",
        telephone="+221771112233",
    )
    creer_utilisateur(nom="Moussa", prenom="Fall", email="moussa@example.com")
    creer_utilisateur(nom="Fatou", prenom="Sow", email="fatou@example.com")

    client_api.force_login(super_admin)
    premiere = client_api.get(URL_USERS, {"page": 1, "limit": 2})
    seconde = client_api.get(URL_USERS, {"page": 2, "limit": 2})

    assert premiere.status_code == 200
    assert premiere.json()["total"] == User.objects.count()
    assert len(premiere.json()["data"]) == 2
    assert premiere.json()["page"] == 1
    assert premiere.json()["limit"] == 2
    assert len(seconde.json()["data"]) == User.objects.count() - 2

    par_nom = client_api.get(URL_USERS, {"search": "awa"})
    assert [ligne["id"] for ligne in par_nom.json()["data"]] == [str(awa.pk)]

    par_telephone = client_api.get(URL_USERS, {"search": "771112233"})
    assert [ligne["id"] for ligne in par_telephone.json()["data"]] == [
        str(awa.pk)
    ]

    par_email = client_api.get(URL_USERS, {"search": "MOUSSA@EXAMPLE"})
    assert len(par_email.json()["data"]) == 1

    for parametres in ({"page": 0}, {"page": "abc"}, {"limit": 0}, {"limit": 101}):
        reponse = client_api.get(URL_USERS, parametres)
        assert reponse.status_code == 400, parametres


def test_block_et_unblock_avec_gouvernance(client_api, creer_utilisateur):
    principal = _super_admin(creer_utilisateur, principal=True)
    second = _super_admin(creer_utilisateur, principal=False)
    membre = creer_utilisateur()

    client_api.force_login(principal)

    reponse = client_api.patch(f"{URL_USERS}/{membre.pk}/block")
    assert reponse.status_code == 200, reponse.content
    assert reponse.json()["user"]["isBlocked"] is True
    assert reponse.json()["user"]["estPrincipal"] is False
    assert f"{membre.email}" in reponse.json()["message"]
    membre.refresh_from_db()
    assert membre.is_blocked is True
    audit = AuditLog.objects.get(action="USER_BLOCKED")
    details = json.loads(audit.details)
    assert details["type"] == "UTILISATEUR_BLOQUE"

    reponse = client_api.patch(f"{URL_USERS}/{membre.pk}/unblock")
    assert reponse.status_code == 200
    assert reponse.json()["user"]["isBlocked"] is False
    membre.refresh_from_db()
    assert membre.is_blocked is False
    assert AuditLog.objects.filter(action="USER_UNBLOCKED").count() == 1

    # Gouvernance : pas d'auto-suspension, pas de touche au principal,
    # pas de gestion d'un SUPER_ADMIN non principal par un non-principal.
    assert (
        client_api.patch(f"{URL_USERS}/{principal.pk}/block").status_code == 403
    )
    client_api.force_login(second)
    assert (
        client_api.patch(f"{URL_USERS}/{principal.pk}/block").status_code == 403
    )
    assert (
        client_api.patch(f"{URL_USERS}/{principal.pk}/unblock").status_code == 403
    )
    # second ne peut pas suspendre un autre SUPER_ADMIN non principal ;
    # il ne peut pas se suspendre lui-même non plus.
    assert (
        client_api.patch(f"{URL_USERS}/{second.pk}/block").status_code == 403
    )
    # ... mais le principal peut gérer un SUPER_ADMIN non principal.
    client_api.force_login(principal)
    assert (
        client_api.patch(f"{URL_USERS}/{second.pk}/block").status_code == 200
    )

    inconnu = "00000000-0000-0000-0000-000000000000"
    assert (
        client_api.patch(f"{URL_USERS}/{inconnu}/block").status_code == 404
    )


# --- Tontines et suppression sécurisée --------------------------------------


def test_tontines_listees_avec_compteurs_et_limite(client_api, creer_utilisateur):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    client_api.force_login(super_admin)

    tontine = _tontine(super_admin, nom="Tontine comptée", membres=2)
    TontineMember.objects.create(
        tontine=tontine,
        user=super_admin,
        ordre_passage=3,
    )
    _transaction(
        super_admin,
        type_transaction=TransactionType.COTISATION,
        montant=10000,
        tontine=tontine,
    )

    reponse = client_api.get(URL_TONTINES)
    assert reponse.status_code == 200
    ligne = next(
        element for element in reponse.json() if element["id"] == str(tontine.pk)
    )
    assert ligne["nom"] == "Tontine comptée"
    assert ligne["createur"]["id"] == str(super_admin.pk)
    assert ligne["_count"] == {"membres": 3, "transactions": 1}

    # Plus de 100 tontines : seules les 100 plus récentes sont renvoyées.
    Tontine.objects.bulk_create(
        [
            Tontine(
                nom=f"Tontine {index}",
                montant_cotisation=1000,
                frequence=TontineFrequency.HEBDOMADAIRE,
                jour_cotisation=JourSemaine.LUNDI,
                nombre_max_membres=2,
                statut=TontineStatus.EN_ATTENTE,
                code_invitation=secrets.token_hex(6).upper(),
                createur=super_admin,
            )
            for index in range(105)
        ]
    )
    assert len(client_api.get(URL_TONTINES).json()) == 100


def test_avertir_suppression_idempotent_et_alias(
    client_api, creer_utilisateur
):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine = _tontine(createur, nom="Tontine à avertir")
    TontineMember.objects.create(tontine=tontine, user=createur, ordre_passage=1)
    TontineMember.objects.create(tontine=tontine, user=membre, ordre_passage=2)

    client_api.force_login(super_admin)
    with freeze_time(JANVIER):
        reponse = client_api.post(f"{URL_TONTINES}/{tontine.pk}/avertir")

        assert reponse.status_code == 200, reponse.content
        donnees = reponse.json()
        assert donnees["delaiJours"] == 7
        assert donnees["suppressionDemandeeAt"] == "2026-01-15T12:00:00Z"
        assert donnees["supprimableLe"] == "2026-01-22T12:00:00Z"

        encore = client_api.post(
            f"{URL_TONTINES}/{tontine.pk}/avertir-suppression"
        )
        assert encore.status_code == 200
        assert encore.json()["suppressionDemandeeAt"] == donnees[
            "suppressionDemandeeAt"
        ]

    assert Notification.objects.filter(
        titre="Avertissement de suppression"
    ).count() == 2
    assert AuditLog.objects.filter(
        action="TONTINE_SUPPRESSION_AVERTIE"
    ).count() == 1

    inconnue = "00000000-0000-0000-0000-000000000000"
    assert (
        client_api.post(f"{URL_TONTINES}/{inconnue}/avertir").status_code == 404
    )


def test_suppression_exige_avertissement_delai_et_absence_d_argent(
    client_api, creer_utilisateur, monkeypatch
):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    tontine = _tontine(createur, nom="Tontine supprimable")
    TontineMember.objects.create(tontine=tontine, user=createur, ordre_passage=1)
    client_api.force_login(super_admin)

    sans_avertissement = client_api.post(f"{URL_TONTINES}/{tontine.pk}/supprimer")
    assert sans_avertissement.status_code == 400
    assert "avertissement préalable" in sans_avertissement.json()["message"]

    with freeze_time(JANVIER):
        assert (
            client_api.post(f"{URL_TONTINES}/{tontine.pk}/avertir").status_code
            == 200
        )

        reponse = client_api.post(f"{URL_TONTINES}/{tontine.pk}/supprimer")
        assert reponse.status_code == 400
        assert "Délai de 7 jours non écoulé" in reponse.json()["message"]

    monkeypatch.setenv("DELAI_AVERTISSEMENT_SUPPRESSION_JOURS", "0")
    reponse = client_api.post(f"{URL_TONTINES}/{tontine.pk}/supprimer")

    assert reponse.status_code == 200, reponse.content
    assert reponse.json() == {"message": "Tontine supprimée."}
    assert not Tontine.objects.filter(pk=tontine.pk).exists()
    assert Notification.objects.filter(titre="Tontine supprimée").count() == 1
    assert AuditLog.objects.filter(action="TONTINE_SUPPRIMEE").count() == 1


def test_suppression_refusee_si_argent_engage(
    client_api, creer_utilisateur, monkeypatch
):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    tontine = _tontine(createur, nom="Tontine engagée")
    _transaction(
        createur,
        type_transaction=TransactionType.COTISATION,
        montant=10000,
        tontine=tontine,
    )
    client_api.force_login(super_admin)
    assert (
        client_api.post(f"{URL_TONTINES}/{tontine.pk}/avertir").status_code == 200
    )
    monkeypatch.setenv("DELAI_AVERTISSEMENT_SUPPRESSION_JOURS", "0")

    reponse = client_api.post(f"{URL_TONTINES}/{tontine.pk}/supprimer")

    assert reponse.status_code == 400
    assert "argent engagé" in reponse.json()["message"]
    assert Tontine.objects.filter(pk=tontine.pk).exists()


# --- Audit ------------------------------------------------------------------


def test_audit_pagine_et_filtrable(client_api, creer_utilisateur):
    super_admin = _super_admin(creer_utilisateur, principal=True)
    acteur = creer_utilisateur()
    for index in range(3):
        AuditLog.objects.create(
            action="USER_BLOCKED",
            cible=str(acteur.pk),
            acteur_id=str(super_admin.pk),
            details=json.dumps({"index": index}),
        )
    AuditLog.objects.create(
        action="TONTINE_SUPPRIMEE",
        cible="tontine",
        acteur_id=str(acteur.pk),
    )
    client_api.force_login(super_admin)

    reponse = client_api.get(URL_AUDIT, {"page": 1, "limit": 2})
    assert reponse.status_code == 200
    assert reponse.json()["total"] == 4
    assert len(reponse.json()["data"]) == 2
    assert reponse.json()["data"][0]["createdAt"].endswith("Z")

    par_action = client_api.get(URL_AUDIT, {"action": "USER_BLOCKED"})
    assert par_action.json()["total"] == 3
    assert all(
        ligne["action"] == "USER_BLOCKED" for ligne in par_action.json()["data"]
    )

    par_acteur = client_api.get(URL_AUDIT, {"acteurId": str(acteur.pk)})
    assert par_acteur.json()["total"] == 1
    assert par_acteur.json()["data"][0]["action"] == "TONTINE_SUPPRIMEE"

    assert client_api.get(URL_AUDIT, {"page": 0}).status_code == 400
    assert client_api.get(URL_AUDIT, {"limit": 101}).status_code == 400
