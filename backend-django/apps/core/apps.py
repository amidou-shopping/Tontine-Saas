from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Noyau"

    def ready(self) -> None:
        # Enregistre l'extension OpenAPI de la session dès le démarrage.
        from apps.core import schema  # noqa: F401
