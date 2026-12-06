"""Abonnements SaaS : grille cible, essai unique, annulation et échéances.

Équivalents pytest de `backend/test/abonnements.spec.ts` **adaptés à la grille
du cahier des charges** (500/5 000 F membre, 1 500/10 000 F admin, essai de six
mois, 2/3 tontines) : les anciennes assertions NestJS (5 000/15 000, 1/5,
essai 14 jours) sont volontairement remplacées, l'écart est documenté dans
`docs/parite-tests.md`.
"""

import secrets
import threading
from datetime import datetime, timedelta, timezone

import pytest
from django.db import connections
from freezegun import freeze_time

from apps.accounts.models import Role
from apps.audit.models import AuditLog
from apps.subscriptions.models import PlanAbonnement, Subscription
from apps.subscriptions.services import changer_plan, lire_parametres_abonnements
from apps.tontines.models import (
    DemandeAdhesion,
    JourSemaine,
    Tontine,
    TontineFrequency,
    TontineStatus,
)

pytestmark = pytest.mark.django_db

URL_ABONNEMENT = "/api/subscriptions"
URL_PLANS = "/api/subscriptions/plans"
URL_CHANGER_PLAN = "/api/subscriptions/changer-plan"
URL_RENOUVELER = "/api/subscriptions/renouveler"
URL_ANNULER = "/api/subscriptions/annuler"
URL_REJOINDRE = "/api/tontines/rejoindre-par-code"

MAINTENANT = datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc)


def _abonnement(utilisateur, **extra):
    valeurs = {
        "plan": PlanAbonnement.GRATUIT,
        "prix_mensuel": 0,
        "actif": True,
        "a_utilise_essai": False,
        "en_essai": False,
    }
    valeurs.update(extra)
    return Subscription.objects.create(user=utilisateur, **valeurs)


def _tontine_en_attente(createur, nom="Tontine invitation"):
    return Tontine.objects.create(
        nom=nom,
        montant_cotisation=10000,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.VENDREDI,
        nombre_max_membres=4,
        statut=TontineStatus.EN_ATTENTE,
        code_invitation=secrets.token_hex(4).upper(),
        createur=createur,
    )


# --- Grille tarifaire -------------------------------------------------------


def test_grille_cible_pour_un_membre(client_api, creer_utilisateur):
    membre = creer_utilisateur(role=Role.MEMBER)
    client_api.force_login(membre)

    reponse = client_api.get(URL_PLANS)

    assert reponse.status_code == 200
    grille = reponse.json()
    assert grille["prixStandardFcfa"] == 500
    assert grille["prixPremiumFcfa"] == 5000
    assert grille["prixAnnuelStandardFcfa"] == 5000
    assert grille["prixAnnuelPremiumFcfa"] == 5000
    assert grille["limiteTontinesGratuites"] == 2
    assert grille["limiteTontinesStandard"] == 2
    assert grille["dureeEssaiJours"] == 180
    plans = {plan["plan"]: plan for plan in grille["plans"]}
    assert plans[PlanAbonnement.GRATUIT]["prixMensuel"] == 0
    assert plans[PlanAbonnement.STANDARD]["prixMensuel"] == 500
    assert plans[PlanAbonnement.PREMIUM]["prixAnnuel"] == 5000
    assert grille["limitesParRole"]["MEMBER"] == {
        "essaiJours": 180,
        "limiteTontines": 2,
        "prixMensuel": 500,
        "prixAnnuel": 5000,
    }


def test_grille_cible_pour_un_admin_tontine(client_api, creer_utilisateur):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin)

    grille = client_api.get(URL_PLANS).json()

    assert grille["prixStandardFcfa"] == 1500
    assert grille["prixPremiumFcfa"] == 10000
    assert grille["limiteTontinesGratuites"] == 3
    assert grille["limitesParRole"]["ADMIN_TONTINE"] == {
        "essaiJours": 180,
        "limiteTontines": 3,
        "prixMensuel": 1500,
        "prixAnnuel": 10000,
    }
    assert grille["limitesParRole"]["SUPER_ADMIN"]["limiteTontines"] is None


def test_surcharges_entieres_de_la_grille(
    client_api, creer_utilisateur, monkeypatch
):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin)

    monkeypatch.setenv("PRIX_STANDARD_FCFA", "2000")
    monkeypatch.setenv("PRIX_PREMIUM_FCFA", "12000")
    monkeypatch.setenv("DUREE_ESSAI_JOURS", "90")

    grille = client_api.get(URL_PLANS).json()

    assert grille["prixStandardFcfa"] == 2000
    assert grille["prixPremiumFcfa"] == 12000
    assert grille["prixAnnuelStandardFcfa"] == 12000
    assert grille["dureeEssaiJours"] == 90
    assert grille["plans"][1]["prixMensuel"] == 2000

    # Une surcharge spécifique au rôle primes sur la surcharge générique.
    monkeypatch.setenv("PRIX_ADMIN_MENSUEL_FCFA", "2500")
    monkeypatch.setenv("LIMITE_TONTINES_ADMIN", "4")
    grille = client_api.get(URL_PLANS).json()
    assert grille["prixStandardFcfa"] == 2500
    assert grille["limiteTontinesGratuites"] == 4
    assert grille["limitesParRole"]["ADMIN_TONTINE"]["prixMensuel"] == 2500
    assert grille["limitesParRole"]["MEMBER"]["prixMensuel"] == 2000


def test_prix_decimal_refuse(monkeypatch):
    monkeypatch.setenv("PRIX_STANDARD_FCFA", "500.5")

    with pytest.raises(ValueError):
        lire_parametres_abonnements(Role.ADMIN_TONTINE)

    monkeypatch.setenv("PRIX_STANDARD_FCFA", "-1")
    with pytest.raises(ValueError):
        lire_parametres_abonnements(Role.ADMIN_TONTINE)


# --- Lecture de l'abonnement ------------------------------------------------


def test_abonnement_synthetique_sans_ligne(client_api, creer_utilisateur):
    membre = creer_utilisateur()
    client_api.force_login(membre)

    reponse = client_api.get(URL_ABONNEMENT)

    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees["id"] == "gratuit"
    assert donnees["userId"] == str(membre.pk)
    assert donnees["plan"] == PlanAbonnement.GRATUIT
    assert donnees["prixMensuel"] == 0
    assert donnees["dateFin"] is None
    assert donnees["actif"] is True
    assert donnees["enEssai"] is False


def test_abonnement_expire_est_renvoye_inactif(client_api, creer_utilisateur):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    _abonnement(
        admin,
        plan=PlanAbonnement.STANDARD,
        prix_mensuel=1500,
        date_fin=MAINTENANT - timedelta(days=1),
        a_utilise_essai=True,
    )
    client_api.force_login(admin)

    donnees = client_api.get(URL_ABONNEMENT).json()

    assert donnees["actif"] is False
    assert donnees["enEssai"] is False
    assert donnees["plan"] == PlanAbonnement.STANDARD


def test_abonnement_en_essai_actif(client_api, creer_utilisateur):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    with freeze_time(MAINTENANT):
        _abonnement(
            admin,
            plan=PlanAbonnement.STANDARD,
            prix_mensuel=0,
            date_fin=MAINTENANT + timedelta(days=100),
            a_utilise_essai=True,
            en_essai=True,
        )
        client_api.force_login(admin)

        donnees = client_api.get(URL_ABONNEMENT).json()

    assert donnees["actif"] is True
    assert donnees["enEssai"] is True


# --- Changement de plan -----------------------------------------------------


def test_changer_plan_est_reserve_aux_admins(client_api, creer_utilisateur):
    membre = creer_utilisateur(role=Role.MEMBER)
    client_api.force_login(membre)

    reponse = client_api.post(
        URL_CHANGER_PLAN, {"plan": PlanAbonnement.STANDARD}, format="json"
    )

    assert reponse.status_code == 403
    assert Subscription.objects.count() == 0


def test_changer_plan_offre_un_seul_essai_de_six_mois(
    client_api, creer_utilisateur
):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin)

    with freeze_time(MAINTENANT):
        reponse = client_api.post(
            URL_CHANGER_PLAN,
            {"plan": PlanAbonnement.STANDARD, "periodicite": "MENSUEL"},
            format="json",
        )

        assert reponse.status_code == 200, reponse.content
        premier = reponse.json()
        assert premier["plan"] == PlanAbonnement.STANDARD
        assert premier["prixMensuel"] == 0
        assert premier["enEssai"] is True
        assert premier["dateFin"] == (MAINTENANT + timedelta(days=180)).isoformat().replace(
            "+00:00", "Z"
        )
        assert premier["actif"] is True

        # Pendant l'essai, un changement de formule ne consomme pas un 2e essai
        # et ne modifie pas la date de fin.
        reponse = client_api.post(
            URL_CHANGER_PLAN,
            {"plan": PlanAbonnement.PREMIUM, "periodicite": "ANNUEL"},
            format="json",
        )
        assert reponse.status_code == 200
        second = reponse.json()
        assert second["plan"] == PlanAbonnement.PREMIUM
        assert second["enEssai"] is True
        assert second["prixMensuel"] == 0
        assert second["dateFin"] == premier["dateFin"]

    abonnement = Subscription.objects.get(user=admin)
    assert abonnement.a_utilise_essai is True
    assert AuditLog.objects.filter(action="ABONNEMENT_CHANGÉ").count() == 2


@pytest.mark.django_db(transaction=True)
def test_serialise_deux_changements_de_plan_concurrents(creer_utilisateur):
    """Deux appels simultanés : un seul abonnement et un seul essai.

    Le verrou consultatif PostgreSQL sérialise les changements d'un même
    utilisateur. Sans lui, deux transactions liraient « aucun abonnement » et
    la seconde violerait l'unicité. Ici les deux changements de formule
    aboutissent, mais partagent l'abonnement et la même fenêtre d'essai.
    """

    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    barriere = threading.Barrier(2, timeout=10)
    resultats: dict[str, dict] = {}
    erreurs: dict[str, Exception] = {}

    def changer(cle: str, plan: str) -> None:
        try:
            barriere.wait()
            resultats[cle] = changer_plan(admin, plan)
        except Exception as exc:  # noqa: BLE001 - collecté puis vérifié
            erreurs[cle] = exc
        finally:
            # Chaque thread ouvre sa propre connexion : on la referme pour ne
            # pas bloquer le nettoyage de la base de test.
            connections.close_all()

    threads = [
        threading.Thread(
            target=changer, args=("standard", PlanAbonnement.STANDARD)
        ),
        threading.Thread(
            target=changer, args=("premium", PlanAbonnement.PREMIUM)
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert not any(thread.is_alive() for thread in threads)

    # Les deux appels aboutissent, mais un seul abonnement (et un seul essai)
    # existe : sans le verrou consultatif, le second `create` violerait la
    # contrainte d'unicité et l'appel échouerait.
    assert len(resultats) == 2, erreurs
    assert erreurs == {}
    assert Subscription.objects.filter(user=admin).count() == 1

    abonnement = Subscription.objects.get(user=admin)
    assert abonnement.a_utilise_essai is True
    assert abonnement.en_essai is True
    assert abonnement.prix_mensuel == 0

    # Une seule fenêtre d'essai : les deux réponses partagent l'abonnement et
    # la même date de fin, quel que soit l'ordre d'exécution.
    identifiants = {donnees["id"] for donnees in resultats.values()}
    dates_fin = {donnees["dateFin"] for donnees in resultats.values()}
    assert identifiants == {str(abonnement.pk)}
    assert len(dates_fin) == 1

    assert AuditLog.objects.filter(action="ABONNEMENT_CHANGÉ").count() == 2


def test_essai_deja_utilise_refuse_un_nouveau_plan(
    client_api, creer_utilisateur
):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    _abonnement(
        admin,
        plan=PlanAbonnement.GRATUIT,
        a_utilise_essai=True,
        en_essai=False,
    )
    client_api.force_login(admin)

    reponse = client_api.post(
        URL_CHANGER_PLAN, {"plan": PlanAbonnement.STANDARD}, format="json"
    )

    assert reponse.status_code == 409
    assert "essai gratuit a déjà été utilisé" in reponse.json()["message"]
    assert Subscription.objects.get(user=admin).plan == PlanAbonnement.GRATUIT


def test_changer_plan_invalide_est_refuse(client_api, creer_utilisateur):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin)

    assert (
        client_api.post(
            URL_CHANGER_PLAN, {"plan": "PLATINE"}, format="json"
        ).status_code
        == 400
    )
    assert (
        client_api.post(
            URL_CHANGER_PLAN,
            {"plan": PlanAbonnement.STANDARD, "periodicite": "HEBDOMADAIRE"},
            format="json",
        ).status_code
        == 400
    )


def test_super_admin_reste_gratuit(client_api, creer_utilisateur):
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    client_api.force_login(super_admin)

    reponse = client_api.post(
        URL_CHANGER_PLAN, {"plan": PlanAbonnement.PREMIUM}, format="json"
    )

    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees["plan"] == PlanAbonnement.GRATUIT
    assert donnees["prixMensuel"] == 0
    assert donnees["dateFin"] is None
    assert donnees["enEssai"] is False


# --- Renouvellement et annulation -------------------------------------------


def test_renouveler_refuse_sans_paiement_confirme(
    client_api, creer_utilisateur
):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin)

    assert client_api.post(URL_RENOUVELER).status_code == 404

    _abonnement(admin, plan=PlanAbonnement.GRATUIT)
    reponse = client_api.post(URL_RENOUVELER)
    assert reponse.status_code == 400
    assert "besoin" in reponse.json()["message"]

    abonnement = Subscription.objects.get(user=admin)
    abonnement.plan = PlanAbonnement.STANDARD
    abonnement.save(update_fields=["plan"])

    reponse = client_api.post(URL_RENOUVELER)
    assert reponse.status_code == 400
    assert "paiement confirmé" in reponse.json()["message"]


def test_annuler_desactive_immediatement(client_api, creer_utilisateur):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin)

    assert client_api.post(URL_ANNULER).status_code == 404

    _abonnement(
        admin,
        plan=PlanAbonnement.STANDARD,
        prix_mensuel=1500,
        en_essai=True,
        a_utilise_essai=True,
        date_fin=MAINTENANT + timedelta(days=100),
    )

    with freeze_time(MAINTENANT):
        reponse = client_api.post(URL_ANNULER)

    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees["actif"] is False
    assert donnees["enEssai"] is False
    assert donnees["dateFin"] == MAINTENANT.isoformat().replace("+00:00", "Z")
    assert AuditLog.objects.filter(action="ABONNEMENT_ANNULÉ").count() == 1


# --- Effet sur la création et l'adhésion ------------------------------------


def test_abonnement_expire_bloque_l_adhesion_mais_pas_l_absence_de_ligne(
    client_api, creer_utilisateur
):
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    tontine = _tontine_en_attente(admin)

    expire = creer_utilisateur()
    _abonnement(
        expire,
        date_fin=MAINTENANT - timedelta(days=1),
        a_utilise_essai=True,
    )
    client_api.force_login(expire)

    with freeze_time(MAINTENANT):
        reponse = client_api.post(
            URL_REJOINDRE,
            {"codeInvitation": tontine.code_invitation},
            format="json",
        )

    assert reponse.status_code == 403
    assert "abonnement a expiré" in reponse.json()["message"]
    assert DemandeAdhesion.objects.count() == 0

    # Aucune ligne d'abonnement = abonnement GRATUIT synthétique encore actif.
    sans_ligne = creer_utilisateur()
    client_api.force_login(sans_ligne)

    with freeze_time(MAINTENANT):
        reponse = client_api.post(
            URL_REJOINDRE,
            {"codeInvitation": tontine.code_invitation},
            format="json",
        )

    assert reponse.status_code == 201, reponse.content
    assert DemandeAdhesion.objects.filter(user=sans_ligne).count() == 1
