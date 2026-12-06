"""Notifications in-app."""

import uuid

from django.conf import settings
from django.db import models


class TypeNotification(models.TextChoices):
    INFO = "INFO", "Information"
    WARNING = "WARNING", "Avertissement"
    SUCCESS = "SUCCESS", "Succès"
    ERROR = "ERROR", "Erreur"


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    titre = models.CharField(max_length=200)
    message = models.TextField()
    type = models.CharField(
        max_length=20,
        choices=TypeNotification.choices,
        default=TypeNotification.INFO,
    )
    lien = models.CharField(max_length=300, null=True, blank=True)
    lue = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications"
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        indexes = [
            models.Index(fields=["user", "lue"]),
        ]

    def __str__(self) -> str:
        return self.titre
