"""Vérifie que l'échec CSRF produit bien une erreur JSON lisible."""

import json

import pytest
from django.test import RequestFactory
from rest_framework.exceptions import PermissionDenied

from apps.core.authentication import SessionAuthenticationTontine
from apps.core.views import csrf_failure


def test_echec_csrf_renvoie_403_json():
    request = RequestFactory().post("/api/tontines")

    response = csrf_failure(request, reason="jeton absent")

    assert response.status_code == 403
    corps = json.loads(response.content)
    assert corps["statusCode"] == 403
    assert corps["error"] == "Forbidden"
    assert "CSRF" in corps["message"]


def test_session_refuse_une_ecriture_sans_jeton_csrf():
    request = RequestFactory().post(
        "/api/tontines", data="{}", content_type="application/json"
    )
    request.user = type("Utilisateur", (), {"is_active": True})()

    with pytest.raises(PermissionDenied):
        SessionAuthenticationTontine().enforce_csrf(request)


def test_session_annonce_401_et_non_403():
    request = RequestFactory().get("/api/member/tontines")

    assert SessionAuthenticationTontine().authenticate_header(request) == "Session"
