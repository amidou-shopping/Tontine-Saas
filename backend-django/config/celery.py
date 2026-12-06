"""Application Celery du backend Django (beat quotidien à 8 h UTC)."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("tontine_saas")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
