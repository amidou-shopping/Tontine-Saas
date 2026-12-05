"""Extensions OpenAPI pour les authentifications non standard."""

from drf_spectacular.extensions import OpenApiAuthenticationExtension


class SessionAuthenticationExtension(OpenApiAuthenticationExtension):
    """Décrit la session Django par cookie pour drf-spectacular.

    Sans cette extension, `manage.py check --deploy` signale un avertissement
    W001 pour chaque route utilisant le backend de session personnalisé.
    """

    target_class = "apps.core.authentication.SessionAuthenticationTontine"
    name = "sessionAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": "sessionid",
        }
