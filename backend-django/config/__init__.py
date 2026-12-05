"""Package de configuration Django, avec l'application Celery partagée."""

from .celery import app as celery_app

__all__ = ("celery_app",)
