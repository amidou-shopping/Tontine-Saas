"""Services du back-office SUPER_ADMIN (port de `admin.controller.ts`).

Toutes les agrégations sont faites en base, sur des montants entiers FCFA.
La suppression sécurisée est idempotente côté avertissement, vérifie le délai
et refuse toute tontine ayant de l'argent engagé.
"""

import os
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import NotFound

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.core.api_errors import RequeteInvalide
from apps.core.models import ParametresPlateforme
from apps.notifications.models import TypeNotification
from apps.notifications.services import creer_notification
from apps.payments.models import (
    AmendeRetard,
    PendingPayment,
    PendingPaymentStatut,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from apps.tontines.models import Tontine
from apps.tontines.serializers import en_iso, serialiser_tontine_base


def _entier_env(nom: str, minimum: int) -> int | None:
    brut = os.environ.get(nom)
    if brut is None or not brut.strip():
        return None
    try:
        valeur = int(brut)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{nom} doit être un entier supérieur ou égal à {minimum}."
        ) from exc
    if valeur < minimum:
        raise ValueError(
            f"{nom} doit être un entier supérieur ou égal à {minimum}."
        )
    return valeur


def lire_delai_avertissement_suppression() -> int:
    """Délai lu dans le singleton, surchargeable par l'environnement."""
    surcharge = _entier_env("DELAI_AVERTISSEMENT_SUPPRESSION_JOURS", 0)
    if surcharge is not None:
        return surcharge
    return ParametresPlateforme.charger().delai_avertissement_suppression_jours


def _bornes_dates(date_debut, date_fin):
    """Convertit les bornes ISO en datetimes UTC ; ignore les valeurs vides."""
    bornes = {}
    for nom, valeur in (("date_debut", date_debut), ("date_fin", date_fin)):
        if not valeur:
            continue
        instant = parse_datetime(valeur)
        if instant is None:
            jour = parse_date(valeur)
            if jour is not None:
                instant = datetime.combine(
                    jour, time.min, tzinfo=dt_timezone.utc
                )
        if instant is None:
            raise RequeteInvalide("Date invalide (format ISO 8601 attendu).")
        if timezone.is_naive(instant):
            instant = timezone.make_aware(instant, dt_timezone.utc)
        bornes[nom] = instant
    return bornes


def _filtre_periode(queryset, date_debut, date_fin):
    bornes = _bornes_dates(date_debut, date_fin)
    if "date_debut" in bornes:
        queryset = queryset.filter(created_at__gte=bornes["date_debut"])
    if "date_fin" in bornes:
        queryset = queryset.filter(created_at__lte=bornes["date_fin"])
    return queryset


def dashboard(date_debut=None, date_fin=None) -> dict:
    """KPIs financiers globaux, sur la période demandée."""
    commissions = _filtre_periode(
        Transaction.objects.filter(
            type=TransactionType.COMMISSION,
            statut=TransactionStatus.REUSSIE,
        ),
        date_debut,
        date_fin,
    ).aggregate(total=Sum("montant_commission"))["total"] or 0
    abonnements = _filtre_periode(
        Transaction.objects.filter(
            type=TransactionType.ABONNEMENT,
            statut=TransactionStatus.REUSSIE,
        ),
        date_debut,
        date_fin,
    ).aggregate(total=Sum("montant_brut"))["total"] or 0

    cotisations = _filtre_periode(
        Transaction.objects.filter(
            type=TransactionType.COTISATION,
            statut=TransactionStatus.REUSSIE,
        ),
        date_debut,
        date_fin,
    )
    gmv = cotisations.aggregate(total=Sum("montant_brut"))["total"] or 0

    return {
        "periode": {
            "dateDebut": date_debut or None,
            "dateFin": date_fin or None,
        },
        "chiffreAffaires": {
            "total": int(commissions) + int(abonnements),
            "commissions": int(commissions),
            "abonnements": int(abonnements),
        },
        "gmv": {
            "montantTotal": int(gmv),
            "nombreTransactions": cotisations.count(),
        },
        "utilisateurs": {
            "total": User.objects.count(),
            "bloques": User.objects.filter(is_blocked=True).count(),
        },
        "tontinesActives": Tontine.objects.filter(
            statut="ACTIVE"
        ).count(),
    }


def revenue_timeseries(date_debut=None, date_fin=None) -> dict:
    """Série quotidienne commissions + abonnements, triée par date."""
    commissions = _filtre_periode(
        Transaction.objects.filter(
            type=TransactionType.COMMISSION,
            statut=TransactionStatus.REUSSIE,
        ),
        date_debut,
        date_fin,
    )
    abonnements = _filtre_periode(
        Transaction.objects.filter(
            type=TransactionType.ABONNEMENT,
            statut=TransactionStatus.REUSSIE,
        ),
        date_debut,
        date_fin,
    )

    par_date: dict[str, dict] = {}

    for ligne in commissions.annotate(jour=TruncDate("created_at")).values(
        "jour"
    ).annotate(total=Sum("montant_commission")):
        cle = ligne["jour"].isoformat()
        entree = par_date.setdefault(
            cle, {"date": cle, "commissions": 0, "abonnements": 0}
        )
        entree["commissions"] += int(ligne["total"] or 0)

    for ligne in abonnements.annotate(jour=TruncDate("created_at")).values(
        "jour"
    ).annotate(total=Sum("montant_brut")):
        cle = ligne["jour"].isoformat()
        entree = par_date.setdefault(
            cle, {"date": cle, "commissions": 0, "abonnements": 0}
        )
        entree["abonnements"] += int(ligne["total"] or 0)

    return {"data": [par_date[cle] for cle in sorted(par_date)]}


def lister_utilisateurs(page: int, limit: int, recherche: str | None = None):
    """Liste paginée et recherchable des comptes."""
    utilisateurs = User.objects.all()
    terme = (recherche or "").strip()
    if terme:
        utilisateurs = utilisateurs.filter(
            Q(nom__icontains=terme)
            | Q(prenom__icontains=terme)
            | Q(email__icontains=terme)
            | Q(telephone__icontains=terme)
        )

    total = utilisateurs.count()
    debut = (page - 1) * limit
    page_objets = utilisateurs.order_by("-created_at")[debut : debut + limit]
    return {
        "data": [
            {
                "id": str(utilisateur.pk),
                "nom": utilisateur.nom,
                "prenom": utilisateur.prenom,
                "email": utilisateur.email,
                "telephone": utilisateur.telephone,
                "role": utilisateur.role,
                "estPrincipal": utilisateur.est_principal,
                "isBlocked": utilisateur.is_blocked,
                "isVerified": utilisateur.is_verified,
                "createdAt": en_iso(utilisateur.created_at),
            }
            for utilisateur in page_objets
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }


def lister_tontines() -> list[dict]:
    """Tontines pour la suppression sécurisée (100 max)."""
    tontines = (
        Tontine.objects.select_related("createur")
        .annotate(
            nombre_membres=Count("membres", distinct=True),
            nombre_transactions=Count("transactions", distinct=True),
        )
        .order_by("-created_at")[:100]
    )
    resultat = []
    for tontine in tontines:
        donnees = serialiser_tontine_base(tontine)
        donnees["createur"] = {
            "id": str(tontine.createur.pk),
            "nom": tontine.createur.nom,
            "prenom": tontine.createur.prenom,
            "email": tontine.createur.email,
        }
        donnees["_count"] = {
            "membres": tontine.nombre_membres,
            "transactions": tontine.nombre_transactions,
        }
        resultat.append(donnees)
    return resultat


def _destinataires(tontine: Tontine) -> set[str]:
    return {
        str(tontine.createur_id),
        *(
            str(user_id)
            for user_id in tontine.membres.values_list(
                "user_id", flat=True
            )
        ),
    }


def avertir_suppression(tontine_id, acteur_id) -> dict:
    """Date l'avertissement (une seule fois) et notifie les destinataires."""
    delai = lire_delai_avertissement_suppression()

    with transaction.atomic():
        tontine = (
            Tontine.objects.select_for_update()
            .filter(pk=tontine_id)
            .first()
        )
        if tontine is None:
            raise NotFound("Tontine introuvable.")

        nouveau = False
        if tontine.suppression_demandee_at is None:
            tontine.suppression_demandee_at = timezone.now()
            tontine.save(
                update_fields=["suppression_demandee_at", "updated_at"]
            )
            nouveau = True
        date_avertissement = tontine.suppression_demandee_at
        destinataires = _destinataires(tontine)

    if nouveau:
        for user_id in destinataires:
            creer_notification(
                user_id,
                "Avertissement de suppression",
                (
                    f"La tontine « {tontine.nom} » doit être supprimée. "
                    "Aucune suppression ne sera effectuée avant "
                    f"{delai} jours révolus."
                ),
                TypeNotification.WARNING,
            )
        journaliser(
            "TONTINE_SUPPRESSION_AVERTIE",
            tontine.pk,
            acteur_id,
            {
                "delaiJours": delai,
                "dateAvertissement": en_iso(date_avertissement),
            },
        )

    supprimable_le = date_avertissement + timedelta(days=delai)
    return {
        "suppressionDemandeeAt": en_iso(date_avertissement),
        "delaiJours": delai,
        "supprimableLe": en_iso(supprimable_le),
    }


def supprimer_tontine(tontine_id, acteur_id) -> dict:
    """Supprime une tontine après avertissement, délai et sans argent engagé."""
    delai = lire_delai_avertissement_suppression()

    with transaction.atomic():
        tontine = (
            Tontine.objects.select_for_update()
            .filter(pk=tontine_id)
            .first()
        )
        if tontine is None:
            raise NotFound("Tontine introuvable.")

        if tontine.suppression_demandee_at is None:
            raise RequeteInvalide(
                "Suppression refusée : un avertissement préalable est "
                "obligatoire."
            )

        supprimable_le = tontine.suppression_demandee_at + timedelta(
            days=delai
        )
        maintenant = timezone.now()
        if maintenant < supprimable_le:
            raise RequeteInvalide(
                f"Délai de {delai} jours non écoulé. Suppression possible à "
                f"partir du {en_iso(supprimable_le)}."
            )

        transactions_engagees = Transaction.objects.filter(
            tontine=tontine,
            statut__in=(
                TransactionStatus.EN_ATTENTE,
                TransactionStatus.REUSSIE,
            ),
        ).count()
        paiements_en_attente = PendingPayment.objects.filter(
            tontine=tontine,
            statut=PendingPaymentStatut.EN_ATTENTE,
        ).count()
        amendes = AmendeRetard.objects.filter(tontine=tontine).count()
        if transactions_engagees or paiements_en_attente or amendes:
            raise RequeteInvalide(
                "Suppression refusée : cette tontine a de l’argent engagé "
                "(cotisation, versement, paiement en attente ou amende)."
            )

        nom = tontine.nom
        destinataires = _destinataires(tontine)

        AmendeRetard.objects.filter(tontine=tontine).delete()
        PendingPayment.objects.filter(tontine=tontine).delete()
        Transaction.objects.filter(tontine=tontine).delete()
        tontine.demandes_adhesion.all().delete()
        tontine.membres.all().delete()
        tontine.delete()

    for user_id in destinataires:
        creer_notification(
            user_id,
            "Tontine supprimée",
            (
                f"La tontine « {nom} » a été supprimée par l’administration "
                "de la plateforme."
            ),
            TypeNotification.WARNING,
        )
    journaliser(
        "TONTINE_SUPPRIMEE", tontine_id, acteur_id, {"nom": nom}
    )
    return {"message": "Tontine supprimée."}


def lister_audit(
    page: int,
    limit: int,
    action: str | None = None,
    acteur_id: str | None = None,
) -> dict:
    """Journal d'audit paginé (lecture réservée au SUPER_ADMIN)."""
    journaux = AuditLog.objects.all()
    if action:
        journaux = journaux.filter(action=action)
    if acteur_id:
        journaux = journaux.filter(acteur_id=acteur_id)

    total = journaux.count()
    debut = (page - 1) * limit
    page_objets = journaux.order_by("-created_at")[debut : debut + limit]
    return {
        "data": [
            {
                "id": str(entree.pk),
                "action": entree.action,
                "cible": entree.cible,
                "details": entree.details,
                "acteurId": entree.acteur_id,
                "createdAt": en_iso(entree.created_at),
            }
            for entree in page_objets
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }
