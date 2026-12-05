"""Enveloppe d'erreur DRF au format NestJS."""

from rest_framework.exceptions import NotFound, Throttled, ValidationError

from apps.core.exceptions import exception_handler


def test_erreur_de_validation_en_tableau():
    response = exception_handler(
        ValidationError({"email": ["Adresse email invalide."]}), {}
    )

    assert response.status_code == 400
    assert response.data == {
        "statusCode": 400,
        "message": ["email: Adresse email invalide."],
        "error": "Bad Request",
    }


def test_ressource_introuvable_en_chaine():
    response = exception_handler(NotFound("Tontine introuvable."), {})

    assert response.status_code == 404
    assert response.data == {
        "statusCode": 404,
        "message": "Tontine introuvable.",
        "error": "Not Found",
    }


def test_throttling_en_429():
    response = exception_handler(Throttled(wait=30), {})

    assert response.status_code == 429
    assert response.data["statusCode"] == 429
    assert response.data["error"] == "Too Many Requests"
