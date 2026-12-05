"""Abonnements SaaS (un par utilisateur)."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class PlanAbonnement(models.TextChoices):
    GRATUIT = "GRATUIT", "Gratuit"
    STANDARD = "STANDARD", "Standard (mensuel)"
    PREMIUM = "PREMIUM", "Premium (annuel)"


class Subscription(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="abonnement",
    )
    plan = models.CharField(
        max_length=20,
        choices=PlanAbonnement.choices,
        default=PlanAbonnement.GRATUIT,
    )
    prix_mensuel = models.PositiveBigIntegerField(default=0)
    date_debut = models.DateTimeField(default=timezone.now)
    date_fin = models.DateTimeField(null=True, blank=True)
    actif = models.BooleanField(default=True)
    a_utilise_essai = models.BooleanField(default=False)
    en_essai = models.BooleanField(default=False)

    class Meta:
        db_table = "subscriptions"
        verbose_name = "abonnement"
        verbose_name_plural = "abonnements"

    def __str__(self) -> str:
        return f"{self.user.email} — {self.plan}"
