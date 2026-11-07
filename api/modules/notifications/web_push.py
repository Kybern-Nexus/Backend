"""Standards-based encrypted Web Push; fixed safe payload and no redirects."""

import asyncio
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from api.v1.app.notifications import push
from api.v1.utils.config import settings


def vapid():
    raw = push.decode(settings.WEB_PUSH_VAPID_PRIVATE_KEY.get_secret_value())
    if len(raw) != 32:
        raise ValueError("Invalid VAPID private key")
    key = ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    if public != push.decode(settings.WEB_PUSH_VAPID_PUBLIC_KEY):
        raise ValueError("VAPID key pair mismatch")
    subject = settings.WEB_PUSH_VAPID_SUBJECT
    parsed = urlsplit(subject)
    if any(ord(c) <= 32 for c in subject) or not (
        (parsed.scheme == "mailto" and "@" in parsed.path and not parsed.query)
        or (
            parsed.scheme == "https"
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        )
    ):
        raise ValueError("Configure a VAPID contact")
    return Vapid(private_key=key)


def configured():
    if not settings.WEB_PUSH_DELIVERY_ENABLED:
        return False
    try:
        vapid()
        push.keyring()
        return True
    except (ValueError, TypeError, AttributeError, push.HTTPException):
        return False


class PushSession(requests.Session):
    def request(self, method, url, **kwargs):
        push.validate_endpoint(url)
        if method.upper() != "POST":
            raise ValueError("Only push submission is supported")
        kwargs["allow_redirects"] = False
        kwargs["verify"] = settings.SERVICE_CA_FILE or True
        return super().request(method, url, **kwargs)


def outcome(status):
    if 200 <= status < 300:
        return "accepted"
    if status in (404, 410):
        return "expired"
    if status == 429 or 500 <= status < 600:
        return "retry"
    return "failed"


def _send(subscription):
    if not configured():
        return "retry"
    try:
        push.SubscriptionInput.model_validate(subscription)
        with PushSession() as session:
            response = webpush(
                subscription_info=subscription,
                data='{"type":"update"}',
                vapid_private_key=vapid(),
                vapid_claims={"sub": settings.WEB_PUSH_VAPID_SUBJECT},
                content_encoding="aes128gcm",
                timeout=settings.IO_TIMEOUT_SECONDS,
                ttl=settings.WEB_PUSH_TTL_SECONDS,
                requests_session=session,
            )
        return outcome(response.status_code)
    except WebPushException as error:
        return (
            outcome(error.response.status_code)
            if error.response is not None
            else "uncertain"
        )
    except (requests.RequestException, OSError, TimeoutError):
        return "uncertain"
    except (ValueError, TypeError):
        return "failed"


async def send(subscription, title, body, delivery_id):
    # No product terms, names, IDs or arbitrary caller copy leave the server.
    return await asyncio.to_thread(_send, subscription)
