"""Encrypted push transport and durable, session-scoped dispatch; no live push."""

# ruff: noqa: F811
import asyncio
import base64
import json
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import http_ece
import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr
from sqlalchemy import delete, select

from api.infrastructure.identity.models import BrowserSession
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.notifications import runner, web_push
from api.modules.notifications.models import PushDelivery
from api.v1.app.notifications import push
from api.v1.utils.config import settings
from verification.test_conversations import catalog, chat, identity, work  # noqa: F401
from verification.test_notification_delivery import notices, prepared  # noqa: F401
from verification.test_push_subscriptions import encoded


@pytest.fixture
def push_keys(monkeypatch):
    server = ec.generate_private_key(ec.SECP256R1())
    client = ec.generate_private_key(ec.SECP256R1())
    public = server.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    for name, value in {
        "WEB_PUSH_REGISTRATION_ENABLED": True,
        "WEB_PUSH_DELIVERY_ENABLED": True,
        "WEB_PUSH_VAPID_PRIVATE_KEY": SecretStr(
            encoded(server.private_numbers().private_value.to_bytes(32, "big"))
        ),
        "WEB_PUSH_VAPID_PUBLIC_KEY": encoded(public),
        "WEB_PUSH_VAPID_SUBJECT": "mailto:updates@example.test",
        "WEB_PUSH_ENCRYPTION_KEYS": SecretStr(
            json.dumps({"v1": base64.b64encode(b"x" * 32).decode()})
        ),
    }.items():
        monkeypatch.setattr(settings, name, value)
    subscription = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/synthetic-push-" + uuid4().hex,
        "keys": {
            "auth": encoded(b"a" * 16),
            "p256dh": encoded(
                client.public_key().public_bytes(
                    serialization.Encoding.X962,
                    serialization.PublicFormat.UncompressedPoint,
                )
            ),
        },
    }
    return subscription, client


@pytest.mark.parametrize(
    "status,expected",
    [
        (201, "accepted"),
        (202, "accepted"),
        (404, "expired"),
        (410, "expired"),
        (429, "retry"),
        (503, "retry"),
        (302, "failed"),
        (403, "failed"),
    ],
)
def test_real_webpush_encryption_and_no_redirects(
    push_keys, monkeypatch, status, expected
):
    subscription, client = push_keys
    calls = []

    def request(session, method, url, **kwargs):
        calls.append((method, url, kwargs))
        response = requests.Response()
        response.status_code = status
        response._content = b""
        response.headers["Location"] = "http://127.0.0.1/private"
        return response

    monkeypatch.setattr(requests.sessions.Session, "request", request)
    assert (
        asyncio.run(
            web_push.send(subscription, "PRIVATE TITLE", "PRIVATE PRICE", uuid4())
        )
        == expected
    )
    assert len(calls) == 1
    method, url, options = calls[0]
    assert method.upper() == "POST" and url == subscription["endpoint"]
    assert options["allow_redirects"] is False and options["verify"]
    clear = http_ece.decrypt(
        options["data"], private_key=client, auth_secret=b"a" * 16, version="aes128gcm"
    )
    assert clear == b'{"type":"update"}'
    assert "PRIVATE" not in str(options)


def test_vapid_pair_mismatch_fails_closed(push_keys, monkeypatch):
    monkeypatch.setattr(
        settings, "WEB_PUSH_VAPID_PUBLIC_KEY", push_keys[0]["keys"]["p256dh"]
    )
    assert not web_push.configured()
    assert not push.configuration()["delivery_available"]


@pytest.fixture
def ready_push(notices, push_keys):
    factory, _, buyer, *_ = notices
    sid = uuid4()
    now = utcnow()
    with factory.begin() as db:
        db.add(
            BrowserSession(
                id=sid,
                user_id=buyer,
                authenticated_at=now,
                created_at=now,
                expires_at=now + timedelta(days=1),
                idle_expires_at=now + timedelta(hours=1),
                strength="password",
            )
        )
        db.flush()
        push.subscribe(
            db, buyer, sid, push.SubscriptionInput.model_validate(push_keys[0])
        )
        sub_id = db.scalar(
            select(push.PushSubscription.id).where(
                push.PushSubscription.session_id == sid
            )
        )
    try:
        _, source, _, _ = prepared(notices)
        with factory() as db:
            row = db.scalar(select(PushDelivery).where(PushDelivery.event_id == source))
            event_id = db.scalar(
                select(OutboxEvent.id).where(
                    OutboxEvent.event_type == "notifications.push",
                    OutboxEvent.refs["delivery_id"].astext == str(row.id),
                )
            )
            yield factory, sid, sub_id, row.id, event_id
    finally:
        with factory.begin() as db:
            db.execute(
                delete(push.PushSubscription).where(
                    push.PushSubscription.session_id == sid
                )
            )
            db.execute(delete(BrowserSession).where(BrowserSession.id == sid))


@pytest.mark.integration
def test_push_redelivery_does_not_resend(ready_push):
    factory, _, _, ident, event = ready_push
    send = AsyncMock(return_value="accepted")
    assert asyncio.run(runner.process_event(factory, event, adapter=send)) == "accepted"
    assert asyncio.run(runner.process_event(factory, event, adapter=send)) == "accepted"
    send.assert_awaited_once()
    with factory() as db:
        assert db.get(PushDelivery, ident).attempts == 1


@pytest.mark.integration
@pytest.mark.parametrize(
    "kind", ["revoked", "expired", "idle_expired", "stale_subscription"]
)
def test_revoked_browser_session_suppresses_push(ready_push, kind):
    factory, sid, _, _, event = ready_push
    with factory.begin() as db:
        session = db.get(BrowserSession, sid)
        if kind == "revoked":
            session.revoked_at = utcnow()
        elif kind == "expired":
            session.expires_at = utcnow() - timedelta(seconds=1)
        elif kind == "idle_expired":
            session.idle_expires_at = utcnow() - timedelta(seconds=1)
        else:
            db.get(push.PushSubscription, ready_push[2]).updated_at = (
                utcnow()
                - timedelta(days=settings.WEB_PUSH_SUBSCRIPTION_MAX_AGE_DAYS + 1)
            )
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, event, adapter=send)) == "suppressed"
    )
    send.assert_not_awaited()


@pytest.mark.integration
def test_gone_subscription_removed_without_losing_delivery_history(ready_push):
    factory, _, sub, ident, event = ready_push
    assert (
        asyncio.run(
            runner.process_event(
                factory, event, adapter=AsyncMock(return_value="expired")
            )
        )
        == "suppressed"
    )
    with factory() as db:
        assert db.get(push.PushSubscription, sub) is None
        row = db.get(PushDelivery, ident)
        assert row and row.subscription_id is None and row.attempts == 1


@pytest.mark.integration
def test_late_gone_response_does_not_remove_renewed_subscription(ready_push):
    factory, _, sub, _, event = ready_push

    async def send(*args):
        with factory.begin() as db:
            db.get(push.PushSubscription, sub).updated_at = utcnow() + timedelta(
                seconds=1
            )
        return "expired"

    assert (
        asyncio.run(runner.process_event(factory, event, adapter=send)) == "suppressed"
    )
    with factory() as db:
        assert db.get(push.PushSubscription, sub) is not None


@pytest.mark.integration
def test_push_backoff_and_retry(ready_push):
    factory, _, _, ident, event = ready_push
    now = utcnow()
    send = AsyncMock(side_effect=["retry", "accepted"])
    assert (
        asyncio.run(runner.process_event(factory, event, adapter=send, now=now))
        == "queued"
    )
    assert (
        asyncio.run(runner.process_event(factory, event, adapter=send, now=now))
        == "scheduled"
    )
    assert (
        asyncio.run(
            runner.process_event(
                factory,
                event,
                adapter=send,
                now=now
                + timedelta(seconds=settings.NOTIFICATION_PUSH_RETRY_SECONDS + 1),
            )
        )
        == "accepted"
    )
    with factory() as db:
        assert db.get(PushDelivery, ident).attempts == 2


@pytest.mark.integration
def test_reset_subscription_cancels_queued_push(ready_push):
    factory, sid, sub, _, event = ready_push
    with factory.begin() as db:
        user_id = db.get(push.PushSubscription, sub).user_id
        push.unsubscribe(db, user_id, sid)
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, event, adapter=send)) == "suppressed"
    )
    send.assert_not_awaited()


def test_transport_loss_is_uncertain(push_keys, monkeypatch):
    def fail(*args, **kwargs):
        raise requests.Timeout("PRIVATE ENDPOINT")

    monkeypatch.setattr(requests.sessions.Session, "request", fail)
    assert (
        asyncio.run(web_push.send(push_keys[0], "Safe", "Safe", uuid4())) == "uncertain"
    )


def test_key_generator_creates_private_valid_pair_and_refuses_overwrite(
    tmp_path, monkeypatch
):
    import subprocess
    import sys
    from pathlib import Path

    from dotenv import dotenv_values

    target = tmp_path / ".env.push"
    command = [
        sys.executable,
        str(
            Path(__file__).resolve().parents[1] / "scripts/generate_web_push_config.py"
        ),
        "--subject",
        "mailto:updates@example.test",
        "--output",
        str(target),
    ]
    first = subprocess.run(command, capture_output=True, text=True, check=False)
    assert first.returncode == 0
    content = target.read_text()
    config = dotenv_values(target)
    assert target.stat().st_mode & 0o777 == 0o600
    for name in ("WEB_PUSH_VAPID_PRIVATE_KEY", "WEB_PUSH_ENCRYPTION_KEYS"):
        monkeypatch.setattr(settings, name, SecretStr(config["MP_" + name]))
        assert config["MP_" + name] not in first.stdout + first.stderr
    monkeypatch.setattr(
        settings, "WEB_PUSH_VAPID_PUBLIC_KEY", config["MP_WEB_PUSH_VAPID_PUBLIC_KEY"]
    )
    monkeypatch.setattr(
        settings, "WEB_PUSH_VAPID_SUBJECT", config["MP_WEB_PUSH_VAPID_SUBJECT"]
    )
    monkeypatch.setattr(settings, "WEB_PUSH_DELIVERY_ENABLED", True)
    assert web_push.configured()
    assert subprocess.run(command, capture_output=True, check=False).returncode != 0
    assert target.read_text() == content
