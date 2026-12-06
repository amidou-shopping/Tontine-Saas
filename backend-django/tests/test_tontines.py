"""Tontines : création, découverte, adhésion, demandes, membres et démarrage.

Équivalents pytest des suites Jest `createur-membre.spec.ts`,
`notifications-adhesion.spec.ts` et de la partie « démarrage au jour de
cotisation » de `regles-financieres.spec.ts`.
"""

import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from django.core.management import call_command
from freezegun import freeze_time

from apps.accounts.models import Role
from apps.audit.models import AuditLog
from apps.notifications.models import Notification, TypeNotification
from apps.subscriptions.models import PlanAbonnement, Subscription
from apps.tontines.models import (
    DemandeAdhesion,
    JourSemaine,
    MemberStatus,
    StatutDemandeAdhesion,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
    TontineType,
)

pytestmark = pytest.mark.django_db

URL_TONTINES = "/api/tontines"
URL_MES_TONTINES = "/api/tontines/admin/mes-tontines"
URL_REJOINDRE_PAR_CODE = "/api/tontines/rejoindre-par-code"


def _abonnement(
    utilisateur,
    plan=PlanAbonnement.GRATUIT,
    actif=True,
    date_fin=None,
):
    return Subscription.objects.create(
        user=utilisateur,
        plan=plan,
        prix_mensuel=0,
        actif=actif,
        date_fin=date_fin,
    )


def _admin_abonne(creer_utilisateur, plan=PlanAbonnement.GRATUIT, **extra):
    utilisateur = creer_utilisateur(role=Role.ADMIN_TONTINE, **extra)
    _abonnement(utilisateur, plan)
    return utilisateur


def _donnees_creation(**extra):
    donnees = {
        "nom": "Tontine de test",
        "montantCotisation": 10000,
        "jourCotisation": JourSemaine.VENDREDI,
        "nombreMaxMembres": 2,
    }
    donnees.update(extra)
    return donnees


def _creer_tontine_api(client_api, admin, **extra):
    client_api.force_login(admin)
    reponse = client_api.post(
        URL_TONTINES, _donnees_creation(**extra), format="json"
    )
    assert reponse.status_code == 201, reponse.content
    return Tontine.objects.get(pk=reponse.json()["id"])


def _creer_tontine_modele(
    createur,
    statut=TontineStatus.EN_ATTENTE,
    nombre_max_membres=2,
    nom=None,
    **extra,
):
    return Tontine.objects.create(
        nom=nom or f"Tontine {secrets.token_hex(4)}",
        montant_cotisation=10000,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.VENDREDI,
        nombre_max_membres=nombre_max_membres,
        statut=statut,
        code_invitation=secrets.token_hex(4).upper(),
        createur=createur,
        **extra,
    )


def _ajouter_membre(tontine, utilisateur, ordre):
    return TontineMember.objects.create(
        tontine=tontine,
        user=utilisateur,
        ordre_passage=ordre,
        statut=MemberStatus.ACTIF,
    )


# --- Création ---------------------------------------------------------------


def test_creation_refusee_pour_membre_sans_abonnement_ou_abonnement_expire(
    client_api, creer_utilisateur
):
    membre = creer_utilisateur(role=Role.MEMBER)
    client_api.force_login(membre)
    reponse = client_api.post(
        URL_TONTINES, _donnees_creation(), format="json"
    )
    assert reponse.status_code == 403
    assert "administrateurs de tontine" in reponse.json()["message"]
    assert Tontine.objects.count() == 0

    admin_sans_abonnement = creer_utilisateur(role=Role.ADMIN_TONTINE)
    client_api.force_login(admin_sans_abonnement)
    reponse = client_api.post(
        URL_TONTINES, _donnees_creation(), format="json"
    )
    assert reponse.status_code == 403
    assert "Limite d'abonnement" in reponse.json()["message"]
    assert Tontine.objects.count() == 0

    expire = creer_utilisateur(role=Role.ADMIN_TONTINE)
    _abonnement(
        expire, date_fin=datetime.now(timezone.utc) - timedelta(days=1)
    )
    client_api.force_login(expire)
    reponse = client_api.post(
        URL_TONTINES, _donnees_creation(), format="json"
    )
    assert reponse.status_code == 403
    assert Tontine.objects.count() == 0


def test_super_admin_cree_sans_abonnement(client_api, creer_utilisateur):
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    client_api.force_login(super_admin)
    reponse = client_api.post(
        URL_TONTINES, _donnees_creation(nom="Tontine Super"), format="json"
    )
    assert reponse.status_code == 201, reponse.content
    assert reponse.json()["nom"] == "Tontine Super"


def test_creation_cree_la_tontine_et_le_membre_createur_atomiquement(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    client_api.force_login(admin)

    reponse = client_api.post(
        URL_TONTINES,
        _donnees_creation(
            nom="Tontine du créateur",
            description="Une description",
            type=TontineType.INVESTISSEMENT,
            nombreMaxMembres=4,
        ),
        format="json",
    )

    assert reponse.status_code == 201, reponse.content
    corps = reponse.json()
    assert corps["nom"] == "Tontine du créateur"
    assert corps["description"] == "Une description"
    assert corps["type"] == TontineType.INVESTISSEMENT
    assert corps["montantCotisation"] == 10000
    assert isinstance(corps["montantCotisation"], int)
    assert corps["frequence"] == TontineFrequency.HEBDOMADAIRE
    assert corps["jourCotisation"] == JourSemaine.VENDREDI
    assert corps["tauxCommission"] == 0.03
    assert corps["nombreMaxMembres"] == 4
    assert corps["statut"] == TontineStatus.EN_ATTENTE
    assert corps["cycleActuel"] == 1
    assert corps["dateDebut"] is None
    assert corps["suppressionDemandeeAt"] is None
    assert corps["createurId"] == str(admin.pk)
    assert re.fullmatch(r"[0-9A-F]{8}", corps["codeInvitation"])
    assert corps["createdAt"].endswith("Z")
    assert corps["updatedAt"].endswith("Z")

    tontine = Tontine.objects.get(pk=corps["id"])
    membre = TontineMember.objects.get(tontine=tontine)
    assert membre.user_id == admin.pk
    assert membre.ordre_passage == 1
    assert membre.statut == MemberStatus.ACTIF
    assert membre.a_deja_recu is False

    audit = AuditLog.objects.get(action="TONTINE_CREEE")
    assert audit.cible == str(tontine.pk)
    assert audit.acteur_id == str(admin.pk)
    assert tontine.nom in audit.details
    assert corps["codeInvitation"] in audit.details


def test_creation_refuse_les_champs_inconnus_et_les_validations(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    client_api.force_login(admin)

    cas = [
        ({"role": Role.SUPER_ADMIN}, "Champ non autorisé"),
        ({"nombreMaxMembres": 1}, "au moins 2"),
        ({"nombreMaxMembres": 101}, "plus de 100"),
        ({"montantCotisation": 0}, "entier positif"),
        ({"jourCotisation": "LUNDI_ERREUR"}, "Jour de cotisation invalide"),
    ]
    for surcharge, attendu in cas:
        reponse = client_api.post(
            URL_TONTINES, _donnees_creation(**surcharge), format="json"
        )
        assert reponse.status_code == 400, (surcharge, reponse.content)
        assert attendu in str(reponse.json()["message"])

    assert Tontine.objects.count() == 0


def test_creation_limitee_pour_l_essai_gratuit(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    client_api.force_login(admin)

    for index in range(3):
        reponse = client_api.post(
            URL_TONTINES,
            _donnees_creation(nom=f"Tontine {index}"),
            format="json",
        )
        assert reponse.status_code == 201, reponse.content

    reponse = client_api.post(
        URL_TONTINES, _donnees_creation(nom="Trop"), format="json"
    )
    assert reponse.status_code == 403
    assert "Limite d'abonnement" in reponse.json()["message"]
    assert Tontine.objects.filter(createur=admin).count() == 3


def test_formule_payante_leve_la_limite(client_api, creer_utilisateur):
    admin = _admin_abonne(creer_utilisateur, plan=PlanAbonnement.STANDARD)
    client_api.force_login(admin)

    for index in range(4):
        reponse = client_api.post(
            URL_TONTINES,
            _donnees_creation(nom=f"Payante {index}"),
            format="json",
        )
        assert reponse.status_code == 201, reponse.content

    assert Tontine.objects.filter(createur=admin).count() == 4


# --- Découverte et gestion --------------------------------------------------


def test_decouverte_ne_liste_que_les_tontines_en_attente(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    en_attente = _creer_tontine_modele(admin, nom="En attente")
    _ajouter_membre(en_attente, admin, 1)
    _creer_tontine_modele(admin, statut=TontineStatus.ACTIVE, nom="Active")

    client_api.force_login(admin)
    reponse = client_api.get(URL_TONTINES)

    assert reponse.status_code == 200
    corps = reponse.json()
    assert [element["id"] for element in corps] == [str(en_attente.pk)]
    assert corps[0]["createur"] == {
        "nom": admin.nom,
        "prenom": admin.prenom,
    }
    assert corps[0]["_count"] == {"membres": 1}


def test_mes_tontines_inclut_membres_et_demandes_en_attente(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    autre_admin = _admin_abonne(creer_utilisateur)
    demandeur = creer_utilisateur(role=Role.MEMBER)

    tontine = _creer_tontine_api(client_api, admin)
    _creer_tontine_api(client_api, autre_admin, nom="Tontine autre")
    DemandeAdhesion.objects.create(tontine=tontine, user=demandeur)

    client_api.force_login(admin)
    reponse = client_api.get(URL_MES_TONTINES)

    assert reponse.status_code == 200
    corps = reponse.json()
    assert [element["id"] for element in corps] == [str(tontine.pk)]
    assert corps[0]["_count"] == {"membres": 1, "demandesAdhesion": 1}
    assert corps[0]["createur"]["email"] == admin.email
    assert corps[0]["membres"][0]["userId"] == str(admin.pk)
    assert corps[0]["membres"][0]["user"]["email"] == admin.email
    demande = corps[0]["demandesAdhesion"][0]
    assert demande["userId"] == str(demandeur.pk)
    assert "tontine" not in demande

    client_api.force_login(demandeur)
    assert client_api.get(URL_MES_TONTINES).status_code == 403


# --- Adhésion et demandes ---------------------------------------------------


def test_rejoindre_par_code_cree_une_demande_et_notifie_le_createur(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    demandeur = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin)

    client_api.force_login(demandeur)
    reponse = client_api.post(
        URL_REJOINDRE_PAR_CODE,
        {"codeInvitation": tontine.code_invitation.lower()},
        format="json",
    )

    assert reponse.status_code == 201, reponse.content
    corps = reponse.json()
    assert corps["message"] == (
        "Demande envoyée à l’administrateur de la tontine."
    )
    assert corps["statut"] == StatutDemandeAdhesion.EN_ATTENTE
    assert corps["tontineId"] == str(tontine.pk)

    demande = DemandeAdhesion.objects.get(pk=corps["demandeId"])
    assert demande.tontine_id == tontine.pk
    assert demande.user_id == demandeur.pk
    assert demande.statut == StatutDemandeAdhesion.EN_ATTENTE

    notification = Notification.objects.get(user=admin)
    assert notification.titre == "Nouvelle demande d’adhésion"
    assert tontine.nom in notification.message
    assert notification.lien == (
        f"/admin-tontines?tontineId={tontine.pk}"
        f"&demandeId={demande.pk}"
    )


def test_createur_ne_peut_pas_rejoindre_sa_propre_tontine(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    tontine = _creer_tontine_api(client_api, admin)

    for url, donnees in (
        (f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}),
        (
            URL_REJOINDRE_PAR_CODE,
            {"codeInvitation": tontine.code_invitation},
        ),
    ):
        reponse = client_api.post(url, donnees, format="json")
        assert reponse.status_code == 400
        assert "créateur" in reponse.json()["message"]

    assert DemandeAdhesion.objects.count() == 0
    assert Notification.objects.count() == 0


def test_adhesion_refuse_doublons_complete_et_tontine_demarree(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    demandeur = creer_utilisateur(role=Role.MEMBER)
    troisieme = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=2)

    client_api.force_login(demandeur)
    assert client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    ).status_code == 201

    doublon = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    )
    assert doublon.status_code == 409
    assert "déjà en attente" in doublon.json()["message"]

    # Le second membre est ajouté par l'administrateur : la tontine est pleine.
    client_api.force_login(admin)
    assert client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(troisieme.pk)},
        format="json",
    ).status_code == 201

    # NestJS contrôle la capacité avant l'appartenance : un membre déjà inscrit
    # dans une tontine complète reçoit donc « complète », pas « déjà inscrit ».
    client_api.force_login(troisieme)
    membre = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    )
    assert membre.status_code == 400
    assert "complète" in membre.json()["message"]

    quatrieme = creer_utilisateur(role=Role.MEMBER)
    client_api.force_login(quatrieme)
    complete = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    )
    assert complete.status_code == 400
    assert "complète" in complete.json()["message"]

    tontine.statut = TontineStatus.ACTIVE
    tontine.save(update_fields=["statut", "updated_at"])
    demarree = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    )
    assert demarree.status_code == 400
    assert "déjà démarré" in demarree.json()["message"]

    # « Déjà inscrit » n'apparaît que si la tontine n'est pas encore complète.
    ouverte = _creer_tontine_api(
        client_api, admin, nom="Tontine ouverte", nombreMaxMembres=3
    )
    _ajouter_membre(ouverte, demandeur, 2)
    client_api.force_login(demandeur)
    inscrit = client_api.post(
        f"{URL_TONTINES}/{ouverte.pk}/rejoindre", {}, format="json"
    )
    assert inscrit.status_code == 409
    assert "déjà inscrit" in inscrit.json()["message"]


def test_lire_une_demande_est_reserve_au_createur(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    autre_admin = _admin_abonne(creer_utilisateur)
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    demandeur = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin)
    client_api.force_login(demandeur)
    corps = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    ).json()
    demande = DemandeAdhesion.objects.get(pk=corps["demandeId"])

    client_api.force_login(admin)
    reponse = client_api.get(f"{URL_TONTINES}/demandes/{demande.pk}")
    assert reponse.status_code == 200
    detail = reponse.json()
    assert detail["dejaTraitee"] is False
    assert "en attente" in detail["message"]
    assert detail["tontine"]["id"] == str(tontine.pk)
    assert detail["user"]["email"] == demandeur.email

    for intrus in (autre_admin, super_admin):
        client_api.force_login(intrus)
        refus = client_api.get(f"{URL_TONTINES}/demandes/{demande.pk}")
        assert refus.status_code == 403
        assert "administrateur de cette tontine" in refus.json()["message"]
        assert client_api.get(
            f"{URL_TONTINES}/{tontine.pk}/demandes"
        ).status_code == 403


def test_lister_les_demandes_pour_le_proprietaire(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    premier = creer_utilisateur(role=Role.MEMBER)
    second = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=3)
    DemandeAdhesion.objects.create(tontine=tontine, user=premier)
    DemandeAdhesion.objects.create(tontine=tontine, user=second)

    client_api.force_login(admin)
    reponse = client_api.get(f"{URL_TONTINES}/{tontine.pk}/demandes")

    assert reponse.status_code == 200
    corps = reponse.json()
    assert {element["userId"] for element in corps} == {
        str(premier.pk),
        str(second.pk),
    }
    assert all("user" in element and "tontine" not in element for element in corps)


def test_accepter_une_demande_ajoute_le_membre_et_notifie(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    demandeur = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin)
    client_api.force_login(demandeur)
    corps = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    ).json()
    demande = DemandeAdhesion.objects.get(pk=corps["demandeId"])

    client_api.force_login(admin)
    reponse = client_api.post(
        f"{URL_TONTINES}/demandes/{demande.pk}/accepter", {}, format="json"
    )

    assert reponse.status_code == 201, reponse.content
    resultat = reponse.json()
    assert resultat["message"] == (
        "Demande acceptée : le membre a rejoint la tontine."
    )
    assert resultat["accepte"] is True
    assert resultat["userId"] == str(demandeur.pk)
    assert resultat["nomTontine"] == tontine.nom
    assert "motif" not in resultat

    membre = TontineMember.objects.get(tontine=tontine, user=demandeur)
    assert membre.ordre_passage == 2
    assert membre.statut == MemberStatus.ACTIF

    demande.refresh_from_db()
    assert demande.statut == StatutDemandeAdhesion.ACCEPTEE
    assert demande.traitee_at is not None
    assert demande.traitee_par_id == admin.pk

    notification = Notification.objects.get(user=demandeur)
    assert notification.titre == "Demande acceptée"
    assert notification.type == TypeNotification.SUCCESS
    assert tontine.nom in notification.message

    detail = client_api.get(f"{URL_TONTINES}/demandes/{demande.pk}").json()
    assert detail["dejaTraitee"] is True
    assert detail["statut"] == StatutDemandeAdhesion.ACCEPTEE
    assert "déjà été acceptée" in detail["message"]

    second = client_api.post(
        f"{URL_TONTINES}/demandes/{demande.pk}/refuser", {}, format="json"
    )
    assert second.status_code == 409
    assert "déjà été acceptée" in second.json()["message"]


def test_refuser_une_demande_avec_motif_et_notifier(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    demandeur = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin)
    client_api.force_login(demandeur)
    corps = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/rejoindre", {}, format="json"
    ).json()
    demande = DemandeAdhesion.objects.get(pk=corps["demandeId"])

    client_api.force_login(admin)
    reponse = client_api.post(
        f"{URL_TONTINES}/demandes/{demande.pk}/refuser",
        {"motifRefus": "  Dossier incomplet  "},
        format="json",
    )

    assert reponse.status_code == 201, reponse.content
    resultat = reponse.json()
    assert resultat["message"] == "Demande refusée."
    assert resultat["accepte"] is False
    assert resultat["motif"] == "Dossier incomplet"
    assert resultat["userId"] == str(demandeur.pk)

    demande.refresh_from_db()
    assert demande.statut == StatutDemandeAdhesion.REFUSEE
    assert demande.motif_refus == "Dossier incomplet"
    assert demande.traitee_par_id == admin.pk

    notification = Notification.objects.get(user=demandeur)
    assert notification.titre == "Demande refusée"
    assert notification.type == TypeNotification.WARNING
    assert "Dossier incomplet" in notification.message

    detail = client_api.get(f"{URL_TONTINES}/demandes/{demande.pk}").json()
    assert detail["dejaTraitee"] is True
    assert "déjà été refusée" in detail["message"]

    second = client_api.post(
        f"{URL_TONTINES}/demandes/{demande.pk}/accepter", {}, format="json"
    )
    assert second.status_code == 409


def test_accepter_refuse_une_tontine_demarree(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    demandeur = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=2)
    autre = creer_utilisateur(role=Role.MEMBER)
    _ajouter_membre(tontine, autre, 2)
    tontine.statut = TontineStatus.ACTIVE
    tontine.save(update_fields=["statut", "updated_at"])
    demande = DemandeAdhesion.objects.create(
        tontine=tontine, user=demandeur
    )

    client_api.force_login(admin)
    reponse = client_api.post(
        f"{URL_TONTINES}/demandes/{demande.pk}/accepter", {}, format="json"
    )
    assert reponse.status_code == 400
    assert "déjà démarré" in reponse.json()["message"]


# --- Membres ----------------------------------------------------------------


def test_ajouter_et_rechercher_des_membres(client_api, creer_utilisateur):
    admin = _admin_abonne(creer_utilisateur)
    cible = creer_utilisateur(
        role=Role.MEMBER, nom="Diallo", prenom="Fatou"
    )
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=3)

    client_api.force_login(admin)
    avant = client_api.get(
        f"{URL_TONTINES}/{tontine.pk}/membres-recherchables?q=diallo"
    )
    assert avant.status_code == 200
    resultats = avant.json()
    assert [element["id"] for element in resultats] == [str(cible.pk)]
    assert set(resultats[0]) == {
        "id",
        "nom",
        "prenom",
        "email",
        "telephone",
    }

    ajout = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(cible.pk)},
        format="json",
    )
    assert ajout.status_code == 201, ajout.content
    assert ajout.json() == {"message": "Membre ajouté avec succès."}

    apres = client_api.get(
        f"{URL_TONTINES}/{tontine.pk}/membres-recherchables?q=diallo"
    )
    assert apres.json() == []

    doublon = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(cible.pk)},
        format="json",
    )
    assert doublon.status_code == 409

    inconnu = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(uuid.uuid4())},
        format="json",
    )
    assert inconnu.status_code == 404


def test_ajouter_membre_refuse_tontine_demarree_ou_complete(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=2)
    second = creer_utilisateur(role=Role.MEMBER)
    troisieme = creer_utilisateur(role=Role.MEMBER)

    client_api.force_login(admin)
    assert client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(second.pk)},
        format="json",
    ).status_code == 201

    complete = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(troisieme.pk)},
        format="json",
    )
    assert complete.status_code == 400
    assert "complète" in complete.json()["message"]

    tontine.statut = TontineStatus.ACTIVE
    tontine.save(update_fields=["statut", "updated_at"])
    demarree = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/ajouter-membre",
        {"userId": str(troisieme.pk)},
        format="json",
    )
    assert demarree.status_code == 400
    assert "déjà démarré" in demarree.json()["message"]


def test_exclure_un_membre_met_a_jour_demande_audit_et_notification(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    membre = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=3)
    _ajouter_membre(tontine, membre, 2)
    demande = DemandeAdhesion.objects.create(
        tontine=tontine, user=membre
    )

    client_api.force_login(admin)
    createur = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/membres/{admin.pk}/exclure",
        {},
        format="json",
    )
    assert createur.status_code == 400
    assert "créateur" in createur.json()["message"]

    reponse = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/membres/{membre.pk}/exclure",
        {},
        format="json",
    )
    assert reponse.status_code == 201, reponse.content
    assert reponse.json() == {
        "message": (
            "Membre exclu. Remboursement à la clôture de la tontine."
        )
    }

    participation = TontineMember.objects.get(tontine=tontine, user=membre)
    assert participation.statut == MemberStatus.EXCLU

    demande.refresh_from_db()
    assert demande.statut == StatutDemandeAdhesion.REFUSEE
    assert demande.motif_refus == "Membre exclu par l’administrateur."
    assert demande.traitee_par_id == admin.pk

    audit = AuditLog.objects.get(action="MEMBRE_EXCLU")
    assert audit.cible == str(participation.pk)
    assert str(tontine.pk) in audit.details

    notification = Notification.objects.get(user=membre)
    assert notification.titre == "Exclusion d’une tontine"
    assert notification.type == TypeNotification.WARNING

    encore = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/membres/{membre.pk}/exclure",
        {},
        format="json",
    )
    assert encore.status_code == 409
    assert "déjà exclu" in encore.json()["message"]


def test_super_admin_peut_exclure_sans_etre_proprietaire(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    membre = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=3)
    _ajouter_membre(tontine, membre, 2)

    client_api.force_login(super_admin)
    reponse = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/membres/{membre.pk}/exclure",
        {},
        format="json",
    )
    assert reponse.status_code == 201, reponse.content


# --- Démarrage --------------------------------------------------------------


def test_demarrage_exige_le_nombre_de_membres(client_api, creer_utilisateur):
    admin = _admin_abonne(creer_utilisateur)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=2)

    client_api.force_login(admin)
    reponse = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/demarrer", {}, format="json"
    )
    assert reponse.status_code == 400
    assert reponse.json()["message"] == (
        "Il manque des membres : 1/2 inscrits."
    )
    tontine.refresh_from_db()
    assert tontine.statut == TontineStatus.EN_ATTENTE


@freeze_time("2026-01-07T14:37:00Z")
def test_demarrage_tire_au_sort_et_fixe_la_prochaine_echeance(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    second = creer_utilisateur(role=Role.MEMBER)
    troisieme = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(
        client_api, admin, nombreMaxMembres=3, jourCotisation="VENDREDI"
    )
    _ajouter_membre(tontine, second, 2)
    _ajouter_membre(tontine, troisieme, 3)

    client_api.force_login(admin)
    reponse = client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/demarrer", {}, format="json"
    )

    assert reponse.status_code == 201, reponse.content
    corps = reponse.json()
    assert corps["statut"] == TontineStatus.ACTIVE
    assert corps["cycleActuel"] == 1
    # 2026-01-07 est un mercredi : prochain vendredi = 2026-01-09, minuit UTC.
    assert corps["dateDebut"] == "2026-01-09T00:00:00Z"

    tontine.refresh_from_db()
    assert tontine.statut == TontineStatus.ACTIVE
    ordres = sorted(
        TontineMember.objects.filter(tontine=tontine).values_list(
            "ordre_passage", flat=True
        )
    )
    assert ordres == [1, 2, 3]

    audit = AuditLog.objects.get(action="TONTINE_DEMARRÉE")
    assert audit.cible == str(tontine.pk)
    assert "ordrePassageTireAuSort" in audit.details


def test_demarrage_reserve_au_proprietaire_ou_super_admin(
    client_api, creer_utilisateur
):
    admin = _admin_abonne(creer_utilisateur)
    autre_admin = _admin_abonne(creer_utilisateur)
    super_admin = creer_utilisateur(role=Role.SUPER_ADMIN)
    second = creer_utilisateur(role=Role.MEMBER)
    tontine = _creer_tontine_api(client_api, admin, nombreMaxMembres=2)
    _ajouter_membre(tontine, second, 2)

    client_api.force_login(autre_admin)
    assert client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/demarrer", {}, format="json"
    ).status_code == 403

    client_api.force_login(super_admin)
    assert client_api.post(
        f"{URL_TONTINES}/{tontine.pk}/demarrer", {}, format="json"
    ).status_code == 201


# --- Permissions ------------------------------------------------------------


def test_routes_protegees_par_session_et_role(client_api, creer_utilisateur):
    anonyme = client_api.get(URL_TONTINES)
    assert anonyme.status_code == 401
    assert anonyme.json()["statusCode"] == 401

    membre = creer_utilisateur(role=Role.MEMBER)
    client_api.force_login(membre)
    assert client_api.get(URL_MES_TONTINES).status_code == 403
    assert client_api.post(
        URL_TONTINES, _donnees_creation(), format="json"
    ).status_code == 403
    tontine = _creer_tontine_modele(
        creer_utilisateur(role=Role.ADMIN_TONTINE)
    )
    assert client_api.get(
        f"{URL_TONTINES}/{tontine.pk}/demandes"
    ).status_code == 403
    assert client_api.get(
        f"{URL_TONTINES}/{tontine.pk}/membres-recherchables"
    ).status_code == 403


def test_routes_inconnues_et_slash_final(client_api, creer_utilisateur):
    admin = _admin_abonne(creer_utilisateur)
    client_api.force_login(admin)

    assert client_api.get(f"{URL_TONTINES}/").status_code == 404
    assert client_api.get(f"{URL_TONTINES}/{uuid.uuid4()}").status_code == 404
    assert client_api.get(
        f"{URL_TONTINES}/demandes/{uuid.uuid4()}"
    ).status_code == 404


# --- Rattrapage du créateur-membre (migration Prisma équivalente) -----------


def test_rattrapage_createur_membre_complete_les_tontines_en_attente(
    creer_utilisateur,
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    en_attente = _creer_tontine_modele(createur, statut=TontineStatus.EN_ATTENTE)
    en_cours = _creer_tontine_modele(
        createur, statut=TontineStatus.ACTIVE, cycle_actuel=2
    )
    en_attente_cycle_2 = _creer_tontine_modele(
        createur, statut=TontineStatus.EN_ATTENTE, cycle_actuel=2
    )

    call_command("rattraper_createur_membre", verbosity=0)

    membre = TontineMember.objects.get(tontine=en_attente, user=createur)
    assert membre.statut == MemberStatus.ACTIF
    assert membre.a_deja_recu is False
    assert TontineMember.objects.filter(tontine=en_cours).count() == 0
    assert (
        TontineMember.objects.filter(tontine=en_attente_cycle_2).count() == 0
    )

    for tontine in (en_cours, en_attente_cycle_2):
        signalement = AuditLog.objects.get(
            action="RATTRAPAGE_CREATEUR_CYCLE_EN_COURS",
            cible=str(tontine.pk),
        )
        assert signalement.acteur_id == "systeme"
        assert str(tontine.pk) in signalement.details
        assert '"cycleActuel"' in signalement.details

    # Idempotence : second passage sans doublon ni nouveau signalement.
    call_command("rattraper_createur_membre", verbosity=0)

    assert TontineMember.objects.filter(tontine=en_attente).count() == 1
    assert (
        AuditLog.objects.filter(
            action="RATTRAPAGE_CREATEUR_CYCLE_EN_COURS",
            cible=str(en_cours.pk),
        ).count()
        == 1
    )


def test_rattrapage_createur_membre_attribue_un_rang_libre(creer_utilisateur):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    tontine = _creer_tontine_modele(createur)
    autre = creer_utilisateur()
    _ajouter_membre(tontine, autre, ordre=1)

    call_command("rattraper_createur_membre", verbosity=0)

    membre = TontineMember.objects.get(tontine=tontine, user=createur)
    assert membre.ordre_passage == 0
    rangs = set(
        TontineMember.objects.filter(tontine=tontine).values_list(
            "ordre_passage", flat=True
        )
    )
    assert rangs == {0, 1}
