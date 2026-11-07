"""Web Push consent material is bounded and encrypted; no push network traffic."""

import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from pydantic import ValidationError

from api.v1.app.notifications import push


def encoded(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


@pytest.fixture
def push_config(monkeypatch):
    public = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    config = SimpleNamespace(
        WEB_PUSH_REGISTRATION_ENABLED=True,
        WEB_PUSH_VAPID_PUBLIC_KEY=encoded(public),
        WEB_PUSH_ENCRYPTION_KEYS=SimpleNamespace(
            get_secret_value=lambda: json.dumps(
                {"v1": base64.b64encode(b"x" * 32).decode()}
            )
        ),
        WEB_PUSH_ACTIVE_KEY_ID="v1",
        WEB_PUSH_ALLOWED_HOSTS=["fcm.googleapis.com"],
    )
    monkeypatch.setattr(push, "settings", config)
    return config


def body():
    public = (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    return {
        "endpoint": "https://fcm.googleapis.com/fcm/send/synthetic-private-endpoint",
        "keys": {"p256dh": encoded(public), "auth": encoded(b"a" * 16)},
    }


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/push/abc",
        "https://127.0.0.1/push/abc",
        "https://fcm.googleapis.com.evil.test/push/abc",
        "https://fcm.googleapis.com:8443/push/abc",
        "https://private@fcm.googleapis.com/push/abc",
        "https://fcm.googleapis.com/push/abc#fragment",
        "https://fcm.googleapis.com/push/abc\n",
        "https://fcm.googleapis.com/push/\\evil",
    ],
)
def test_push_endpoint_rejects_untrusted_destinations(push_config, endpoint):
    data = body()
    data["endpoint"] = endpoint
    with pytest.raises(ValidationError):
        push.SubscriptionInput.model_validate(data)


def test_encryption_binds_subscription_to_owner_and_session(push_config):
    data = push.SubscriptionInput.model_validate(body())
    row = SimpleNamespace(
        id=uuid4(), user_id=uuid4(), session_id=uuid4(), endpoint_digest="a" * 64
    )
    row.encrypted_subscription = push.seal(row, data)
    assert data.endpoint not in row.encrypted_subscription
    assert data.keys.auth not in row.encrypted_subscription
    assert push.open_subscription(row) == data
    row.session_id = uuid4()
    with pytest.raises(HTTPException):
        push.open_subscription(row)


def test_configuration_fails_closed_and_never_promises_delivery(push_config):
    assert push.configuration()["available"]
    assert not push.configuration()["delivery_available"]
    push_config.WEB_PUSH_REGISTRATION_ENABLED = False
    assert push.configuration() == {
        "available": False,
        "delivery_available": False,
        "public_key": None,
    }


@pytest.mark.parametrize(
    "field,value", [("auth", "bad"), ("p256dh", "not-a-curve-key")]
)
def test_subscription_keys_are_validated(push_config, field, value):
    data = body()
    data["keys"][field] = value
    with pytest.raises(ValidationError):
        push.SubscriptionInput.model_validate(data)
