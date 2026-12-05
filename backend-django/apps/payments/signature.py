"""Vérification HMAC-SHA256 des webhooks (port de `signature.util.ts`).

La signature porte sur le **corps brut** de la requête, jamais sur un JSON
resérialisé (l'ordre des clés pourrait différer). Formats acceptés :
`<hex>`, `sha256=<hex>`, `v1=<hex>` et `t=<secondes>,v1=<hex>`.
"""

import hashlib
import hmac
import re
import time
from math import isfinite

NOMS_SIGNATURE = (
    "x-signature",
    "wave-signature",
    "x-paytech-signature",
    "signature",
)
MAX_AGE_SECONDS = 5 * 60
_SIGNATURE_HEX = re.compile(r"(?:sha256=|v1=)?[a-f0-9]{64}", re.IGNORECASE)
_TIMESTAMP = re.compile(r"(?:^|,)t=(\d{10,13})(?:,|$)")


def trouver_signature_header(headers):
    """Retourne l'en-tête de signature, quel que soit son nom ou sa casse."""
    if not headers or not hasattr(headers, "items"):
        return None
    normalises = {str(cle).lower(): valeur for cle, valeur in headers.items()}
    for nom in NOMS_SIGNATURE:
        valeur = normalises.get(nom)
        if isinstance(valeur, str):
            return valeur
        if isinstance(valeur, (list, tuple)) and valeur and isinstance(valeur[0], str):
            return valeur[0]
    return None


def _extraire_signatures(header: str) -> list[str]:
    return [
        re.sub(r"^(sha256=|v1=)", "", candidat, flags=re.IGNORECASE).lower()
        for candidat in _SIGNATURE_HEX.findall(header)
    ]


def _extraire_timestamp(header: str) -> int | None:
    correspondance = _TIMESTAMP.search(header)
    if not correspondance:
        return None
    brut = int(correspondance.group(1))
    return brut // 1000 if brut > 10_000_000_000 else brut


def timestamp_ancien(valeur, maintenant: float | None = None) -> bool:
    """Vrai si l'écart dépasse 5 minutes (secondes ou millisecondes)."""
    try:
        nombre = float(valeur)
    except (TypeError, ValueError):
        return False
    if not isfinite(nombre):
        return False
    secondes = nombre / 1000 if nombre > 10_000_000_000 else nombre
    reference = time.time() if maintenant is None else maintenant
    return abs(int(reference) - int(secondes)) > MAX_AGE_SECONDS


def verifier_hmac_sha256(
    raw_body: str, signature_header: str | None, secret: str | None
) -> bool:
    """Vérifie la signature et le timestamp anti-replay de l'en-tête."""
    if not secret or not signature_header:
        return False
    horodatage = _extraire_timestamp(signature_header)
    if horodatage is not None and timestamp_ancien(horodatage):
        return False
    attendu = hmac.new(
        secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    for candidat in _extraire_signatures(signature_header):
        if not re.fullmatch(r"[a-f0-9]{64}", candidat):
            continue
        if hmac.compare_digest(candidat, attendu):
            return True
    return False
