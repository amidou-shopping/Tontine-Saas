"""Équivalent pytest de `backend/test/signature.util.spec.ts`."""

import hashlib
import hmac
import time

from apps.payments.signature import (
    trouver_signature_header,
    verifier_hmac_sha256,
)

SECRET = "secret-webhook"
CORPS = '{"reference":"tontine:user:1","statut":"SUCCESS"}'
HMAC = hmac.new(SECRET.encode(), CORPS.encode(), hashlib.sha256).hexdigest()


def test_accepte_une_signature_hmac_sur_le_corps_brut():
    maintenant = int(time.time())
    assert verifier_hmac_sha256(CORPS, HMAC, SECRET) is True
    assert verifier_hmac_sha256(CORPS, f"sha256={HMAC}", SECRET) is True
    assert verifier_hmac_sha256(CORPS, f"v1={HMAC}", SECRET) is True
    assert verifier_hmac_sha256(CORPS, f"t={maintenant},v1={HMAC}", SECRET) is True


def test_rejette_une_signature_erronee_absente_ou_sans_secret():
    assert verifier_hmac_sha256(CORPS, "deadbeef", SECRET) is False
    assert verifier_hmac_sha256(CORPS, None, SECRET) is False
    assert verifier_hmac_sha256(CORPS, HMAC, None) is False
    assert verifier_hmac_sha256(CORPS, f"sha256={'a' * 64}", SECRET) is False


def test_rejette_un_corps_modifie():
    assert verifier_hmac_sha256(CORPS + " ", HMAC, SECRET) is False


def test_rejette_un_timestamp_ancien():
    ancien = int(time.time()) - 3600
    assert verifier_hmac_sha256(CORPS, f"t={ancien},v1={HMAC}", SECRET) is False


def test_rejette_un_timestamp_en_ms_trop_ancien():
    ancien_ms = (int(time.time()) - 3600) * 1000
    assert verifier_hmac_sha256(CORPS, f"t={ancien_ms},v1={HMAC}", SECRET) is False


def test_retrouve_le_header_quel_que_soit_son_nom():
    assert trouver_signature_header({"x-signature": HMAC}) == HMAC
    assert trouver_signature_header({"wave-signature": [HMAC]}) == HMAC
    assert trouver_signature_header({"X-Paytech-Signature": HMAC}) == HMAC
    assert trouver_signature_header({}) is None
