"""Tontines, participations et demandes d'adhésion."""

import uuid

from django.conf import settings
from django.db import models


class TontineType(models.TextChoices):
    CLASSIQUE = "CLASSIQUE", "Classique"
    INVESTISSEMENT = "INVESTISSEMENT", "Investissement"


class TontineFrequency(models.TextChoices):
    QUOTIDIENNE = "QUOTIDIENNE", "Quotidienne"
    HEBDOMADAIRE = "HEBDOMADAIRE", "Hebdomadaire"
    MENSUELLE = "MENSUELLE", "Mensuelle"


class JourSemaine(models.TextChoices):
    LUNDI = "LUNDI", "Lundi"
    MARDI = "MARDI", "Mardi"
    MERCREDI = "MERCREDI", "Mercredi"
    JEUDI = "JEUDI", "Jeudi"
    VENDREDI = "VENDREDI", "Vendredi"
    SAMEDI = "SAMEDI", "Samedi"
    DIMANCHE = "DIMANCHE", "Dimanche"


class TontineStatus(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", "En attente"
    ACTIVE = "ACTIVE", "Active"
    SUSPENDUE = "SUSPENDUE", "Suspendue"
    TERMINEE = "TERMINEE", "Terminée"


class MemberStatus(models.TextChoices):
    ACTIF = "ACTIF", "Actif"
    EN_RETARD = "EN_RETARD", "En retard"
    EXCLU = "EXCLU", "Exclu"
    SORTIE = "SORTIE", "Sorti"


class StatutDemandeAdhesion(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", "En attente"
    ACCEPTEE = "ACCEPTEE", "Acceptée"
    REFUSEE = "REFUSEE", "Refusée"


class Tontine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=200)
    description = models.TextField(null=True, blank=True)
    type = models.CharField(
        max_length=20,
        choices=TontineType.choices,
        default=TontineType.CLASSIQUE,
    )
    montant_cotisation = models.PositiveBigIntegerField()
    frequence = models.CharField(
        max_length=20,
        choices=TontineFrequency.choices,
        default=TontineFrequency.MENSUELLE,
    )
    jour_cotisation = models.CharField(
        max_length=20,
        choices=JourSemaine.choices,
        default=JourSemaine.LUNDI,
    )
    taux_commission_points_base = models.PositiveIntegerField(default=300)
    nombre_max_membres = models.PositiveIntegerField()
    statut = models.CharField(
        max_length=20,
        choices=TontineStatus.choices,
        default=TontineStatus.EN_ATTENTE,
        db_index=True,
    )
    date_debut = models.DateTimeField(null=True, blank=True)
    cycle_actuel = models.PositiveIntegerField(default=1)
    code_invitation = models.CharField(max_length=16, unique=True)
    suppression_demandee_at = models.DateTimeField(null=True, blank=True)

    createur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="tontines_creees",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tontines"
        verbose_name = "tontine"
        verbose_name_plural = "tontines"
        indexes = [
            models.Index(fields=["statut", "created_at"]),
        ]

    def __str__(self) -> str:
        return self.nom


class TontineMember(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tontine = models.ForeignKey(
        Tontine,
        on_delete=models.CASCADE,
        related_name="membres",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="participations",
    )
    ordre_passage = models.PositiveIntegerField()
    statut = models.CharField(
        max_length=20,
        choices=MemberStatus.choices,
        default=MemberStatus.ACTIF,
    )
    a_deja_recu = models.BooleanField(default=False)
    date_reception = models.DateTimeField(null=True, blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tontine_members"
        verbose_name = "participation"
        verbose_name_plural = "participations"
        constraints = [
            models.UniqueConstraint(
                fields=["tontine", "user"],
                name="unique_membre_par_tontine",
            ),
            models.UniqueConstraint(
                fields=["tontine", "ordre_passage"],
                name="unique_ordre_passage_par_tontine",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tontine.nom} — {self.user.email} (#{self.ordre_passage})"


class DemandeAdhesion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tontine = models.ForeignKey(
        Tontine,
        on_delete=models.CASCADE,
        related_name="demandes_adhesion",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="demandes_adhesion",
    )
    statut = models.CharField(
        max_length=20,
        choices=StatutDemandeAdhesion.choices,
        default=StatutDemandeAdhesion.EN_ATTENTE,
    )
    motif_refus = models.TextField(null=True, blank=True)
    traitee_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="demandes_traitees",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    traitee_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "demandes_adhesion"
        verbose_name = "demande d'adhésion"
        verbose_name_plural = "demandes d'adhésion"
        indexes = [
            models.Index(fields=["tontine", "statut"]),
            models.Index(fields=["user"]),
        ]

    def __str__(self) -> str:
        return f"{self.user.email} → {self.tontine.nom} ({self.statut})"
