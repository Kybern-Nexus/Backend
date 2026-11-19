import hashlib
import hmac
import json

import pytest

from api.infrastructure.payluk import PaylukConfig
from api.infrastructure.payluk_webhooks import (
    InvalidPaylukWebhook,
    authenticate_staging_notification,
)


@pytest.mark.parametrize("mode", ["test", "live"])
def test_shared_configuration_and_webhook_scope(mode):
    cfg = PaylukConfig(f"sk_{mode}_synthetic", f"pk_{mode}_synthetic")
    assert cfg.environment == mode
    assert "synthetic" not in repr(cfg)
    expected = "staging.api.payluk.ng" if mode == "test" else "api.payluk.ng"
    assert cfg.base_url == "https://" + expected
    for event_mode in ("test", "live"):
        raw = json.dumps({"event": "escrow.created", "data": {
            "environment": event_mode, "merchantId": 1,
        }}).encode()
        signature = hmac.new(cfg.secret_key.encode(), raw, hashlib.sha512).hexdigest()
        if event_mode == mode:
            assert authenticate_staging_notification(cfg, raw, signature, merchant_id=1).event == "escrow.created"
        else:
            with pytest.raises(InvalidPaylukWebhook):
                authenticate_staging_notification(cfg, raw, signature, merchant_id=1)


@pytest.mark.parametrize("changes", [
    {"public_key": "pk_live_synthetic"},
    {"base_url": "https://api.payluk.ng"},
    {"base_url": "https://staging.api.payluk.ng.evil.example"},
    {"checkout_base_url": "https://live.payluk.ng"},
    {"secret_key": "sk_test_synthetic\n"},
])
def test_rejects_mixed_mode_and_untrusted_destinations(changes):
    values = {"secret_key": "sk_test_synthetic", "public_key": "pk_test_synthetic"}
    with pytest.raises(ValueError):
        PaylukConfig(**(values | changes))


@pytest.mark.parametrize("mode", ["test", "live"])
def test_payment_evidence_uses_the_bound_environment(mode):
    from dataclasses import replace
    from api.infrastructure.payluk_capture import CaptureNeedsReview, validate_capture
    from verification.test_payluk_capture import NOW, fixture

    expected, escrow, transaction = fixture()
    expected = replace(expected, environment=mode)
    escrow["environment"] = transaction["environment"] = mode
    assert validate_capture(expected, escrow, transaction, now=NOW).amount_minor == 120000
    transaction["environment"] = "live" if mode == "test" else "test"
    with pytest.raises(CaptureNeedsReview):
        validate_capture(expected, escrow, transaction, now=NOW)


@pytest.mark.parametrize("mode", ["test", "live"])
def test_wallet_credit_does_not_adopt_another_environment(mode):
    from api.modules.buyer_wallet import contracts
    from verification.test_buyer_wallet_contracts import credit

    data = credit() | {"environment": mode}
    args = dict(token="PY_synthetic", customer_id="b" * 24, expected_minor=1000000,
                environment=mode)
    assert contracts.credit(data, **args)[1] == 980000
    data["environment"] = "live" if mode == "test" else "test"
    with pytest.raises(ValueError):
        contracts.credit(data, **args)
