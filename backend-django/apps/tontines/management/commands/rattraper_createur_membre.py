"""Rattrapage : le créateur est membre ACTIF de sa propre tontine.

Équivalent de la migration Prisma
`20261125123000_createur_membre_rattrapage`. La commande est **additive et
idempotente** : seules les tontines encore `EN_ATTENTE` au cycle 1 sont
complétées (le tirage au sort réattribuera les rangs au démarrage). Les
tontines déjà démarrées, suspendues ou terminées ne sont pas modifiées : un
signalement est écrit une seule fois dans le journal d'audit.
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Max, Min

from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.tontines.models import (
    MemberStatus,
    Tontine,
    TontineMember,
    TontineStatus,
)

ACTION_SIGNALEMENT = "RATTRAPAGE_CREATEUR_CYCLE_EN_COURS"


def _rang_libre(tontine: Tontine) -> int:
    """Rang inutilisé pour le créateur, sans heurter l'unicité existante.

    Le schéma Django interdit les rangs négatifs : si un rang 0 existe déjà on
    prend le suivant, sinon on utilise `min(rang) - 1` (généralement 0).
    """
    agregats = TontineMember.objects.filter(tontine=tontine).aggregate(
        minimum=Min("ordre_passage"), maximum=Max("ordre_passage")
    )
    minimum = agregats["minimum"]
    maximum = agregats["maximum"]
    if minimum is None:
        return 0
    if minimum > 0:
        return minimum - 1
    return (maximum or 0) + 1


class Command(BaseCommand):
    help = (
        "Ajoute le créateur comme membre ACTIF des tontines EN_ATTENTE au "
        "cycle 1 et signale celles dont le cycle est déjà en cours."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        rattrapees = 0
        signalees = 0
        ignorees = 0

        for tontine in Tontine.objects.order_by("created_at").iterator():
            deja_membre = TontineMember.objects.filter(
                tontine=tontine, user_id=tontine.createur_id
            ).exists()
            if deja_membre:
                # Idempotence : le rattrapage déjà effectué n'est pas rejoué.
                ignorees += 1
                continue

            if (
                tontine.statut == TontineStatus.EN_ATTENTE
                and tontine.cycle_actuel == 1
            ):
                TontineMember.objects.create(
                    tontine=tontine,
                    user_id=tontine.createur_id,
                    ordre_passage=_rang_libre(tontine),
                    statut=MemberStatus.ACTIF,
                )
                rattrapees += 1
                continue

            # Cycle déjà en cours : aucune rang ni aucun cycle n'est perturbé,
            # mais la situation est tracée (une seule fois).
            if not AuditLog.objects.filter(
                action=ACTION_SIGNALEMENT,
                cible=str(tontine.pk),
                acteur_id="systeme",
            ).exists():
                journaliser(
                    ACTION_SIGNALEMENT,
                    tontine.pk,
                    "systeme",
                    {
                        "tontineId": str(tontine.pk),
                        "statut": tontine.statut,
                        "cycleActuel": tontine.cycle_actuel,
                    },
                )
            signalees += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Rattrapage terminé : {rattrapees} tontine(s) complétée(s), "
                f"{signalees} signalée(s), {ignorees} déjà conforme(s)."
            )
        )
