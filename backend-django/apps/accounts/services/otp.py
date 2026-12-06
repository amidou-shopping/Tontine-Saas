"""Codes OTP et limitation de débit, stockés dans le cache (Redis).

Les clés reproduisent celles de la référence NestJS :

- `otp:<userId>` : code courant, TTL 5 minutes ;
- `otp:last:<userId>` : date du dernier envoi (anti-spam 60 s) ;
- `otp:resend:<userId>` : nombre de renvois sur une heure (max 3) ;
- `otp:attempts:<userId>` : tentatives de vérification (max 5 / 15 min) ;
- `login:attempts:<email>` : tentatives de connexion (max 5 / 15 min).

Le cache est Redis en production et LocMem en test : aucune dépendance à un
service externe pendant la suite pytest.
"""

import secrets
import time

from django.core.cache import cache

from apps.accounts.emails import envoyer_code_verification
from apps.core.api_errors import RequeteInvalide, TropDeRequetes

OTP_TTL_SECONDS = 5 * 60
RESEND_COOLDOWN_SECONDS = 60
RESEND_MAX_PAR_HEURE = 3
VERIFICATION_MAX = 5
VERIFICATION_FENETRE_SECONDS = 15 * 60
LOGIN_MAX = 5
LOGIN_FENETRE_SECONDS = 15 * 60

PREFIXE_OTP = "otp:"
PREFIXE_DERNIER_ENVOI = "otp:last:"
PREFIXE_RENVOIS = "otp:resend:"
PREFIXE_TENTATIVES_OTP = "otp:attempts:"
PREFIXE_TENTATIVES_LOGIN = "login:attempts:"


def _incrementer(cle: str, fenetre_secondes: int) -> int:
    """Incrémente atomiquement un compteur, en posant son TTL au premier coup.

    `cache.incr` de Django est atomique sur Redis ; si la clé a expiré entre
    deux appels (ou avec LocMem), on repart proprement de 1.
    """
    if cache.add(cle, 1, timeout=fenetre_secondes):
        return 1
    try:
        return cache.incr(cle)
    except ValueError:
        cache.set(cle, 1, timeout=fenetre_secondes)
        return 1


def _code_otp() -> str:
    """Code à 6 chiffres issu d'une source cryptographique."""
    return f"{secrets.randbelow(900_000) + 100_000}"


def envoyer_otp(utilisateur, *, est_initial: bool = False) -> None:
    """Génère et envoie un code, en appliquant les limites de renvoi."""
    if not est_initial:
        dernier = cache.get(f"{PREFIXE_DERNIER_ENVOI}{utilisateur.pk}")
        if dernier is not None and time.time() - float(dernier) < RESEND_COOLDOWN_SECONDS:
            raise TropDeRequetes(
                f"Veuillez attendre {RESEND_COOLDOWN_SECONDS} secondes avant "
                "de demander un nouveau code."
            )

        nombre = _incrementer(
            f"{PREFIXE_RENVOIS}{utilisateur.pk}", 60 * 60
        )
        if nombre > RESEND_MAX_PAR_HEURE:
            raise TropDeRequetes(
                "Trop de demandes de code. Réessayez dans une heure."
            )

    code = _code_otp()
    cache.set(f"{PREFIXE_OTP}{utilisateur.pk}", code, OTP_TTL_SECONDS)
    cache.set(
        f"{PREFIXE_DERNIER_ENVOI}{utilisateur.pk}",
        time.time(),
        RESEND_COOLDOWN_SECONDS,
    )
    envoyer_code_verification(utilisateur.email, code)


def verifier_otp(utilisateur_id, code: str) -> None:
    """Vérifie le code et consomme les compteurs en cas de succès.

    Lève `RequeteInvalide` (400) pour un code faux/expiré et `TropDeRequetes`
    (429) après cinq tentatives sur quinze minutes.
    """
    cle_tentatives = f"{PREFIXE_TENTATIVES_OTP}{utilisateur_id}"
    tentatives = _incrementer(cle_tentatives, VERIFICATION_FENETRE_SECONDS)
    if tentatives > VERIFICATION_MAX:
        raise TropDeRequetes(
            "Trop de tentatives incorrectes. Demandez un nouveau code."
        )

    cle_code = f"{PREFIXE_OTP}{utilisateur_id}"
    code_attendu = cache.get(cle_code)
    if not code_attendu:
        raise RequeteInvalide(
            "Code expiré ou introuvable. Demandez un nouveau code."
        )
    if not secrets.compare_digest(str(code_attendu), str(code)):
        raise RequeteInvalide("Code incorrect.")

    cache.delete(cle_code)
    cache.delete(cle_tentatives)
    cache.delete(f"{PREFIXE_RENVOIS}{utilisateur_id}")


def verifier_limite_connexion(email: str) -> None:
    """Comptabilise une tentative de connexion avant vérification du mot de passe."""
    tentatives = _incrementer(
        f"{PREFIXE_TENTATIVES_LOGIN}{email}", LOGIN_FENETRE_SECONDS
    )
    if tentatives > LOGIN_MAX:
        raise TropDeRequetes(
            "Trop de tentatives de connexion. Réessayez dans 15 minutes."
        )


def reinitialiser_limite_connexion(email: str) -> None:
    cache.delete(f"{PREFIXE_TENTATIVES_LOGIN}{email}")
