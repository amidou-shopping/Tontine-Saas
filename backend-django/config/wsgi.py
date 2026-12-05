"""Point d'entrée WSGI."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

from apps.core.startup import verifier_postgres_au_demarrage  # noqa: E402

verifier_postgres_au_demarrage()
