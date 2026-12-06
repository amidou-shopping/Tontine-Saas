"""Enveloppe d'erreur compatible avec le frontend existant.

NestJS renvoie toujours :

    {"statusCode": 409, "message": "...", "error": "Conflict"}

`message` peut être une chaîne ou un tableau (validations). Le frontend sait
lire les deux formes. Toutes les erreurs DRF passent par ce handler ; les
erreurs non gérées restent des 500 génériques via `config.urls.handler500`.
"""

from http import HTTPStatus

from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler as drf_exception_handler


def _libelle_statut(code: int) -> str:
    try:
        return HTTPStatus(code).phrase
    except ValueError:
        return "Error"


def _extraire_messages(donnees, prefixe: str = ""):
    """Aplatit récursivement les erreurs DRF en messages lisibles."""
    if isinstance(donnees, dict):
        for cle, valeur in donnees.items():
            cle_texte = str(cle)
            if cle_texte in {"detail", "non_field_errors"}:
                nouveau_prefixe = prefixe
            elif cle_texte.isdigit():
                nouveau_prefixe = prefixe
            else:
                nouveau_prefixe = f"{prefixe}{cle_texte}: "
            yield from _extraire_messages(valeur, nouveau_prefixe)
    elif isinstance(donnees, (list, tuple)):
        for element in donnees:
            yield from _extraire_messages(element, prefixe)
    elif donnees is not None:
        yield f"{prefixe}{donnees}"


def exception_handler(exc, context):
    """Transforme toute réponse d'erreur DRF au format NestJS."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    messages = [message for message in _extraire_messages(response.data) if message]
    if not messages:
        messages = ["Une erreur est survenue."]

    if isinstance(exc, ValidationError) or len(messages) > 1:
        message = messages
    else:
        message = messages[0]

    response.data = {
        "statusCode": response.status_code,
        "message": message,
        "error": _libelle_statut(response.status_code),
    }
    code_api = getattr(exc, "code_api", None)
    if code_api:
        response.data["code"] = code_api
    return response
