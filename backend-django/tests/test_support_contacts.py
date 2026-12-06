"""Contacts du support (équivalent pytest de `support-contacts.spec.ts`).

Les numéros ne viennent que de l'environnement, un numéro invalide est ignoré
et le lien WhatsApp contient l'identifiant de l'utilisateur connecté.
"""

import pytest

from apps.core.contacts_support import normaliser_numero_support

pytestmark = pytest.mark.django_db

URL_SUPPORT = "/api/member/support-contacts"


def test_normalisation_des_numeros():
    assert normaliser_numero_support("+221771234567") == "221771234567"
    assert normaliser_numero_support("221 77 123 45 67") == "221771234567"
    assert normaliser_numero_support("+221-77-123-45-67") == "221771234567"
    assert normaliser_numero_support("0123456789") is None
    assert normaliser_numero_support("123") is None
    assert normaliser_numero_support("+22177ABC4567") is None
    assert normaliser_numero_support(None) is None
    assert normaliser_numero_support("   ") is None


def test_endpoint_construit_les_contacts_et_le_lien_whatsapp(
    client_api, creer_utilisateur, monkeypatch
):
    utilisateur = creer_utilisateur()
    monkeypatch.setenv("SUPPORT_1_NAME", "Support Wave")
    monkeypatch.setenv("SUPPORT_1_PHONE", "+221 77 123 45 67")
    monkeypatch.setenv("SUPPORT_2_NAME", "Support Orange")
    monkeypatch.setenv("SUPPORT_2_PHONE", "0123")  # ignoré
    monkeypatch.setenv("SUPPORT_3_NAME", "Support PayTech")
    monkeypatch.setenv("SUPPORT_3_PHONE", "221781112223")

    client_api.force_login(utilisateur)
    reponse = client_api.get(URL_SUPPORT)

    assert reponse.status_code == 200
    contacts = reponse.json()["contacts"]
    assert [contact["nom"] for contact in contacts] == [
        "Support Wave",
        "Support PayTech",
    ]
    assert contacts[0]["telephone"] == "221771234567"
    assert contacts[0]["lienWhatsApp"].startswith(
        "https://wa.me/221771234567?text="
    )
    assert str(utilisateur.pk) in contacts[0]["lienWhatsApp"]


def test_sans_configuration_la_liste_est_vide(
    client_api, creer_utilisateur, monkeypatch
):
    for index in range(1, 4):
        monkeypatch.delenv(f"SUPPORT_{index}_NAME", raising=False)
        monkeypatch.delenv(f"SUPPORT_{index}_PHONE", raising=False)
    utilisateur = creer_utilisateur()
    client_api.force_login(utilisateur)

    assert client_api.get(URL_SUPPORT).json() == {"contacts": []}


def test_nom_par_defaut_et_trois_contacts(
    client_api, creer_utilisateur, monkeypatch
):
    utilisateur = creer_utilisateur()
    for index in range(1, 4):
        monkeypatch.setenv(f"SUPPORT_{index}_PHONE", f"22177111222{index}")
        monkeypatch.delenv(f"SUPPORT_{index}_NAME", raising=False)

    client_api.force_login(utilisateur)
    contacts = client_api.get(URL_SUPPORT).json()["contacts"]

    assert [contact["nom"] for contact in contacts] == [
        "Support 1",
        "Support 2",
        "Support 3",
    ]
    assert all(
        str(utilisateur.pk) in contact["lienWhatsApp"] for contact in contacts
    )


def test_support_exige_une_session(client_api):
    assert client_api.get(URL_SUPPORT).status_code == 401
