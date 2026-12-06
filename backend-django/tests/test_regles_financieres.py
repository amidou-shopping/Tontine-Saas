"""Équivalent pytest de `backend/test/regles-financieres.spec.ts`.

Couvre la commission unitaire arrondie à l'entier inférieur, l'unicité des
paiements et de l'amende, la priorité de l'arriéré, le bénéficiaire du tour,
la réactivation, les rappels d'échéance et le remboursement des exclus.
"""

import secrets
from datetime import datetime, timedelta, timezone

import pytest
from freezegun import freeze_time
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import Role
from apps.core.api_errors import Conflit, RequeteInvalide
from apps.core.dates import demain_utc, prochain_jour
from apps.notifications.models import Notification
from apps.payments.models import (
    AmendeRetard,
    PaymentProvider,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from apps.payments.services import (
    analyser_etat,
    analyser_paiement,
    enregistrer_cotisation,
    verifier_echeances_et_relancer,
)
from apps.subscriptions.models import PlanAbonnement, Subscription
from apps.tontines.models import (
    JourSemaine,
    MemberStatus,
    Tontine,
    TontineFrequency,
    TontineMember,
    TontineStatus,
)
from apps.tontines.services import demarrer

pytestmark = pytest.mark.django_db


def _tontine(
    createur,
    utilisateurs,
    montant=10000,
    cycle=1,
    date_debut=None,
    ordres=None,
):
    tontine = Tontine.objects.create(
        nom=f"Tontine {secrets.token_hex(4)}",
        montant_cotisation=montant,
        frequence=TontineFrequency.HEBDOMADAIRE,
        jour_cotisation=JourSemaine.LUNDI,
        nombre_max_membres=len(utilisateurs),
        statut=TontineStatus.ACTIVE,
        date_debut=date_debut or datetime.now(timezone.utc) - timedelta(days=10),
        cycle_actuel=cycle,
        code_invitation=secrets.token_hex(4).upper(),
        createur=createur,
    )
    ordres = ordres or list(range(1, len(utilisateurs) + 1))
    membres = [
        TontineMember.objects.create(
            tontine=tontine, user=utilisateur, ordre_passage=ordre
        )
        for utilisateur, ordre in zip(utilisateurs, ordres)
    ]
    return tontine, membres


def _paiement_manuel(membre, cycle, montant=10000, commission=300):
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


def _montants(type_transaction, tontine, cycle=None):
    transactions = Transaction.objects.filter(tontine=tontine, type=type_transaction)
    if cycle is not None:
        transactions = transactions.filter(cycle_concerne=cycle)
    return list(transactions)


# --- Commission et versement -------------------------------------------------


def test_preleve_la_commission_arrondie_et_verse_une_seule_fois_la_cagnotte(
    creer_utilisateur,
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    b = creer_utilisateur()
    tontine, (membre_a, membre_b) = _tontine(createur, [a, b], montant=3333)

    enregistrer_cotisation(tontine.id, a.id, PaymentProvider.WAVE)
    enregistrer_cotisation(tontine.id, b.id, PaymentProvider.ORANGE_MONEY)

    commissions = _montants(TransactionType.COMMISSION, tontine)
    assert len(commissions) == 2
    assert all(t.montant_commission == 99 for t in commissions)

    versements = _montants(TransactionType.VERSEMENT_GAGNANT, tontine)
    assert len(versements) == 1
    assert versements[0].montant_net == 2 * (3333 - 99)
    assert versements[0].montant_commission == 0
    assert versements[0].user_id == a.id  # premier rang

    tontine.refresh_from_db()
    assert tontine.cycle_actuel == 2
    assert Notification.objects.filter(titre="Cagnotte reçue").count() == 1
    membre_a.refresh_from_db()
    assert membre_a.a_deja_recu is True


def test_refuse_un_second_paiement_du_meme_membre_sans_double_versement(
    creer_utilisateur,
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    b = creer_utilisateur()
    tontine, (_, _) = _tontine(createur, [a, b])

    enregistrer_cotisation(tontine.id, a.id, PaymentProvider.WAVE)
    with pytest.raises(Conflit, match="Cotisation déjà payée"):
        enregistrer_cotisation(tontine.id, a.id, PaymentProvider.WAVE)

    assert len(_montants(TransactionType.COTISATION, tontine)) == 1
    assert not _montants(TransactionType.VERSEMENT_GAGNANT, tontine)

    enregistrer_cotisation(tontine.id, b.id, PaymentProvider.WAVE)
    assert len(_montants(TransactionType.VERSEMENT_GAGNANT, tontine)) == 1


# --- Arriérés et amendes -----------------------------------------------------


def test_arriere_bloque_le_tour_courant_et_amende_est_unique(
    creer_utilisateur,
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    retardataire = creer_utilisateur()
    beneficiaire = creer_utilisateur()
    tontine, (membre_retard, membre_beneficiaire) = _tontine(
        createur,
        [retardataire, beneficiaire],
        cycle=2,
        date_debut=datetime.now(timezone.utc) - timedelta(days=20),
        ordres=[1, 2],
    )
    _paiement_manuel(membre_beneficiaire, 1)
    _paiement_manuel(membre_beneficiaire, 2)

    with pytest.raises(Conflit, match="Arriéré non réglé"):
        enregistrer_cotisation(tontine.id, retardataire.id, PaymentProvider.WAVE)
    with pytest.raises(Conflit, match="Arriéré non réglé"):
        enregistrer_cotisation(
            tontine.id, retardataire.id, PaymentProvider.WAVE, cycle_demande=2
        )

    enregistrer_cotisation(
        tontine.id, retardataire.id, PaymentProvider.WAVE, cycle_demande=1
    )

    amendes = list(AmendeRetard.objects.filter(tontine=tontine))
    assert len(amendes) == 1
    assert amendes[0].cycle_concerne == 1
    assert amendes[0].montant == 1000
    assert amendes[0].beneficiaire_id == beneficiaire.id

    transaction_amende = _montants(TransactionType.AMENDE_RETARD, tontine)
    assert len(transaction_amende) == 1
    assert transaction_amende[0].montant_commission == 0
    assert transaction_amende[0].cycle_concerne == 2  # tour courant

    membre_retard.refresh_from_db()
    assert membre_retard.statut == MemberStatus.EN_RETARD

    with pytest.raises(Exception):
        enregistrer_cotisation(
            tontine.id, retardataire.id, PaymentProvider.WAVE, cycle_demande=1
        )
    assert AmendeRetard.objects.filter(tontine=tontine).count() == 1

    enregistrer_cotisation(
        tontine.id, retardataire.id, PaymentProvider.WAVE, cycle_demande=2
    )
    versements = _montants(TransactionType.VERSEMENT_GAGNANT, tontine)
    assert len(versements) == 1
    assert versements[0].montant_net == 9700 + 9700 + 1000
    assert versements[0].user_id == beneficiaire.id
    membre_retard.refresh_from_db()
    assert membre_retard.statut == MemberStatus.ACTIF


def test_aucune_amende_pendant_le_delai_de_grace(creer_utilisateur):
    maintenant = datetime(2026, 1, 15, 8, tzinfo=timezone.utc)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    retardataire = creer_utilisateur()
    beneficiaire = creer_utilisateur()
    tontine, (_, membre_beneficiaire) = _tontine(
        createur,
        [retardataire, beneficiaire],
        cycle=2,
        date_debut=maintenant - timedelta(hours=23),
        ordres=[1, 2],
    )
    _paiement_manuel(membre_beneficiaire, 1)

    with freeze_time(maintenant):
        cible = analyser_paiement(tontine.id, retardataire.id, 1)
        assert cible.montant_amende == 0
        assert cible.montant_total == 10000
        enregistrer_cotisation(
            tontine.id, retardataire.id, PaymentProvider.WAVE, cycle_demande=1
        )

    assert AmendeRetard.objects.filter(tontine=tontine).count() == 0


def test_reactive_un_membre_en_retard_seulement_apres_regularisation(
    creer_utilisateur,
):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    b = creer_utilisateur()
    tontine, (_, membre_b) = _tontine(createur, [a, b])
    membre_b.statut = MemberStatus.EN_RETARD
    membre_b.save(update_fields=["statut"])

    enregistrer_cotisation(tontine.id, a.id, PaymentProvider.WAVE)
    membre_b.refresh_from_db()
    assert membre_b.statut == MemberStatus.EN_RETARD

    enregistrer_cotisation(tontine.id, b.id, PaymentProvider.WAVE)
    membre_b.refresh_from_db()
    assert membre_b.statut == MemberStatus.ACTIF


def test_toutes_les_cotisations_impayees_sont_analysees(creer_utilisateur):
    """Durcissement du contrat : même un impayé ancien est détecté."""
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    b = creer_utilisateur()
    tontine, _ = _tontine(
        createur,
        [a, b],
        cycle=3,
        date_debut=datetime.now(timezone.utc) - timedelta(days=30),
    )

    analyse = analyser_etat(tontine.id, a.id)
    assert analyse.cycles_impayes == (1, 2, 3)
    assert analyse.arriere is not None
    assert analyse.arriere.cycle == 1


def test_exclu_est_rembourse_une_seule_fois_a_la_cloture(creer_utilisateur):
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    exclu = creer_utilisateur()
    restant = creer_utilisateur()
    tontine, (membre_exclu, _) = _tontine(createur, [exclu, restant])
    _paiement_manuel(membre_exclu, 1)
    membre_exclu.statut = MemberStatus.EXCLU
    membre_exclu.save(update_fields=["statut"])

    with pytest.raises(PermissionDenied, match="exclu"):
        enregistrer_cotisation(tontine.id, exclu.id, PaymentProvider.WAVE)

    enregistrer_cotisation(tontine.id, restant.id, PaymentProvider.WAVE)

    remboursements = _montants(TransactionType.REMBOURSEMENT, tontine)
    assert len(remboursements) == 1
    assert remboursements[0].montant_net == 9700
    assert remboursements[0].montant_commission == 0
    assert remboursements[0].user_id == exclu.id
    assert remboursements[0].provider == PaymentProvider.VIREMENT

    versements = _montants(TransactionType.VERSEMENT_GAGNANT, tontine)
    assert versements[0].montant_net == 19400
    tontine.refresh_from_db()
    assert tontine.statut == TontineStatus.TERMINEE


# --- Démarrage et rappels d'échéance -----------------------------------------


def test_date_debut_au_prochain_jour_choisi_au_plus_tot_demain(creer_utilisateur):
    avant = datetime(2026, 1, 7, 14, 37, tzinfo=timezone.utc)
    admin = creer_utilisateur(role=Role.ADMIN_TONTINE)
    Subscription.objects.create(
        user=admin,
        plan=PlanAbonnement.GRATUIT,
        prix_mensuel=0,
        actif=True,
    )
    a = creer_utilisateur()
    b = creer_utilisateur()
    tontine, _ = _tontine(
        admin,
        [a, b],
        date_debut=None,
    )
    tontine.statut = TontineStatus.EN_ATTENTE
    tontine.jour_cotisation = JourSemaine.VENDREDI
    tontine.save(update_fields=["statut", "jour_cotisation"])

    with freeze_time(avant):
        demarrer(tontine.id, admin.id)

    tontine.refresh_from_db()
    assert tontine.statut == TontineStatus.ACTIVE
    assert tontine.date_debut == prochain_jour(demain_utc(avant), JourSemaine.VENDREDI)
    assert tontine.date_debut.weekday() == 4


def test_rappel_la_veille_une_seule_fois(creer_utilisateur):
    maintenant = datetime(2026, 6, 15, 8, tzinfo=timezone.utc)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    _tontine(
        createur,
        [a],
        date_debut=datetime(2026, 6, 16, tzinfo=timezone.utc),
    )

    verifier_echeances_et_relancer(maintenant)
    verifier_echeances_et_relancer(maintenant)

    assert Notification.objects.filter(titre="Cotisation demain").count() == 1


def test_rappel_le_jour_meme(creer_utilisateur):
    maintenant = datetime(2026, 6, 15, 8, tzinfo=timezone.utc)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    b = creer_utilisateur()
    _tontine(
        createur,
        [a, b],
        date_debut=datetime(2026, 6, 15, tzinfo=timezone.utc),
    )

    verifier_echeances_et_relancer(maintenant)

    assert Notification.objects.filter(titre="Cotisation aujourd’hui").count() == 2


def test_retard_marque_le_membre_et_previent_apres_le_delai_de_grace(
    creer_utilisateur,
):
    maintenant = datetime(2026, 6, 15, 8, tzinfo=timezone.utc)
    createur = creer_utilisateur(role=Role.ADMIN_TONTINE)
    a = creer_utilisateur()
    b = creer_utilisateur()
    _, membres = _tontine(
        createur,
        [a, b],
        date_debut=datetime(2026, 6, 12, tzinfo=timezone.utc),
    )

    verifier_echeances_et_relancer(maintenant)

    assert Notification.objects.filter(titre="Cotisation en retard").count() == 2
    for membre in membres:
        membre.refresh_from_db()
        assert membre.statut == MemberStatus.EN_RETARD
