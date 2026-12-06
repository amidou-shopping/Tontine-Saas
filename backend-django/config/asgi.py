"""Point d'entrée ASGI."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_asgi_application()

from apps.core.startup import verifier_postgres_au_demarrage  # noqa: E402

verifier_postgres_au_demarrage()
