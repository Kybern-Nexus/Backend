"""Authenticate Payluk notifications; never infer settlement from a signature."""

import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal

from api.infrastructure.payluk import PaylukConfig


class InvalidPaylukWebhook(ValueError):
    def __init__(self):
        super().__init__("Invalid Payluk notification")


@dataclass(frozen=True)
class AuthenticatedNotification:
    event: str
    # Both are internal routing/deduplication hints, never public diagnostics.
    data: dict = field(repr=False)
    fingerprint: str = field(repr=False)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidPaylukWebhook()
        result[key] = value
    return result


def _invalid_constant(value):
    raise InvalidPaylukWebhook()


def _authenticate_staging_notification(
    config: PaylukConfig, raw_body: bytes, signature: str, *, merchant_id: int | None, discovery=False,
) -> AuthenticatedNotification:
    """Require raw-byte HMAC, matching staging environment and merchant scope.

    This is not an HTTP handler. Do not acknowledge a callback until it has been
    durably recorded, and use canonical provider lookup before commerce changes.
    Timestamp alone is not a replay fence: delivery retries can be legitimate.
    """
    try:
        if (
            not isinstance(raw_body, bytes)
            or not 0 < len(raw_body) <= 65536
            or not isinstance(signature, str)
            or not re.fullmatch(r"[a-fA-F0-9]{128}", signature)
            or (not discovery and (type(merchant_id) is not int or merchant_id <= 0))
        ):
            raise InvalidPaylukWebhook()
        expected = hmac.new(
            config.secret_key.encode(), raw_body, hashlib.sha512
        ).hexdigest()
        if not hmac.compare_digest(expected, signature.lower()):
            raise InvalidPaylukWebhook()
        payload = json.loads(
            raw_body, object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant, parse_float=Decimal,
        )
        if not isinstance(payload, dict):
            raise InvalidPaylukWebhook()
        data, event = payload.get("data"), payload.get("event")
        if (
            not isinstance(data, dict)
            or data.get("environment") != config.environment
            or type(data.get("merchantId")) is not int
            or not 0 < data["merchantId"] <= 9223372036854775807
            or (not discovery and data["merchantId"] != merchant_id)
            or not isinstance(event, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){1,4}", event)
            or len(event) > 100
        ):
            raise InvalidPaylukWebhook()
        return AuthenticatedNotification(event, data, hashlib.sha256(raw_body).hexdigest())
    except (ValueError, TypeError, RecursionError):
        raise InvalidPaylukWebhook() from None


def authenticate_staging_notification(config, raw_body, signature, *, merchant_id):
    return _authenticate_staging_notification(config, raw_body, signature, merchant_id=merchant_id)


def discover_staging_notification(config, raw_body, signature):
    """Authenticate account identity for review only; never financial authority.

    HMAC is checked before parsing any field. The signed account ID is retained
    as evidence, never assigned to application configuration automatically.
    """
    return _authenticate_staging_notification(config, raw_body, signature, merchant_id=None, discovery=True)
