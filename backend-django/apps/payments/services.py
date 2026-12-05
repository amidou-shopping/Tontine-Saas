"""Règles financières des tontines (phase 5).

Port de `TontinesService.enregistrerCotisation` (NestJS) avec les durcissements
du contrat : toutes les cotisations impayées sont considérées (la plus ancienne
d'abord), le montant est toujours relu en base et chaque écriture d'argent est
dans `transaction.atomic()` avec `select_for_update()` sur la tontine.

Les notifications sont envoyées après commit : une panne de notification ne
doit jamais annuler un mouvement d'argent.
"""

import os
import uuid
from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import Role, User
from apps.audit.services import journaliser
from apps.core.api_errors import Conflit, RequeteInvalide
from apps.core.dates import date_du_tour, demain_utc, minuit_utc
from apps.core.finances import (
    CalculArriere,
    ParametresFinanciers,
    calculer_arriere,
    est_apres_delai_grace,
)
from apps.core.money import calculer_commission_cotisation
from apps.core.models import ParametresPlateforme
from apps.notifications.models import Notification, TypeNotification
from apps.notifications.services import creer_notification
from apps.payments.models import (
    AmendeRetard,
    PaymentProvider,
    PendingPayment,
    PendingPaymentStatut,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from apps.payments.providers import obtenir_provider
from apps.payments.signature import timestamp_ancien, trouver_signature_header
from apps.subscriptions.models import PlanAbonnement, Subscription
from apps.tontines.models import MemberStatus, Tontine, TontineMember, TontineStatus

PROVIDERS_ACTIFS = (
    PaymentProvider.WAVE,
    PaymentProvider.ORANGE_MONEY,
    PaymentProvider.PAYTECH,
    PaymentProvider.PAYDUNYA,
)


@dataclass(frozen=True)
class AnalysePaiement:
    tontine: Tontine
    membre: TontineMember
    parametres: ParametresFinanciers
    montant_cotisation: int
    cycle_courant_paye: bool
    arriere: CalculArriere | None
    cycles_impayes: tuple[int, ...]


@dataclass(frozen=True)
class CycleCible:
    cycle: int
    montant_cotisation: int
    montant_amende: int
    montant_total: int
    arriere: CalculArriere | None


def _entier_env(nom: str, minimum: int, maximum: int | None = None) -> int | None:
    """Lit une surcharge entière documentée dans `.env.example`."""
    brut = os.environ.get(nom)
    if brut is None or not brut.strip():
        return None
    try:
        valeur = int(brut)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{nom} doit être un entier supérieur ou égal à {minimum}.") from exc
    if valeur < minimum or (maximum is not None and valeur > maximum):
        borne = f"inférieur ou égal à {maximum}" if maximum is not None else ""
        raise ValueError(
            f"{nom} doit être un entier supérieur ou égal à {minimum}"
            + (f" et {borne}" if borne else "")
            + "."
        )
    return valeur


def lire_parametres_financiers(
    parametres: ParametresPlateforme | None = None,
) -> ParametresFinanciers:
    """Singleton en base + surcharges d'environnement (points de base)."""
    parametres = parametres or ParametresPlateforme.charger()

    commission_bp = _entier_env(
        "TAUX_COMMISSION_POINTS_BASE", 0, 2000
    )
    if commission_bp is None:
        commission_bp = parametres.taux_commission_points_base
    amende_bp = _entier_env("TAUX_AMENDE_POINTS_BASE", 0, 2000)
    if amende_bp is None:
        amende_bp = parametres.taux_amende_points_base
    delai = _entier_env("DELAI_GRACE_HEURES", 0)
    if delai is None:
        delai = parametres.delai_grace_heures

    if commission_bp > 2000 or amende_bp > 2000:
        raise ValueError("Taux financier invalide (20 % maximum).")

    return ParametresFinanciers(
        taux_commission=Decimal(commission_bp) / Decimal(10000),
        taux_amende=Decimal(amende_bp) / Decimal(10000),
        delai_grace_heures=delai,
    )


def lire_frais_passage_admin(
    parametres: ParametresPlateforme | None = None,
) -> int:
    """Frais uniques MEMBER -> ADMIN_TONTINE (entiers FCFA)."""
    parametres = parametres or ParametresPlateforme.charger()
    surcharge = _entier_env("FRAIS_PASSAGE_ADMIN", 1)
    return surcharge if surcharge is not None else parametres.frais_passage_admin_fcfa


def _obtenir_tontine(tontine_id) -> Tontine | None:
    try:
        return Tontine.objects.filter(pk=tontine_id).first()
    except (ValidationError, ValueError, TypeError):
        return None


def _obtenir_membre(tontine_id, user_id) -> TontineMember | None:
    try:
        return TontineMember.objects.filter(
            tontine_id=tontine_id, user_id=user_id
        ).first()
    except (ValidationError, ValueError, TypeError):
        return None


def _verifier_etat(tontine: Tontine | None, membre: TontineMember | None) -> None:
    if tontine is None:
        raise NotFound("Tontine introuvable.")
    if tontine.statut != TontineStatus.ACTIVE:
        raise RequeteInvalide("Cette tontine n'est pas active.")
    if membre is None:
        raise NotFound("Vous n'êtes pas membre de cette tontine.")
    if membre.statut == MemberStatus.EXCLU:
        raise PermissionDenied(
            "Vous avez été exclu de cette tontine. Le montant réglé vous sera "
            "remboursé à la clôture."
        )


def _est_paye(membre: TontineMember, cycle: int) -> bool:
    return Transaction.objects.filter(
        tontine_member=membre,
        type=TransactionType.COTISATION,
        cycle_concerne=cycle,
        statut=TransactionStatus.REUSSIE,
    ).exists()


def _analyser_etat(
    tontine: Tontine,
    membre: TontineMember,
    maintenant=None,
) -> AnalysePaiement:
    """Calcule l'état de paiement à partir des objets (déjà verrouillés)."""
    maintenant = maintenant or timezone.now()
    parametres = lire_parametres_financiers()
    montant_cotisation = int(tontine.montant_cotisation)
    date_debut = tontine.date_debut or tontine.created_at

    cycles_impayes = tuple(
        cycle
        for cycle in range(1, tontine.cycle_actuel + 1)
        if not _est_paye(membre, cycle)
    )
    cycle_courant_paye = _est_paye(membre, tontine.cycle_actuel)

    # Un arriéré est une cotisation IMPAYÉE d'un tour antérieur au tour courant.
    # Le tour courant impayé reste un paiement normal (pas une pénalité).
    arriere = None
    anterieurs = [cycle for cycle in cycles_impayes if cycle < tontine.cycle_actuel]
    if anterieurs:
        arriere = calculer_arriere(
            parametres,
            date_debut,
            anterieurs[0],
            montant_cotisation,
            maintenant,
        )

    return AnalysePaiement(
        tontine=tontine,
        membre=membre,
        parametres=parametres,
        montant_cotisation=montant_cotisation,
        cycle_courant_paye=cycle_courant_paye,
        arriere=arriere,
        cycles_impayes=cycles_impayes,
    )


def analyser_etat(tontine_id, user_id) -> AnalysePaiement:
    """Analyse en lecture seule (utile au frontend et aux tests)."""
    tontine = _obtenir_tontine(tontine_id)
    membre = _obtenir_membre(tontine_id, user_id)
    _verifier_etat(tontine, membre)
    return _analyser_etat(tontine, membre)


def analyser_etat_membre(
    tontine: Tontine, membre: TontineMember, maintenant=None
) -> AnalysePaiement:
    """Analyse d'un couple tontine/membre déjà chargés (lecture seule).

    Utilisée par le dashboard membre : elle n'exige pas que la tontine soit
    active, ce qui permet de calculer un arriéré sans effet de bord.
    """
    return _analyser_etat(tontine, membre, maintenant)


def choisir_cycle_cible(
    analyse: AnalysePaiement, cycle_demande: int | None = None
) -> CycleCible:
    """ applique la priorité de l'arriéré, puis valide le tour demandé."""
    tontine = analyse.tontine
    if analyse.arriere:
        arriere = analyse.arriere
        if cycle_demande != arriere.cycle:
            raise Conflit(
                f"Arriéré non réglé : tour {arriere.cycle}, "
                f"{arriere.montant_total} FCFA "
                f"(dont {arriere.amende} FCFA d'amende). "
                f"Réglez d'abord cet arriéré avant de payer le tour "
                f"{tontine.cycle_actuel}."
            )
        return CycleCible(
            cycle=arriere.cycle,
            montant_cotisation=arriere.cotisation_due,
            montant_amende=arriere.amende,
            montant_total=arriere.montant_total,
            arriere=arriere,
        )

    if cycle_demande is not None and cycle_demande != tontine.cycle_actuel:
        raise RequeteInvalide(
            f"Le tour {cycle_demande} n'est pas à régler "
            f"(tour en cours : {tontine.cycle_actuel})."
        )
    if analyse.cycle_courant_paye:
        raise Conflit("Cotisation déjà payée pour ce cycle.")

    return CycleCible(
        cycle=tontine.cycle_actuel,
        montant_cotisation=analyse.montant_cotisation,
        montant_amende=0,
        montant_total=analyse.montant_cotisation,
        arriere=None,
    )


def analyser_paiement(
    tontine_id, user_id, cycle_demande: int | None = None
) -> CycleCible:
    """Analyse complète d'un paiement : état + cycle cible."""
    return choisir_cycle_cible(analyser_etat(tontine_id, user_id), cycle_demande)


def beneficiaire_du_tour(
    participants: list[TontineMember], cycle: int
) -> TontineMember | None:
    """Rang exact, sinon premier rang supérieur, sinon premier rang disponible."""
    for membre in participants:
        if membre.ordre_passage == cycle:
            return membre
    for membre in participants:
        if membre.ordre_passage > cycle:
            return membre
    return participants[0] if participants else None


def _participants(tontine: Tontine) -> list[TontineMember]:
    return list(
        TontineMember.objects.filter(tontine=tontine)
        .exclude(statut=MemberStatus.EXCLU)
        .select_related("user")
        .order_by("ordre_passage")
    )


def _creer_transaction(
    *,
    type_transaction,
    montant_brut: int,
    montant_net: int,
    user,
    montant_commission: int = 0,
    statut=TransactionStatus.REUSSIE,
    provider=None,
    reference_externe=None,
    beneficiaire=None,
    tontine=None,
    tontine_member=None,
    cycle_concerne: int | None = None,
) -> Transaction:
    return Transaction.objects.create(
        type=type_transaction,
        statut=statut,
        provider=provider,
        reference_externe=reference_externe,
        montant_brut=montant_brut,
        montant_commission=montant_commission,
        montant_net=montant_net,
        user=user,
        beneficiaire=beneficiaire,
        tontine=tontine,
        tontine_member=tontine_member,
        cycle_concerne=cycle_concerne,
    )


def _rembourser_membres_exclus(
    tontine: Tontine, maintenant
) -> list[dict]:
    """Rembourse une seule fois chaque membre exclu, à la clôture."""
    evenements: list[dict] = []
    membres_exclus = TontineMember.objects.filter(
        tontine=tontine, statut=MemberStatus.EXCLU
    ).select_related("user")
    for membre in membres_exclus:
        deja = Transaction.objects.filter(
            tontine=tontine,
            tontine_member=membre,
            type=TransactionType.REMBOURSEMENT,
            statut=TransactionStatus.REUSSIE,
        ).exists()
        if deja:
            continue
        total = (
            Transaction.objects.filter(
                tontine=tontine,
                tontine_member=membre,
                type__in=(
                    TransactionType.COTISATION,
                    TransactionType.AMENDE_RETARD,
                ),
                statut=TransactionStatus.REUSSIE,
            ).aggregate(total=Sum("montant_net"))["total"]
            or 0
        )
        montant = int(total)
        if montant <= 0:
            continue
        _creer_transaction(
            type_transaction=TransactionType.REMBOURSEMENT,
            montant_brut=montant,
            montant_net=montant,
            user=membre.user,
            provider=PaymentProvider.VIREMENT,
            tontine=tontine,
            tontine_member=membre,
        )
        evenements.append(
            {
                "user_id": membre.user_id,
                "montant": montant,
                "nom_tontine": tontine.nom,
            }
        )
    return evenements


def _verifier_et_cloturer_cycle(
    tontine: Tontine, maintenant, participants: list[TontineMember]
) -> dict | None:
    """Clôt le cycle si tous les participants ont payé ; sinon `None`."""
    if tontine.statut != TontineStatus.ACTIVE or not participants:
        return None
    cycle = tontine.cycle_actuel
    if Transaction.objects.filter(
        tontine=tontine,
        type=TransactionType.VERSEMENT_GAGNANT,
        cycle_concerne=cycle,
    ).exists():
        return None

    payeurs = Transaction.objects.filter(
        tontine=tontine,
        type=TransactionType.COTISATION,
        statut=TransactionStatus.REUSSIE,
        cycle_concerne=cycle,
        tontine_member__in=participants,
    ).count()
    if payeurs < len(participants):
        return None

    beneficiaire = beneficiaire_du_tour(participants, cycle)
    if beneficiaire is None:
        return None

    montant_a_verser = int(
        Transaction.objects.filter(
            tontine=tontine,
            type__in=(
                TransactionType.COTISATION,
                TransactionType.AMENDE_RETARD,
            ),
            statut=TransactionStatus.REUSSIE,
            cycle_concerne=cycle,
        ).aggregate(total=Sum("montant_net"))["total"]
        or 0
    )

    _creer_transaction(
        type_transaction=TransactionType.VERSEMENT_GAGNANT,
        montant_brut=montant_a_verser,
        montant_net=montant_a_verser,
        user=beneficiaire.user,
        tontine=tontine,
        tontine_member=beneficiaire,
        cycle_concerne=cycle,
    )
    beneficiaire.a_deja_recu = True
    beneficiaire.date_reception = maintenant
    beneficiaire.save(update_fields=["a_deja_recu", "date_reception"])

    remboursements: list[dict] = []
    if cycle >= len(participants):
        tontine.statut = TontineStatus.TERMINEE
        remboursements = _rembourser_membres_exclus(tontine, maintenant)
    else:
        tontine.cycle_actuel = cycle + 1
    tontine.save(update_fields=["statut", "cycle_actuel", "updated_at"])

    return {
        "beneficiaire_user_id": beneficiaire.user_id,
        "montant": montant_a_verser,
        "cycle": cycle,
        "nom_tontine": tontine.nom,
        "remboursements": remboursements,
    }


def _notifier_evenements(evenement_amende, evenement_cloture) -> None:
    if evenement_amende:
        creer_notification(
            evenement_amende["beneficiaire_user_id"],
            "Amende de retard perçue",
            f"Une amende de {evenement_amende['montant']} FCFA dans "
            f"« {evenement_amende['nom_tontine']} » "
            f"(tour {evenement_amende['cycle']}) vous a été versée.",
            TypeNotification.INFO,
        )
    if evenement_cloture:
        creer_notification(
            evenement_cloture["beneficiaire_user_id"],
            "Cagnotte reçue",
            f"Votre tour est arrivé dans « {evenement_cloture['nom_tontine']} » "
            f"(cycle {evenement_cloture['cycle']}) : "
            f"{evenement_cloture['montant']} FCFA vous ont été versés.",
            TypeNotification.SUCCESS,
        )
        for remboursement in evenement_cloture["remboursements"]:
            creer_notification(
                remboursement["user_id"],
                "Remboursement de tontine",
                f"Votre exclusion de « {remboursement['nom_tontine']} » "
                f"entraîne le remboursement de {remboursement['montant']} FCFA.",
                TypeNotification.INFO,
            )


def enregistrer_cotisation(
    tontine_id,
    user_id,
    provider,
    reference_externe: str | None = None,
    pending_payment_id=None,
    cycle_demande: int | None = None,
) -> Transaction:
    """Finalise atomiquement une cotisation et ses effets financiers."""
    maintenant = timezone.now()
    evenement_amende: dict | None = None
    evenement_cloture: dict | None = None

    with transaction.atomic():
        # L'ordre des verrous est toujours tontine puis membre.
        tontine = (
            Tontine.objects.select_for_update().filter(pk=tontine_id).first()
        )
        membre = (
            TontineMember.objects.select_for_update()
            .filter(tontine_id=tontine_id, user_id=user_id)
            .select_related("user")
            .first()
        )
        _verifier_etat(tontine, membre)
        analyse = _analyser_etat(tontine, membre, maintenant)
        cible = choisir_cycle_cible(analyse, cycle_demande)

        resultat_commission = calculer_commission_cotisation(
            cible.montant_cotisation, analyse.parametres.taux_commission
        )
        participants = _participants(tontine)

        if cible.arriere and cible.montant_amende > 0:
            beneficiaire = beneficiaire_du_tour(participants, tontine.cycle_actuel)
            if beneficiaire is None:
                raise RequeteInvalide("Bénéficiaire du tour introuvable.")
            deja_amende = AmendeRetard.objects.filter(
                tontine_member=membre, cycle_concerne=cible.arriere.cycle
            ).exists()
            if not deja_amende:
                transaction_amende = _creer_transaction(
                    type_transaction=TransactionType.AMENDE_RETARD,
                    montant_brut=cible.montant_amende,
                    montant_net=cible.montant_amende,
                    user=membre.user,
                    beneficiaire=beneficiaire.user,
                    tontine=tontine,
                    tontine_member=membre,
                    # L'amende est payable au bénéficiaire du tour EN COURS.
                    cycle_concerne=tontine.cycle_actuel,
                )
                AmendeRetard.objects.create(
                    tontine=tontine,
                    tontine_member=membre,
                    # L'amende est due au titre du tour IMPAYÉ.
                    cycle_concerne=cible.arriere.cycle,
                    montant=cible.montant_amende,
                    beneficiaire=beneficiaire.user,
                    transaction=transaction_amende,
                )
                if membre.statut != MemberStatus.EN_RETARD:
                    membre.statut = MemberStatus.EN_RETARD
                    membre.save(update_fields=["statut"])
                evenement_amende = {
                    "beneficiaire_user_id": beneficiaire.user_id,
                    "montant": cible.montant_amende,
                    "cycle": tontine.cycle_actuel,
                    "nom_tontine": tontine.nom,
                }

        cotisation_creee = _creer_transaction(
            type_transaction=TransactionType.COTISATION,
            montant_brut=cible.montant_cotisation,
            montant_commission=resultat_commission.montant_commission,
            montant_net=resultat_commission.montant_net,
            user=membre.user,
            provider=provider,
            reference_externe=reference_externe,
            tontine=tontine,
            tontine_member=membre,
            cycle_concerne=cible.cycle,
        )
        _creer_transaction(
            type_transaction=TransactionType.COMMISSION,
            montant_brut=resultat_commission.montant_commission,
            montant_commission=resultat_commission.montant_commission,
            montant_net=0,
            user=membre.user,
            tontine=tontine,
            tontine_member=membre,
            cycle_concerne=cible.cycle,
        )

        if membre.statut == MemberStatus.EN_RETARD and not cible.arriere:
            membre.statut = MemberStatus.ACTIF
            membre.save(update_fields=["statut"])

        if pending_payment_id:
            pending = PendingPayment.objects.select_for_update().filter(
                pk=pending_payment_id
            ).first()
            if pending:
                pending.statut = PendingPaymentStatut.REUSSIE
                pending.webhook_recu = True
                pending.date_webhook = maintenant
                champs = ["statut", "webhook_recu", "date_webhook", "updated_at"]
                if reference_externe:
                    pending.reference_externe = reference_externe
                    champs.append("reference_externe")
                pending.save(update_fields=champs)

        evenement_cloture = _verifier_et_cloturer_cycle(
            tontine, maintenant, participants
        )

    _notifier_evenements(evenement_amende, evenement_cloture)
    return cotisation_creee


def payer_cotisation_simule(
    tontine_id,
    user_id,
    provider,
    cycle_demande: int | None = None,
    reference_externe: str | None = None,
):
    """Simulation : finalisation immédiate ; en live : création d'un pending."""
    provider = str(provider).upper()
    if settings.PAYMENTS_MODE == "simulation":
        if provider not in PROVIDERS_ACTIFS:
            raise RequeteInvalide(f'Provider de paiement "{provider}" non supporté.')
        return enregistrer_cotisation(
            tontine_id,
            user_id,
            provider,
            reference_externe=reference_externe,
            cycle_demande=cycle_demande,
        )

    if provider not in PROVIDERS_ACTIFS:
        raise RequeteInvalide(f'Provider de paiement "{provider}" non supporté.')
    tontine = _obtenir_tontine(tontine_id)
    membre = _obtenir_membre(tontine_id, user_id)
    _verifier_etat(tontine, membre)
    cible = choisir_cycle_cible(_analyser_etat(tontine, membre), cycle_demande)
    reference_interne = f"{tontine_id}:{user_id}:{cible.cycle}:{uuid.uuid4()}"
    reference_externe = reference_externe or f"{provider.lower()}_sim_{uuid.uuid4()}"
    with transaction.atomic():
        PendingPayment.objects.create(
            type=TransactionType.COTISATION,
            tontine=tontine,
            user=membre.user,
            tontine_member=membre,
            provider=provider,
            reference_interne=reference_interne,
            reference_externe=reference_externe,
            montant_brut=cible.montant_total,
            cycle_concerne=cible.cycle,
        )
    return {
        "statut": "EN_ATTENTE",
        "referenceInterne": reference_interne,
        "referenceExterne": reference_externe,
        "montant": cible.montant_total,
        "cycle": cible.cycle,
        "message": "Paiement initié. Confirmation requise par le provider.",
    }


# ---------------------------------------------------------------------------
# Passage MEMBER -> ADMIN_TONTINE (phase 6)
# ---------------------------------------------------------------------------


def initier_passage_admin(user_id, provider, telephone: str | None = None) -> dict:
    """Crée un paiement en attente sans jamais modifier le rôle avant confirmation."""
    provider = obtenir_provider(provider)

    with transaction.atomic():
        utilisateur = User.objects.select_for_update().filter(pk=user_id).first()
        if utilisateur is None:
            raise NotFound("Utilisateur introuvable.")
        if utilisateur.role != Role.MEMBER:
            raise Conflit("Vous êtes déjà administrateur de tontine.")
        if not utilisateur.is_verified:
            raise PermissionDenied(
                "Votre numéro de téléphone doit être vérifié avant de devenir administrateur."
            )
        if (
            Transaction.objects.filter(
                user=utilisateur,
                type=TransactionType.PASSAGE_ADMIN,
                statut=TransactionStatus.REUSSIE,
            ).exists()
        ):
            raise Conflit("Le passage Admin a déjà été payé.")
        if (
            PendingPayment.objects.filter(
                user=utilisateur,
                type=TransactionType.PASSAGE_ADMIN,
                statut=PendingPaymentStatut.EN_ATTENTE,
            ).exists()
        ):
            raise Conflit(
                "Un paiement de passage Admin est déjà en cours. "
                "Confirmez-le avant d’en initier un autre."
            )

        montant = lire_frais_passage_admin()
        reference_interne = f"passage-admin:{utilisateur.pk}:{uuid.uuid4()}"
        initiation = provider.initier_paiement(
            montant, telephone or utilisateur.telephone, reference_interne
        )
        PendingPayment.objects.create(
            type=TransactionType.PASSAGE_ADMIN,
            user=utilisateur,
            provider=provider.nom,
            reference_interne=reference_interne,
            reference_externe=initiation.reference_externe,
            montant_brut=montant,
        )

    return {
        "message": "Paiement initié. Le rôle sera modifié après confirmation du paiement.",
        "statut": "EN_ATTENTE",
        "referenceInterne": reference_interne,
        "referenceExterne": initiation.reference_externe,
        "montant": montant,
        "provider": provider.nom,
    }


def _confirmer_passage_admin(
    user_id, reference_interne: str, reference_externe: str | None = None
) -> dict:
    """Cœur atomique et idempotent de la confirmation (sans journal d'audit)."""
    with transaction.atomic():
        utilisateur = User.objects.select_for_update().filter(pk=user_id).first()
        if utilisateur is None:
            raise NotFound("Utilisateur introuvable.")

        pending = (
            PendingPayment.objects.select_for_update()
            .filter(reference_interne=reference_interne)
            .first()
        )
        if (
            pending is None
            or pending.user_id != utilisateur.pk
            or pending.type != TransactionType.PASSAGE_ADMIN
        ):
            raise NotFound("Paiement de passage Admin introuvable.")

        if pending.statut == PendingPaymentStatut.REUSSIE:
            paye = Transaction.objects.filter(
                user=utilisateur,
                type=TransactionType.PASSAGE_ADMIN,
                statut=TransactionStatus.REUSSIE,
            ).first()
            return {
                "deja_confirme": True,
                "utilisateur_id": utilisateur.pk,
                "role": Role.ADMIN_TONTINE,
                "montant": pending.montant_brut,
                "provider": pending.provider,
                "reference_interne": pending.reference_interne,
                "transaction_id": paye.pk if paye else None,
            }

        if pending.statut != PendingPaymentStatut.EN_ATTENTE:
            raise Conflit("Ce paiement de passage Admin n’est plus en attente.")
        if utilisateur.role != Role.MEMBER:
            raise Conflit("Vous êtes déjà administrateur de tontine.")
        if not utilisateur.is_verified:
            raise PermissionDenied(
                "Votre numéro de téléphone doit être vérifié avant de devenir administrateur."
            )
        if (
            Transaction.objects.filter(
                user=utilisateur,
                type=TransactionType.PASSAGE_ADMIN,
                statut=TransactionStatus.REUSSIE,
            ).exists()
        ):
            raise Conflit("Le passage Admin a déjà été payé.")

        montant = pending.montant_brut
        transaction_creee = _creer_transaction(
            type_transaction=TransactionType.PASSAGE_ADMIN,
            montant_brut=montant,
            montant_net=montant,
            user=utilisateur,
            provider=pending.provider,
            reference_externe=reference_externe or pending.reference_externe,
        )
        pending.statut = PendingPaymentStatut.REUSSIE
        pending.webhook_recu = True
        pending.date_webhook = timezone.now()
        champs = ["statut", "webhook_recu", "date_webhook", "updated_at"]
        if reference_externe:
            pending.reference_externe = reference_externe
            champs.append("reference_externe")
        pending.save(update_fields=champs)

        utilisateur.role = Role.ADMIN_TONTINE
        utilisateur.save(update_fields=["role"])
        abonnement, _ = Subscription.objects.get_or_create(
            user=utilisateur,
            defaults={
                "plan": PlanAbonnement.GRATUIT,
                "prix_mensuel": 0,
                "actif": True,
            },
        )
        if not abonnement.actif:
            abonnement.actif = True
            abonnement.save(update_fields=["actif"])

        return {
            "deja_confirme": False,
            "utilisateur_id": utilisateur.pk,
            "role": Role.ADMIN_TONTINE,
            "montant": montant,
            "provider": pending.provider,
            "reference_interne": pending.reference_interne,
            "transaction_id": transaction_creee.pk,
        }


def confirmer_passage_admin(
    user_id, reference_interne: str, reference_externe: str | None = None
) -> dict:
    """Confirmation publique : journalise une seule fois, après commit."""
    resultat = _confirmer_passage_admin(user_id, reference_interne, reference_externe)
    if not resultat["deja_confirme"]:
        journaliser(
            "PASSAGE_ADMIN_PAYE",
            str(resultat["utilisateur_id"]),
            str(resultat["utilisateur_id"]),
            {
                "montant": resultat["montant"],
                "provider": resultat["provider"],
                "referenceInterne": resultat["reference_interne"],
                "transactionId": str(resultat["transaction_id"]),
            },
        )
    return {
        "message": (
            "Passage Admin déjà confirmé : aucun nouveau paiement n’a été effectué."
            if resultat["deja_confirme"]
            else "Paiement confirmé : vous êtes désormais administrateur de tontine."
        ),
        "role": resultat["role"],
        "montant": resultat["montant"],
    }


# ---------------------------------------------------------------------------
# Webhooks providers (phase 6)
# ---------------------------------------------------------------------------

STATUTS_WEBHOOK_REUSSIS = {"SUCCESS", "success", "REUSSIE", "PAID", "paid"}
WEBHOOK_NONCE_TIMEOUT = 5 * 60


def _marquer_webhook_echoue(pending: PendingPayment) -> None:
    pending.statut = PendingPaymentStatut.ECHOUEE
    pending.webhook_recu = True
    pending.date_webhook = timezone.now()
    pending.save(update_fields=["statut", "webhook_recu", "date_webhook", "updated_at"])


def traiter_webhook(provider, raw_body: str, headers, payload) -> dict:
    """Valide la signature puis applique exactement le même traitement qu'en simulation."""
    provider = obtenir_provider(provider)
    signature = trouver_signature_header(headers)
    if not provider.verifier_signature(raw_body, signature, payload):
        raise RequeteInvalide("Signature de webhook invalide.")

    donnees = payload if isinstance(payload, dict) else {}
    horodatage = donnees.get("timestamp", donnees.get("date"))
    if horodatage is not None and timestamp_ancien(horodatage):
        raise RequeteInvalide("Webhook trop ancien (rejeu probable).")

    nonce = donnees.get("nonce", donnees.get("event_id", donnees.get("id")))
    if nonce:
        cle = f"webhook:nonce:{provider.nom}:{nonce}"
        if not cache.add(cle, "1", timeout=WEBHOOK_NONCE_TIMEOUT):
            return {"received": True, "message": "Webhook déjà reçu (nonce)."}

    reference = donnees.get(
        "reference",
        donnees.get(
            "reference_interne",
            donnees.get("client_reference", donnees.get("ref_command")),
        ),
    )
    if not reference:
        raise RequeteInvalide("Référence interne manquante dans le payload.")

    evenement_admin: dict | None = None
    with transaction.atomic():
        pending = (
            PendingPayment.objects.select_for_update()
            .filter(reference_interne=str(reference))
            .first()
        )
        if pending is None:
            raise RequeteInvalide("Paiement en attente introuvable pour cette référence.")
        if pending.webhook_recu or pending.statut == PendingPaymentStatut.REUSSIE:
            return {"received": True, "message": "Webhook déjà traité."}
        if pending.provider != provider.nom:
            raise RequeteInvalide(
                "Le provider du webhook ne correspond pas au paiement en attente."
            )

        reussi = donnees.get("statut", donnees.get("status", donnees.get("state"))) in STATUTS_WEBHOOK_REUSSIS
        reference_externe = (
            donnees.get("transaction_id") or pending.reference_externe or None
        )

        if pending.type == TransactionType.PASSAGE_ADMIN:
            if not reussi:
                _marquer_webhook_echoue(pending)
                return {"received": True, "statut": "ECHOUEE"}
            evenement_admin = _confirmer_passage_admin(
                pending.user_id, pending.reference_interne, reference_externe
            )
            type_paiement = TransactionType.PASSAGE_ADMIN
        else:
            if not reussi:
                _marquer_webhook_echoue(pending)
                return {"received": True, "statut": "ECHOUEE"}
            if not pending.tontine_id or not pending.tontine_member_id:
                raise RequeteInvalide(
                    "Paiement de cotisation incomplet (tontine ou membre manquant)."
                )
            enregistrer_cotisation(
                pending.tontine_id,
                pending.user_id,
                pending.provider,
                reference_externe=reference_externe,
                pending_payment_id=pending.pk,
                cycle_demande=pending.cycle_concerne,
            )
            type_paiement = TransactionType.COTISATION

    if evenement_admin is not None and not evenement_admin["deja_confirme"]:
        journaliser(
            "PASSAGE_ADMIN_PAYE",
            str(evenement_admin["utilisateur_id"]),
            str(evenement_admin["utilisateur_id"]),
            {
                "montant": evenement_admin["montant"],
                "provider": evenement_admin["provider"],
                "referenceInterne": evenement_admin["reference_interne"],
                "transactionId": str(evenement_admin["transaction_id"]),
            },
        )

    return {"received": True, "statut": "REUSSIE", "type": type_paiement}


def _envoyer_rappel(user_id, nom_tontine: str, cycle: int, moment: str) -> None:
    """Rappel idempotent (une seule notification par tour et par moment)."""
    contenus = {
        "veille": (
            "Cotisation demain",
            f"Rappel : votre cotisation pour « {nom_tontine} » "
            f"(tour {cycle}) est due demain.",
            TypeNotification.INFO,
        ),
        "jour": (
            "Cotisation aujourd’hui",
            f"Votre cotisation pour « {nom_tontine} » "
            f"(tour {cycle}) est due aujourd’hui.",
            TypeNotification.INFO,
        ),
        "retard": (
            "Cotisation en retard",
            f"Votre cotisation pour « {nom_tontine} » (tour {cycle}) est en "
            "attente. Merci de régulariser votre situation.",
            TypeNotification.WARNING,
        ),
    }
    titre, message, type_notification = contenus[moment]
    if Notification.objects.filter(
        user_id=user_id, titre=titre, message=message
    ).exists():
        return
    creer_notification(user_id, titre, message, type_notification)


def verifier_echeances_et_relancer(maintenant=None) -> int:
    """Rappels quotidiens : veille, jour même et retard après grâce.

    Port de `NotificationsService.verifierEcheancesEtRelancer`. Le cron (phase 7)
    appellera cette fonction ; les tests peuvent injecter `maintenant`.
    """
    maintenant = maintenant or timezone.now()
    parametres = lire_parametres_financiers()
    aujourd_hui = minuit_utc(maintenant)
    demain = demain_utc(maintenant)
    tontines = Tontine.objects.filter(statut=TontineStatus.ACTIVE).prefetch_related(
        Prefetch(
            "membres",
            queryset=TontineMember.objects.filter(
                statut__in=(MemberStatus.ACTIF, MemberStatus.EN_RETARD)
            ).select_related("user"),
        )
    )

    rappels = 0
    with transaction.atomic():
        for tontine in tontines:
            echeance = date_du_tour(
                tontine.date_debut or tontine.created_at, tontine.cycle_actuel
            )
            jour_echeance = minuit_utc(echeance)
            est_veille = jour_echeance == demain
            est_jour_meme = jour_echeance == aujourd_hui
            for membre in tontine.membres.all():
                if _est_paye(membre, tontine.cycle_actuel):
                    continue
                if est_veille:
                    _envoyer_rappel(
                        membre.user_id, tontine.nom, tontine.cycle_actuel, "veille"
                    )
                    rappels += 1
                if est_jour_meme:
                    _envoyer_rappel(
                        membre.user_id, tontine.nom, tontine.cycle_actuel, "jour"
                    )
                    rappels += 1
                if (
                    est_apres_delai_grace(
                        echeance, maintenant, parametres.delai_grace_heures
                    )
                    and membre.statut != MemberStatus.EN_RETARD
                ):
                    TontineMember.objects.filter(pk=membre.pk).update(
                        statut=MemberStatus.EN_RETARD
                    )
                    membre.statut = MemberStatus.EN_RETARD
                    _envoyer_rappel(
                        membre.user_id, tontine.nom, tontine.cycle_actuel, "retard"
                    )
                    rappels += 1
    return rappels


def journaliser_paiement(cotisation: Transaction, acteur_id) -> None:
    """Trace métier facultative (utilisée par les routes de phase 6/7)."""
    journaliser(
        "COTISATION_PAYEE",
        str(cotisation.tontine_id),
        acteur_id,
        {
            "transactionId": str(cotisation.id),
            "cycleConcerne": cotisation.cycle_concerne,
            "montantBrut": cotisation.montant_brut,
        },
    )
