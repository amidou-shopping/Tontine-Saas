"""Écriture centralisée du journal d'audit.

Équivalent de `AuditService.log` côté NestJS : `details` est sérialisé en JSON,
`cible` et `acteur_id` acceptent les origines hors requête (`SEED`, `CLI`).
"""

import json

from apps.audit.models import AuditLog


def journaliser(action, cible, acteur_id, details=None) -> AuditLog:
    """Crée une entrée d'audit et la retourne."""
    return AuditLog.objects.create(
        action=action,
        cible=str(cible),
        acteur_id=str(acteur_id),
        details=(
            json.dumps(details, ensure_ascii=False)
            if details is not None
            else None
        ),
    )
