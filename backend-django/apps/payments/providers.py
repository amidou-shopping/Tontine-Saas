"""Clients de paiement et vérification des webhooks.

Les passerelles ne sont pas appelées en HTTP : comme dans le backend NestJS de
référence, l'initiation produit une référence externe simulée. Le mode `live`
se distingue par la création d'un `PendingPayment` confirmé uniquement par un
webhook HMAC (jamais par le retour navigateur).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass

from django.conf import settings

from apps.core.api_errors import RequeteInvalide
from apps.payments.models import PaymentProvider
from apps.payments.signature import verifier_hmac_sha256

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InitiationPaiement:
    reference_externe: str
    lien_paiement: str


class ProviderSimule:
    """Initiation déterministe par préfixe, sans appel réseau."""

    def __init__(self, nom: str, prefixe: str, domaine: str, secret_setting: str):
        self.nom = nom
        self.prefixe = prefixe
        self.domaine = domaine
        self.secret_setting = secret_setting

    @property
    def secret(self) -> str:
        """Relu à chaque webhook pour permettre une rotation sans redémarrage."""
        return getattr(settings, self.secret_setting, "") or ""

    def initier_paiement(
        self, montant: int, telephone: str, reference_interne: str
    ) -> InitiationPaiement:
        reference_externe = f"{self.prefixe}_{uuid.uuid4()}"
        logger.info(
            "Paiement %s initié (montant=%d FCFA, référence=%s)",
            self.nom,
            montant,
            reference_interne,
        )
        return InitiationPaiement(
            reference_externe=reference_externe,
            lien_paiement=f"https://{self.domaine}/simulated/{reference_externe}",
        )

    def verifier_signature(
        self, raw_body: str, signature_header: str | None, payload=None
    ) -> bool:
        return verifier_hmac_sha256(raw_body, signature_header, self.secret)


class ProviderPaytech(ProviderSimule):
    """PayTech (et PayDunya) exige en plus le empreinte de la clé API."""

    def verifier_signature(
        self, raw_body: str, signature_header: str | None, payload=None
    ) -> bool:
        if isinstance(payload, dict) and payload.get("api_key_sha256"):
            empreinte = hashlib.sha256(
                (settings.PAYTECH_API_KEY or "").encode("utf-8")
            ).hexdigest()
            if payload["api_key_sha256"] != empreinte:
                return False
        return verifier_hmac_sha256(raw_body, signature_header, self.secret)


def _construire_providers() -> dict[str, ProviderSimule]:
    return {
        PaymentProvider.WAVE: ProviderSimule(
            "WAVE", "wave_sim", "pay.wave.com", "WAVE_WEBHOOK_SECRET"
        ),
        PaymentProvider.ORANGE_MONEY: ProviderSimule(
            "ORANGE_MONEY",
            "om_sim",
            "webpayment.orange-money.com",
            "ORANGE_MONEY_WEBHOOK_SECRET",
        ),
        PaymentProvider.PAYTECH: ProviderPaytech(
            "PAYTECH", "paytech_sim", "paytech.sn", "PAYTECH_API_SECRET"
        ),
        PaymentProvider.PAYDUNYA: ProviderPaytech(
            "PAYDUNYA", "paydunya_sim", "paydunya.com", "PAYTECH_API_SECRET"
        ),
    }


PROVIDERS = _construire_providers()


def obtenir_provider(nom: str) -> ProviderSimule:
    """Normalise le nom et refuse tout provider non supporté (400)."""
    provider = PROVIDERS.get(str(nom).upper())
    if provider is None:
        raise RequeteInvalide(f'Provider de paiement "{nom}" non supporté.')
    return provider
