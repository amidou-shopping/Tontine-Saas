"""Contrôles exécutés au démarrage du serveur applicatif.

Le backend ne doit jamais démarrer silencieusement sans PostgreSQL : un repli
SQLite est impossible par construction, et une base indisponible doit produire
un message explicite. Ce contrôle est appelé par WSGI/ASGI (donc par
`runserver` et par le serveur de production), pas par les commandes de gestion,
afin que `migrate` reste utilisable pendant une maintenance.
"""

from django.conf import settings
from django.db import OperationalError, connections


def verifier_postgres_au_demarrage() -> None:
    if not getattr(settings, "VERIFIER_POSTGRES_AU_DEMARRAGE", True):
        return

    try:
        with connections["default"].cursor() as curseur:
            curseur.execute("SELECT 1")
            curseur.fetchone()
    except OperationalError as exc:
        raise RuntimeError(
            "PostgreSQL est indisponible au démarrage. Vérifiez DATABASE_URL "
            "et que le serveur PostgreSQL est démarré. Aucun repli SQLite "
            "n'est autorisé."
        ) from exc
