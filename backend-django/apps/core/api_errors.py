"""Exceptions API explicites avec leur statut HTTP.

DRF ne fournit pas de « 409 Conflict » natif ; le frontend attend cette
enveloppe pour les conflits métier (plafond, essai déjà utilisé, arriéré).
"""

from rest_framework.exceptions import APIException, AuthenticationFailed


class Conflit(APIException):
    status_code = 409
    default_detail = "Conflit."
    default_code = "conflict"


class RequeteInvalide(APIException):
    status_code = 400
    default_detail = "Requête invalide."
    default_code = "bad_request"


class TropDeRequetes(APIException):
    status_code = 429
    default_detail = "Trop de requêtes. Réessayez plus tard."
    default_code = "throttled"


class DeuxFADemandee(AuthenticationFailed):
    """SUPER_ADMIN sans code TOTP valide : le client doit en fournir un."""

    default_detail = "Code de vérification 2FA requis."
    default_code = "2fa_required"
    code_api = "2FA_REQUIRED"


class DeuxFAInvalide(AuthenticationFailed):
    default_detail = "Code 2FA invalide."
    default_code = "2fa_invalide"
    code_api = "2FA_INVALIDE"
