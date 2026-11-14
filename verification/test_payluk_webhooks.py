import hashlib
import hmac
import json

import pytest

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_webhooks import InvalidPaylukWebhook, authenticate_staging_notification

CONFIG = StagingConfig("sk_test_synthetic", "pk_test_synthetic")


def body(**changes):
    return json.dumps({"event": "payment.escrow.success", "data": {
        "environment": "test", "merchantId": 42, "private": "bank details", **changes
    }}).encode()


def signed(raw):
    return hmac.new(CONFIG.secret_key.encode(), raw, hashlib.sha512).hexdigest()


def test_raw_bytes_are_verified_before_json_parsing_and_data_is_not_in_repr():
    raw = body()
    result = authenticate_staging_notification(CONFIG, raw, signed(raw), merchant_id=42)
    assert result.event == "payment.escrow.success"
    assert "bank details" not in repr(result)
    assert result.fingerprint == hashlib.sha256(raw).hexdigest()
    with pytest.raises(InvalidPaylukWebhook):
        authenticate_staging_notification(CONFIG, raw + b" ", signed(raw), merchant_id=42)


@pytest.mark.parametrize("signature", ["", "0" * 128, "x" * 128, "0" * 100000])
def test_untrusted_signatures_are_rejected(signature):
    with pytest.raises(InvalidPaylukWebhook):
        authenticate_staging_notification(CONFIG, body(), signature, merchant_id=42)


@pytest.mark.parametrize("raw", [
    body(environment="live"), body(merchantId=43), body(merchantId=True),
    b"[]", b"not JSON", b"x" * 65537,
    b'{"event":"escrow.completed","event":"escrow.ongoing","data":{"environment":"test","merchantId":42}}',
    b'{"event":"escrow.completed","data":{"environment":"test","merchantId":42,"merchantId":43}}',
    b'{"event":"escrow.completed","data":{"environment":"test","merchantId":42,"amount":NaN}}',
])
def test_signed_cross_scope_ambiguous_and_malformed_payloads_are_rejected(raw):
    with pytest.raises(InvalidPaylukWebhook, match="Invalid Payluk notification"):
        authenticate_staging_notification(CONFIG, raw, signed(raw), merchant_id=42)


def test_unknown_signed_event_is_authenticated_without_claiming_payment_success():
    raw = json.dumps({"event": "payment.future_notice.success", "data": {
        "environment": "test", "merchantId": 42,
    }}).encode()
    result = authenticate_staging_notification(CONFIG, raw, signed(raw), merchant_id=42)
    assert not hasattr(result, "payment_confirmed")


def test_discovery_authenticates_signed_scope_without_configuring_it():
    from api.infrastructure.payluk_webhooks import discover_staging_notification
    config = StagingConfig("sk_test_synthetic", "pk_test_synthetic")
    raw = json.dumps({"event": "escrow.ongoing", "data": {"merchantId": 456, "environment": "test"}}).encode()
    sig = hmac.new(config.secret_key.encode(), raw, hashlib.sha512).hexdigest()
    assert discover_staging_notification(config, raw, sig).data["merchantId"] == 456
    with pytest.raises(InvalidPaylukWebhook):
        discover_staging_notification(config, raw.replace(b"456", b"457"), sig)


@pytest.mark.parametrize("merchant,environment", [(True,"test"),(0,"test"),(-1,"test"),(2**63,"test"),("456","test"),(456,"live")])
def test_discovery_rejects_invalid_account_scope_and_live_payloads(merchant, environment):
    from api.infrastructure.payluk_webhooks import discover_staging_notification
    config = StagingConfig("sk_test_synthetic", "pk_test_synthetic")
    raw = json.dumps({"event": "escrow.ongoing", "data": {"merchantId": merchant, "environment": environment}}).encode()
    sig = hmac.new(config.secret_key.encode(), raw, hashlib.sha512).hexdigest()
    with pytest.raises(InvalidPaylukWebhook):
        discover_staging_notification(config, raw, sig)
