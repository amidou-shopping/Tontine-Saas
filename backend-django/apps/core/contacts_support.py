"""Contacts du support et liens WhatsApp (port de `contacts-support.util.ts`).

Les numéros viennent exclusivement de l'environnement
(`SUPPORT_1..3_NAME` / `SUPPORT_1..3_PHONE`). Aucun numéro réel n'est stocké
dans le dépôt et un numéro invalide est ignoré pour ne jamais produire un lien
cassé.
"""

import os
from urllib.parse import quote

MESSAGE_SUPPORT = (
    "Bonjour, je sollicite l'assistance de la plateforme Tontine SaaS. "
    "Mon identifiant utilisateur est : {identifiant}."
)


def normaliser_numero_support(valeur: str | None) -> str | None:
    """Nettoie un numéro international E.164 saisi sans le `+`.

    Un `+` saisi par erreur est toléré et retiré. Les espaces, points, tirets
    et parenthèses sont supprimés. Retourne `None` si le résultat n'est pas un
    numéro international plausible (8 à 15 chiffres, premier chiffre non nul).
    """
    brut = (valeur or "").strip()
    if not brut:
        return None
    sans_plus = brut[1:] if brut.startswith("+") else brut
    for caractere in (" ", ".", "-", "(", ")"):
        sans_plus = sans_plus.replace(caractere, "")
    if not sans_plus.isdigit():
        return None
    if len(sans_plus) < 8 or len(sans_plus) > 15 or sans_plus.startswith("0"):
        return None
    return sans_plus


def lire_contacts_support(identifiant_utilisateur) -> list[dict]:
    """Construit les contacts configurés et leurs liens WhatsApp."""
    message = MESSAGE_SUPPORT.format(identifiant=identifiant_utilisateur)
    # `encodeURIComponent` laisse ces caractères non encodés ; on aligne le
    # lien sur le comportement du frontend existant.
    texte = quote(message, safe="!~*'()")

    contacts: list[dict] = []
    for index in range(1, 4):
        telephone = normaliser_numero_support(
            os.environ.get(f"SUPPORT_{index}_PHONE")
        )
        if not telephone:
            continue
        nom = (os.environ.get(f"SUPPORT_{index}_NAME") or "").strip()
        contacts.append(
            {
                "nom": nom or f"Support {index}",
                "telephone": telephone,
                "lienWhatsApp": f"https://wa.me/{telephone}?text={texte}",
            }
        )
    return contacts
