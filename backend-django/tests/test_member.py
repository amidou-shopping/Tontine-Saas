"""Espace membre : profil, dashboard, transactions, demandes et cotisations.

Équivalents pytest des routes `/api/member` du contrat (§ 4.1 à 4.9 et 4.14) et
des attentes du cahier des charges : `arriere` réel, `prochainEcheance` vraie
date du tour, `cycleCourantPaye`, `nombreTours`, `tontineNom`, demandes jamais
`null`, rappels in-app et priorités de paiement.
"""

import secrets
from datetime import datetime, timedelta, timezone

import pytest
from freezegun import freeze_time

from apps.accounts.models import Role
from apps.notifications.models import Notification
from apps.payments.models import (
    Transaction,
    TransactionStatus,
    TransactionType,
)
from apps.subscriptions.models import PlanAbonnement, Subscription
from apps.tontines.models import (
    DemandeAdhesion,
    JourSemaine,
    MemberStatus,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
)

pytestmark = pytest.mark.django_db

URL_PROFIL = "/api/member/profil"
URL_TONTINES = "/api/member/tontines"
URL_TRANSACTIONS = "/api/member/transactions"
URL_TRANSACTIONS_ALIAS = "/api/transactions"
URL_DEMANDES = "/api/member/demandes"
URL_NOTIFICATIONS = "/api/member/notifications"
URL_SUPPORT = "/api/member/support-contacts"
URL_COTISATIONS_DUES = "/api/member/cotisations-dues"

MAINTENANT = datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc)


def _tontine(
    createur,
    membres,
    *,
    statut=TontineStatus.ACTIVE,
    montant=10000,
    cycle=1,
    date_debut=None,
    nombre_max_membres=None,
    nom=None,
):
    tontine = Tontine.objects.create(
        nom=nom or f"Tontine {secrets.token_hex(4)}",
        montant_cotisation=montant,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=nombre_max_membres or max(len(membres), 2),
        statut=statut,
        date_debut=date_debut,
        cycle_actuel=cycle,
        code_invitation=secrets.token_hex(4).upper(),
        createur=createur,
    )
    participations = [
        TontineMember.objects.create(
            tontine=tontine,
            user=utilisateur,
            ordre_passage=ordre,
            statut=statut_membre,
        )
        for ordre, (utilisateur, statut_membre) in enumerate(membres, start=1)
    ]
    return tontine, participations


def _paiement(membre, cycle, montant=10000, commission=300):
    return Transaction.objects.create(
        type=TransactionType.COTISATION,
        statut=TransactionStatus.REUSSIE,
        montant_brut=montant,
        montant_commission=commission,
        montant_net=montant - commission,
        user=membre.user,
        tontine=membre.tontine,
        tontine_member=membre,
        cycle_concerne=cycle,
    )


# --- Profil -----------------------------------------------------------------


def test_profil_expose_la_forme_du_contrat(client_api, creer_utilisateur):
    utilisateur = creer_utilisateur(nom="Awa", prenom="Diop")
    client_api.force_login(utilisateur)

    reponse = client_api.get(URL_PROFIL)

    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees["id"] == str(utilisateur.pk)
    assert donnees["email"] == utilisateur.email
    assert donnees["telephone"] == utilisateur.telephone
    assert donnees["nom"] == "Awa"
    assert donnees["prenom"] == "Diop"
    assert donnees["role"] == Role.MEMBER
    assert donnees["isVerified"] is True
    assert donnees["avatarUrl"] is None
    assert donnees["createdAt"].endswith("Z")
    assert donnees["abonnement"] is None


def test_profil_inclut_l_abonnement_reel(client_api, creer_utilisateur):
    utilisateur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    Subscription.objects.create(
        user=utilisateur,
        plan=PlanAbonnement.STANDARD,
        prix_mensuel=1500,
        actif=True,
    )
    client_api.force_login(utilisateur)

    donnees = client_api.get(URL_PROFIL).json()

    assert donnees["abonnement"]["plan"] == PlanAbonnement.STANDARD
    assert donnees["abonnement"]["prixMensuel"] == 1500
    assert donnees["abonnement"]["actif"] is True


def test_patch_profil_modifie_et_refuse_un_telephone_deja_pris(
    client_api, creer_utilisateur
):
    from tests.conftest import telephone_aleatoire

    utilisateur = creer_utilisateur(nom="Ancien", prenom="Nom")
    autre = creer_utilisateur()
    client_api.force_login(utilisateur)

    nouveau_telephone = telephone_aleatoire()
    reponse = client_api.patch(
        URL_PROFIL,
        {
            "nom": "Nouveau",
            "prenom": "Prenom",
            "telephone": nouveau_telephone,
        },
        format="json",
    )

    assert reponse.status_code == 200, reponse.content
    assert reponse.json()["message"] == "Profil mis à jour."
    assert reponse.json()["user"]["nom"] == "Nouveau"
    utilisateur.refresh_from_db()
    assert utilisateur.nom == "Nouveau"
    assert utilisateur.telephone == nouveau_telephone

    reponse = client_api.patch(
        URL_PROFIL, {"telephone": autre.telephone}, format="json"
    )
    assert reponse.status_code == 409
    assert "déjà utilisé" in reponse.json()["message"]

    reponse = client_api.patch(
        URL_PROFIL, {"telephone": "0123456789"}, format="json"
    )
    assert reponse.status_code == 400


def test_espace_membre_exige_une_session(client_api):
    assert client_api.get(URL_PROFIL).status_code == 401
    assert client_api.get(URL_TONTINES).status_code == 401
    assert client_api.get(URL_COTISATIONS_DUES).status_code == 401


# --- Dashboard --------------------------------------------------------------


def test_dashboard_expose_dates_reelles_et_arriere_calcule(
    client_api, creer_utilisateur
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    autre = creer_utilisateur()

    with freeze_time(MAINTENANT):
        tontine, participations = _tontine(
            createur,
            [(membre, MemberStatus.ACTIF), (autre, MemberStatus.ACTIF)],
            montant=10000,
            cycle=2,
            date_debut=MAINTENANT - timedelta(days=8),
            nombre_max_membres=4,
            nom="Tontine des Amies",
        )
        client_api.force_login(membre)

        reponse = client_api.get(URL_TONTINES)

    assert reponse.status_code == 200
    donnees = reponse.json()
    assert len(donnees) == 1
    tontine_json = donnees[0]
    assert tontine_json["id"] == str(tontine.pk)
    assert tontine_json["nom"] == "Tontine des Amies"
    assert tontine_json["montantCotisation"] == 10000
    assert tontine_json["codeInvitation"] == tontine.code_invitation
    assert tontine_json["nombreTours"] == 4
    assert tontine_json["monTour"] == 1
    assert tontine_json["cycleActuel"] == 2
    assert tontine_json["cycleCourantPaye"] is False
    assert tontine_json["statutCotisation"] == "ARRIERE"
    # Échéance du tour courant : dateDebut + (2 - 1) × 7 jours.
    assert tontine_json["prochainEcheance"] == "2026-06-14T08:00:00Z"
    # Arriéré = plus ancienne cotisation impayée (tour 1), amende réelle.
    assert tontine_json["arriere"] == {
        "cycle": 1,
        "cotisationDue": 10000,
        "amende": 1000,
        "montantTotal": 11000,
        "dateEcheance": "2026-06-07T08:00:00Z",
    }
    assert participations[0].ordre_passage == 1


def test_dashboard_cycle_courant_paye_et_tontines_filtrees(
    client_api, creer_utilisateur
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    intrus = creer_utilisateur()

    with freeze_time(MAINTENANT):
        tontine, (participation,) = _tontine(
            createur,
            [(membre, MemberStatus.ACTIF)],
            montant=5000,
            cycle=2,
            date_debut=MAINTENANT - timedelta(days=14),
        )
        _paiement(participation, 1, montant=5000, commission=150)
        _paiement(participation, 2, montant=5000, commission=150)

        # Tontine non active et tontine dont l'utilisateur n'est pas membre.
        _tontine(
            createur,
            [(membre, MemberStatus.ACTIF)],
            statut=TontineStatus.EN_ATTENTE,
        )
        _tontine(
            createur,
            [(intrus, MemberStatus.ACTIF)],
            statut=TontineStatus.ACTIVE,
        )

        client_api.force_login(membre)
        donnees = client_api.get(URL_TONTINES).json()

    assert len(donnees) == 1
    assert donnees[0]["id"] == str(tontine.pk)
    assert donnees[0]["cycleCourantPaye"] is True
    assert donnees[0]["statutCotisation"] == "PAYE"
    assert donnees[0]["arriere"] is None


def test_dashboard_tour_courant_impaye_sans_arriere_est_en_attente(
    client_api, creer_utilisateur
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()

    with freeze_time(MAINTENANT):
        _tontine(
            createur,
            [(membre, MemberStatus.ACTIF)],
            cycle=1,
            date_debut=MAINTENANT,
        )
        client_api.force_login(membre)
        donnees = client_api.get(URL_TONTINES).json()

    assert donnees[0]["cycleCourantPaye"] is False
    assert donnees[0]["arriere"] is None
    assert donnees[0]["statutCotisation"] == "EN_ATTENTE"


# --- Détail et transactions -------------------------------------------------


def test_detail_tontine_membre_ordonne_et_limite_les_transactions(
    client_api, creer_utilisateur
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE, nom="Createur")
    membre = creer_utilisateur()
    second = creer_utilisateur()

    tontine = Tontine.objects.create(
        nom="Tontine détaillée",
        description="Description",
        montant_cotisation=10000,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=2,
        statut=TontineStatus.ACTIVE,
        date_debut=MAINTENANT - timedelta(days=7),
        code_invitation=secrets.token_hex(4).upper(),
        createur=createur,
    )
    # Insertion volontairement désordonnée : la réponse doit trier.
    participation_second = TontineMember.objects.create(
        tontine=tontine, user=second, ordre_passage=2
    )
    participation_membre = TontineMember.objects.create(
        tontine=tontine, user=membre, ordre_passage=1
    )
    for index in range(55):
        _paiement(participation_membre, 1, montant=10000 + index)

    client_api.force_login(membre)
    reponse = client_api.get(f"{URL_TONTINES}/{tontine.pk}")

    assert reponse.status_code == 200, reponse.content
    donnees = reponse.json()
    assert donnees["id"] == str(tontine.pk)
    assert donnees["createur"] == {
        "id": str(createur.pk),
        "nom": "Createur",
        "prenom": createur.prenom,
        "email": createur.email,
        "telephone": createur.telephone,
    }
    assert [m["ordrePassage"] for m in donnees["membres"]] == [1, 2]
    assert donnees["membres"][0]["userId"] == str(membre.pk)
    assert len(donnees["transactions"]) == 50
    assert donnees["transactions"][0]["tontineNom"] == "Tontine détaillée"

    participation_second.delete()

    client_api.force_login(second)
    assert client_api.get(f"{URL_TONTINES}/{tontine.pk}").status_code == 403

    client_api.force_login(membre)
    inconnue = "00000000-0000-0000-0000-000000000000"
    assert client_api.get(f"{URL_TONTINES}/{inconnue}").status_code == 404


def test_transactions_membre_et_alias_avec_tontine_nom(
    client_api, creer_utilisateur
):
    utilisateur = creer_utilisateur()
    autre = creer_utilisateur()
    tontine = Tontine.objects.create(
        nom="Tontine historique",
        montant_cotisation=10000,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=2,
        statut=TontineStatus.ACTIVE,
        code_invitation=secrets.token_hex(4).upper(),
        createur=utilisateur,
    )

    Transaction.objects.bulk_create(
        [
            Transaction(
                type=TransactionType.COTISATION,
                statut=TransactionStatus.REUSSIE,
                montant_brut=10000,
                montant_commission=300,
                montant_net=9700,
                user=utilisateur,
                tontine=tontine,
                cycle_concerne=1,
            )
            for index in range(101)
        ]
    )
    Transaction.objects.create(
        type=TransactionType.COTISATION,
        statut=TransactionStatus.REUSSIE,
        montant_brut=1000,
        montant_commission=30,
        montant_net=970,
        user=autre,
    )

    client_api.force_login(utilisateur)
    reponse = client_api.get(URL_TRANSACTIONS)
    alias = client_api.get(URL_TRANSACTIONS_ALIAS)

    assert reponse.status_code == 200
    assert alias.status_code == 200
    assert reponse.json() == alias.json()
    lignes = reponse.json()
    assert len(lignes) == 100
    assert all(ligne.keys() >= {
        "id",
        "type",
        "statut",
        "montantBrut",
        "montantCommission",
        "montantNet",
        "provider",
        "referenceExterne",
        "cycleConcerne",
        "tontineId",
        "tontineNom",
        "createdAt",
    } for ligne in lignes)
    avec_tontine = [ligne for ligne in lignes if ligne["tontineId"]]
    assert len(avec_tontine) == 100
    assert all(ligne["tontineNom"] == "Tontine historique" for ligne in avec_tontine)


def test_transactions_sans_tontine_ont_un_nom_null(
    client_api, creer_utilisateur
):
    utilisateur = creer_utilisateur()
    Transaction.objects.create(
        type=TransactionType.PASSAGE_ADMIN,
        statut=TransactionStatus.REUSSIE,
        montant_brut=1000,
        montant_commission=0,
        montant_net=1000,
        user=utilisateur,
    )
    client_api.force_login(utilisateur)

    lignes = client_api.get(URL_TRANSACTIONS).json()

    assert len(lignes) == 1
    assert lignes[0]["tontineId"] is None
    assert lignes[0]["tontineNom"] is None


def test_demandes_membre_incluent_toujours_la_tontine(
    client_api, creer_utilisateur
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()
    tontine, _ = _tontine(
        createur,
        [(createur, MemberStatus.ACTIF)],
        statut=TontineStatus.EN_ATTENTE,
        nom="Tontine invitation",
    )
    demande = DemandeAdhesion.objects.create(tontine=tontine, user=membre)

    client_api.force_login(membre)
    reponse = client_api.get(URL_DEMANDES)

    assert reponse.status_code == 200
    lignes = reponse.json()
    assert len(lignes) == 1
    assert lignes[0]["id"] == str(demande.pk)
    assert lignes[0]["tontine"] == {
        "id": str(tontine.pk),
        "nom": "Tontine invitation",
        "codeInvitation": tontine.code_invitation,
        "statut": TontineStatus.EN_ATTENTE,
    }


# --- Notifications ----------------------------------------------------------


def test_notifications_limitees_et_marquage_lu(client_api, creer_utilisateur):
    utilisateur = creer_utilisateur()
    autre = creer_utilisateur()
    notifications = [
        Notification.objects.create(
            user=utilisateur,
            titre=f"Titre {index}",
            message=f"Message {index}",
        )
        for index in range(55)
    ]
    notification_autre = Notification.objects.create(
        user=autre, titre="Autre", message="Autre"
    )

    client_api.force_login(utilisateur)
    reponse = client_api.get(URL_NOTIFICATIONS)

    assert reponse.status_code == 200
    lignes = reponse.json()
    assert len(lignes) == 50
    assert all(ligne["userId"] == str(utilisateur.pk) for ligne in lignes)
    assert all(
        ligne.keys() >= {
            "id",
            "userId",
            "titre",
            "message",
            "type",
            "lien",
            "lue",
            "createdAt",
        }
        for ligne in lignes
    )

    cible = notifications[0]
    reponse = client_api.post(f"{URL_NOTIFICATIONS}/{cible.pk}/lu")
    assert reponse.status_code == 200
    assert reponse.json() == {
        "message": "Notification marquée comme lue.",
        "count": 1,
    }
    cible.refresh_from_db()
    assert cible.lue is True

    intrusive = client_api.post(
        f"{URL_NOTIFICATIONS}/{notification_autre.pk}/lu"
    )
    assert intrusive.status_code == 404
    notification_autre.refresh_from_db()
    assert notification_autre.lue is False

    inconnue = "00000000-0000-0000-0000-000000000000"
    assert (
        client_api.post(f"{URL_NOTIFICATIONS}/{inconnue}/lu").status_code == 404
    )


# --- Cotisations dues -------------------------------------------------------


def test_cotisations_dues_toutes_les_impayees_et_priorite_par_tontine(
    client_api, creer_utilisateur
):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    membre = creer_utilisateur()

    with freeze_time(MAINTENANT):
        tontine_a, (participation_a,) = _tontine(
            admin,
            [(membre, MemberStatus.ACTIF)],
            montant=10000,
            cycle=6,
            date_debut=MAINTENANT - timedelta(days=20),
            nombre_max_membres=6,
            nom="Tontine A",
        )
        _paiement(participation_a, 2)

        tontine_b, _ = _tontine(
            admin,
            [(membre, MemberStatus.ACTIF)],
            montant=5000,
            cycle=1,
            date_debut=MAINTENANT + timedelta(days=2),
            nombre_max_membres=2,
            nom="Tontine B",
        )

        # Ni les tontines non actives, ni les membres exclus ne doivent sortir.
        _tontine(
            admin,
            [(membre, MemberStatus.ACTIF)],
            statut=TontineStatus.EN_ATTENTE,
            cycle=2,
            date_debut=MAINTENANT - timedelta(days=10),
        )
        _tontine(
            admin,
            [(membre, MemberStatus.EXCLU)],
            statut=TontineStatus.ACTIVE,
            cycle=2,
            date_debut=MAINTENANT - timedelta(days=10),
        )

        client_api.force_login(membre)
        reponse = client_api.get(URL_COTISATIONS_DUES)

    assert reponse.status_code == 200, reponse.content
    lignes = reponse.json()
    assert len(lignes) == 6
    assert [ligne["dateEcheance"] for ligne in lignes] == sorted(
        ligne["dateEcheance"] for ligne in lignes
    )

    # Tontine A : tours 1, 3, 4, 5, 6 impayés (le tour 2 est payé).
    lignes_a = [ligne for ligne in lignes if ligne["tontine"] == str(tontine_a.pk)]
    assert [ligne["tour"] for ligne in lignes_a] == [1, 3, 4, 5, 6]
    assert lignes_a[0]["tontineNom"] == "Tontine A"
    assert lignes_a[0]["nombreTours"] == 6
    assert lignes_a[0]["statut"] == "EN_RETARD"
    assert lignes_a[0]["amende"] == 1000
    assert lignes_a[0]["montantTotal"] == 11000
    assert lignes_a[0]["peutPayer"] is True
    assert all(ligne["peutPayer"] is False for ligne in lignes_a[1:])

    # Tour 4 : échéance future (dans un jour), donc sans amende.
    tour_4 = next(ligne for ligne in lignes_a if ligne["tour"] == 4)
    assert tour_4["statut"] == "A_PAYER"
    assert tour_4["amende"] == 0
    assert tour_4["montantTotal"] == 10000
    assert tour_4["dateEcheance"] == "2026-06-16T08:00:00Z"

    # Tontine B : une seule ligne, future, payable.
    lignes_b = [ligne for ligne in lignes if ligne["tontine"] == str(tontine_b.pk)]
    assert len(lignes_b) == 1
    assert lignes_b[0]["tour"] == 1
    assert lignes_b[0]["statut"] == "A_PAYER"
    assert lignes_b[0]["amende"] == 0
    assert lignes_b[0]["peutPayer"] is True

    assert sum(1 for ligne in lignes if ligne["peutPayer"]) == 2
