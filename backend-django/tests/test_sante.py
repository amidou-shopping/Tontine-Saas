"""Santé et routage sans slash final."""


def test_sante_repond_en_json(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "tontine-saas"}
    assert response["Content-Type"].startswith("application/json")


def test_slash_final_refuse(client):
    response = client.get("/api/health/")

    assert response.status_code == 404
    assert response.json()["statusCode"] == 404


def test_route_inconnue_renvoie_une_enveloppe_json(client):
    response = client.get("/api/route-inexistante")

    assert response.status_code == 404
    assert response.json() == {
        "statusCode": 404,
        "message": "Ressource introuvable.",
        "error": "Not Found",
    }
