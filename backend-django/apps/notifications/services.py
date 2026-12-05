"""Notifications in-app.

Source de vérité pour l'interface et les tâches planifiées. La tâche
quotidienne de 8 h (rappels d'échéance) arrive en phase 7 ; elle réutilisera
`creer_notification`.
"""

from apps.notifications.models import Notification, TypeNotification


def creer_notification(
    user_id,
    titre: str,
    message: str,
    type: str = TypeNotification.INFO,
    lien: str | None = None,
) -> Notification:
    """Crée une notification pour un utilisateur."""
    return Notification.objects.create(
        user_id=user_id,
        titre=titre,
        message=message,
        type=type,
        lien=lien,
    )
