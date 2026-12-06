"""Journal d'audit des actions sensibles.

`acteur_id` est une chaîne (et non une clé étrangère) pour accepter les
origines hors requête `SEED` et `CLI`, exactement comme la référence NestJS.
"""

import uuid

from django.db import models


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    action = models.CharField(max_length=80, db_index=True)
    cible = models.CharField(max_length=120)
    details = models.TextField(null=True, blank=True)
    acteur_id = models.CharField(max_length=120, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
        verbose_name = "entrée d'audit"
        verbose_name_plural = "journal d'audit"
        indexes = [
            models.Index(fields=["action", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.action} → {self.cible}"
