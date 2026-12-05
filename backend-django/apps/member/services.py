"""Règles de l'espace membre (port de `member.controller.ts`).

Le dashboard expose des valeurs calculées à partir des données réelles :
- `arriere` est la plus ancienne cotisation impayée de la tontine ;
- `prochainEcheance` est la date réelle du tour courant, même passée ;
- `cycleCourantPaye` vérifie l'existence d'une cotisation réussie ;
- `nombreTours` correspond à `nombreMaxMembres`.

`GET /api/member/cotisations-dues` parcourt tous les tours impayés (pas
seulement le tour courant) et n'autorise le paiement que pour la plus ancienne
cotisation impayée de chaque tontine.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.models import User
from apps.core.api_errors import Conflit
from apps.core.contacts_support import lire_contacts_support
from apps.core.dates import date_du_tour
from apps.core.finances import calculer_arriere, est_apres_delai_grace
from apps.notifications.models import Notification
from apps.payments.models import Transaction
from apps.payments.serializers import serialiser_transaction
from apps.payments.services import (
    analyser_etat_membre,
    lire_parametres_financiers,
)
from apps.tontines.models import (
    DemandeAdhesion,
    MemberStatus,
    TontineMember,
    TontineStatus,
)
from apps.tontines.serializers import (
    en_iso,
    serialiser_demande,
    serialiser_membre,
    serialiser_tontine_base,
)

from apps.member.serializers import (
    serialiser_notification,
    serialiser_profil,
    serialiser_transaction_membre,
    serialiser_utilisateur_profil,
)


def _obtenir_utilisateur(user_id) -> User | None:
    try:
        return User.objects.filter(pk=user_id).first()
    except (ValidationError, ValueError, TypeError):
        return None


def obtenir_profil(utilisateur: User) -> dict:
    """Profil complet de l'utilisateur connecté."""
    return serialiser_profil(utilisateur)


def mettre_a_jour_profil(user_id, donnees: dict) -> dict:
    """Met à jour nom/prénom/téléphone ; le téléphone reste unique."""
    with transaction.atomic():
        utilisateur = (
            User.objects.select_for_update().filter(pk=user_id).first()
        )
        if utilisateur is None:
            raise NotFound("Utilisateur introuvable.")

        telephone = donnees.get("telephone")
        if telephone and telephone != utilisateur.telephone:
            if (
                User.objects.filter(telephone=telephone)
                .exclude(pk=utilisateur.pk)
                .exists()
            ):
                raise Conflit("Ce numéro de téléphone est déjà utilisé.")
            utilisateur.telephone = telephone

        champs = ["telephone"]
        if "nom" in donnees:
            utilisateur.nom = donnees["nom"]
            champs.append("nom")
        if "prenom" in donnees:
            utilisateur.prenom = donnees["prenom"]
            champs.append("prenom")

        utilisateur.save(update_fields=[*champs, "updated_at"])

    return {
        "message": "Profil mis à jour.",
        "user": serialiser_utilisateur_profil(utilisateur),
    }


def _serialiser_arriere(arriere) -> dict | None:
    if arriere is None:
        return None
    return {
        "cycle": arriere.cycle,
        "cotisationDue": arriere.cotisation_due,
        "amende": arriere.amende,
        "montantTotal": arriere.montant_total,
        "dateEcheance": en_iso(arriere.date_echeance),
    }


def lister_tontines(utilisateur: User) -> list[dict]:
    """Dashboard membre : tontines actives dont l'utilisateur est membre."""
    membres = (
        TontineMember.objects.filter(
            user_id=utilisateur.pk,
            tontine__statut=TontineStatus.ACTIVE,
        )
        .select_related("tontine")
        .order_by("tontine__created_at")
    )

    resultat: list[dict] = []
    for membre in membres:
        tontine = membre.tontine
        analyse = analyser_etat_membre(tontine, membre)
        date_debut = tontine.date_debut or tontine.created_at
        prochain_echeance = date_du_tour(
            date_debut, max(1, tontine.cycle_actuel)
        )

        if analyse.arriere is not None:
            statut_cotisation = "ARRIERE"
        elif analyse.cycle_courant_paye:
            statut_cotisation = "PAYE"
        else:
            statut_cotisation = "EN_ATTENTE"

        resultat.append(
            {
                "id": str(tontine.pk),
                "nom": tontine.nom,
                "description": tontine.description,
                "montantCotisation": tontine.montant_cotisation,
                "frequence": tontine.frequence,
                "prochainEcheance": en_iso(prochain_echeance),
                "monTour": membre.ordre_passage,
                "cycleActuel": tontine.cycle_actuel,
                "statutCotisation": statut_cotisation,
                "arriere": _serialiser_arriere(analyse.arriere),
                "codeInvitation": tontine.code_invitation,
                "cycleCourantPaye": analyse.cycle_courant_paye,
                "nombreTours": tontine.nombre_max_membres,
            }
        )
    return resultat


def detail_tontine(utilisateur: User, tontine_id) -> dict:
    """Détail d'une tontine pour l'un de ses membres."""
    try:
        tontine = (
            TontineMember.objects.select_related(
                "tontine__createur"
            )
            .filter(
                user_id=utilisateur.pk,
                tontine_id=tontine_id,
            )
            .first()
        )
    except (ValidationError, ValueError, TypeError):
        tontine = None

    if tontine is None:
        # Distingue « tontine inexistante » de « pas membre ».
        from apps.tontines.models import Tontine

        existe = Tontine.objects.filter(pk=tontine_id).exists()
        if not existe:
            raise NotFound("Tontine introuvable.")
        raise PermissionDenied("Vous n'êtes pas membre de cette tontine.")

    tontine_obj = tontine.tontine
    membres = (
        TontineMember.objects.filter(tontine=tontine_obj)
        .select_related("user")
        .order_by("ordre_passage")
    )
    transactions = (
        Transaction.objects.filter(tontine=tontine_obj)
        .select_related("tontine")
        .order_by("-created_at")[:50]
    )

    donnees = serialiser_tontine_base(tontine_obj)
    donnees["createur"] = {
        "id": str(tontine_obj.createur.pk),
        "nom": tontine_obj.createur.nom,
        "prenom": tontine_obj.createur.prenom,
        "email": tontine_obj.createur.email,
        "telephone": tontine_obj.createur.telephone,
    }
    donnees["membres"] = [serialiser_membre(membre) for membre in membres]
    donnees["transactions"] = [
        serialiser_transaction(transaction) for transaction in transactions
    ]
    return donnees


def lister_transactions(utilisateur: User) -> list[dict]:
    """Historique de l'utilisateur connecté (100 max)."""
    transactions = (
        Transaction.objects.filter(user_id=utilisateur.pk)
        .select_related("tontine")
        .order_by("-created_at")[:100]
    )
    return [
        serialiser_transaction_membre(transaction)
        for transaction in transactions
    ]


def lister_demandes(utilisateur: User) -> list[dict]:
    """Demandes d'adhésion envoyées, avec `tontine` toujours présent."""
    demandes = (
        DemandeAdhesion.objects.filter(user_id=utilisateur.pk)
        .select_related("tontine", "user")
        .order_by("-created_at")
    )
    return [
        serialiser_demande(demande, avec_tontine=True)
        for demande in demandes
    ]


def lister_notifications(utilisateur: User) -> list[dict]:
    """50 dernières notifications de l'utilisateur connecté."""
    notifications = Notification.objects.filter(
        user_id=utilisateur.pk
    ).order_by("-created_at")[:50]
    return [
        serialiser_notification(notification)
        for notification in notifications
    ]


def marquer_notification_lue(user_id, notification_id) -> dict:
    """Marque une notification comme lue ; 404 si elle ne lui appartient pas."""
    try:
        nombre = Notification.objects.filter(
            pk=notification_id, user_id=user_id
        ).update(lue=True)
    except (ValidationError, ValueError, TypeError):
        nombre = 0
    if nombre == 0:
        raise NotFound("Notification introuvable.")
    return {
        "message": "Notification marquée comme lue.",
        "count": nombre,
    }


def contacts_support(utilisateur: User) -> dict:
    """Contacts du support, construits côté serveur avec l'identifiant connecté."""
    return {"contacts": lire_contacts_support(utilisateur.pk)}


def lister_cotisations_dues(utilisateur: User) -> list[dict]:
    """Toutes les cotisations impayées, de la plus ancienne à la plus récente."""
    maintenant = timezone.now()
    parametres = lire_parametres_financiers()

    membres = (
        TontineMember.objects.filter(
            user_id=utilisateur.pk,
            tontine__statut=TontineStatus.ACTIVE,
        )
        .exclude(statut=MemberStatus.EXCLU)
        .select_related("tontine")
        .order_by("tontine__created_at")
    )

    lignes: list[dict] = []
    for membre in membres:
        tontine = membre.tontine
        analyse = analyser_etat_membre(tontine, membre, maintenant)
        date_debut = tontine.date_debut or tontine.created_at
        montant = int(tontine.montant_cotisation)

        for rang, cycle in enumerate(analyse.cycles_impayes):
            date_echeance = date_du_tour(date_debut, cycle)
            arriere = calculer_arriere(
                parametres,
                date_debut,
                cycle,
                montant,
                maintenant,
            )
            en_retard = est_apres_delai_grace(
                date_echeance,
                maintenant,
                parametres.delai_grace_heures,
            )
            lignes.append(
                {
                    "tontine": str(tontine.pk),
                    "tontineNom": tontine.nom,
                    "tour": cycle,
                    "nombreTours": tontine.nombre_max_membres,
                    "dateEcheance": en_iso(date_echeance),
                    "montant": montant,
                    "amende": arriere.amende,
                    "montantTotal": arriere.montant_total,
                    "statut": "EN_RETARD" if en_retard else "A_PAYER",
                    "peutPayer": rang == 0,
                    "_tri": date_echeance,
                }
            )

    lignes.sort(key=lambda ligne: (ligne["_tri"], ligne["tontine"], ligne["tour"]))
    for ligne in lignes:
        ligne.pop("_tri", None)
    return lignes
