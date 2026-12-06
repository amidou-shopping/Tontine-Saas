"""Transactions financières, amendes et paiements en attente.

Tous les montants sont des entiers FCFA (`PositiveBigIntegerField`) : aucun
float, aucun Decimal. Les commissions et amendes sont stockées à part du
montant brut/net pour conserver la traçabilité.
"""

import uuid

from django.conf import settings
from django.db import models


class TransactionType(models.TextChoices):
    COTISATION = "COTISATION", "Cotisation"
    VERSEMENT_GAGNANT = "VERSEMENT_GAGNANT", "Versement au gagnant"
    COMMISSION = "COMMISSION", "Commission SaaS"
    AMENDE_RETARD = "AMENDE_RETARD", "Amende de retard"
    ABONNEMENT = "ABONNEMENT", "Abonnement"
    PASSAGE_ADMIN = "PASSAGE_ADMIN", "Passage administrateur"
    REMBOURSEMENT = "REMBOURSEMENT", "Remboursement"


class TransactionStatus(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", "En attente"
    REUSSIE = "REUSSIE", "Réussie"
    ECHOUEE = "ECHOUEE", "Échouée"
    ANNULEE = "ANNULEE", "Annulée"


class PaymentProvider(models.TextChoices):
    WAVE = "WAVE", "Wave"
    ORANGE_MONEY = "ORANGE_MONEY", "Orange Money"
    PAYTECH = "PAYTECH", "PayTech"
    PAYDUNYA = "PAYDUNYA", "PayDunya"
    ESPECES = "ESPECES", "Espèces"
    VIREMENT = "VIREMENT", "Virement"


class PendingPaymentStatut(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", "En attente"
    REUSSIE = "REUSSIE", "Réussie"
    ECHOUEE = "ECHOUEE", "Échouée"
    ANNULEE = "ANNULEE", "Annulée"


class Transaction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=24, choices=TransactionType.choices)
    statut = models.CharField(
        max_length=20,
        choices=TransactionStatus.choices,
        default=TransactionStatus.EN_ATTENTE,
    )
    provider = models.CharField(
        max_length=20,
        choices=PaymentProvider.choices,
        null=True,
        blank=True,
    )
    reference_externe = models.CharField(max_length=200, null=True, blank=True)

    montant_brut = models.PositiveBigIntegerField()
    montant_commission = models.PositiveBigIntegerField(default=0)
    montant_net = models.PositiveBigIntegerField()

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    beneficiaire = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="transactions_recues",
        null=True,
        blank=True,
    )
    tontine = models.ForeignKey(
        "tontines.Tontine",
        on_delete=models.PROTECT,
        related_name="transactions",
        null=True,
        blank=True,
    )
    tontine_member = models.ForeignKey(
        "tontines.TontineMember",
        on_delete=models.PROTECT,
        related_name="transactions",
        null=True,
        blank=True,
    )
    cycle_concerne = models.PositiveIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "transactions"
        verbose_name = "transaction"
        verbose_name_plural = "transactions"
        indexes = [
            models.Index(fields=["type", "statut"]),
            models.Index(fields=["tontine", "created_at"]),
            models.Index(fields=["user", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.type} {self.montant_brut} FCFA ({self.statut})"


class AmendeRetard(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tontine = models.ForeignKey(
        "tontines.Tontine",
        on_delete=models.PROTECT,
        related_name="amendes_retard",
    )
    tontine_member = models.ForeignKey(
        "tontines.TontineMember",
        on_delete=models.PROTECT,
        related_name="amendes_retard",
    )
    cycle_concerne = models.PositiveIntegerField()
    montant = models.PositiveBigIntegerField()
    beneficiaire = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="amendes_recues",
    )
    transaction = models.OneToOneField(
        Transaction,
        on_delete=models.SET_NULL,
        related_name="amende_retard",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "amendes_retard"
        verbose_name = "amende de retard"
        verbose_name_plural = "amendes de retard"
        constraints = [
            models.UniqueConstraint(
                fields=["tontine_member", "cycle_concerne"],
                name="unique_amende_par_membre_et_cycle",
            )
        ]
        indexes = [
            models.Index(fields=["tontine"]),
        ]

    def __str__(self) -> str:
        return f"Amende {self.montant} FCFA (cycle {self.cycle_concerne})"


class PendingPayment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=24, default="COTISATION")
    tontine = models.ForeignKey(
        "tontines.Tontine",
        on_delete=models.PROTECT,
        related_name="pending_payments",
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pending_payments",
    )
    tontine_member = models.ForeignKey(
        "tontines.TontineMember",
        on_delete=models.PROTECT,
        related_name="pending_payments",
        null=True,
        blank=True,
    )
    provider = models.CharField(max_length=20, choices=PaymentProvider.choices)
    reference_interne = models.CharField(max_length=200, unique=True)
    reference_externe = models.CharField(max_length=200, null=True, blank=True)
    montant_brut = models.PositiveBigIntegerField()
    cycle_concerne = models.PositiveIntegerField(null=True, blank=True)
    statut = models.CharField(
        max_length=20,
        choices=PendingPaymentStatut.choices,
        default=PendingPaymentStatut.EN_ATTENTE,
    )
    webhook_recu = models.BooleanField(default=False)
    date_webhook = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pending_payments"
        verbose_name = "paiement en attente"
        verbose_name_plural = "paiements en attente"
        indexes = [
            models.Index(fields=["tontine", "user"]),
            models.Index(fields=["type", "statut"]),
            models.Index(fields=["statut"]),
        ]

    def __str__(self) -> str:
        return f"{self.type} {self.reference_interne} ({self.statut})"
