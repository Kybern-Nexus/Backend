"""Owned waybill navigation. Never fetch a caller-supplied URL or forward keys."""

import json
from urllib.parse import urlsplit

from . import crypto


def safe_url(value, config):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 4096
        or not value.isascii()
        or any(ord(c) <= 32 for c in value)
        or "\\" in value
    ):
        return None
    try:
        parsed = urlsplit(value)
        allowed = {
            host.lower()
            for host in getattr(config, "SHIPPING_DOCUMENT_ALLOWED_HOSTS", [])
        }
        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or parsed.fragment
            or parsed.port not in {None, 443}
            or parsed.hostname not in allowed
        ):
            return None
    except ValueError:
        return None
    return value


def waybill(row, config):
    from . import booking, service

    if row.state not in {"submitted", "verified"} or row.scope != service.scope(config):
        return None
    field = "latest" if row.encrypted_latest else "response"
    encrypted = row.encrypted_latest or row.encrypted_response
    if not encrypted:
        return None
    data = json.loads(crypto.open_text(encrypted, booking.aad(row, field), config))
    status = data.get("status")
    if isinstance(status, str) and status.strip().lower() in {
        "cancelled",
        "canceled",
        "failed",
        "returned",
    }:
        return None
    source = data.get("source")
    return safe_url(
        data.get("waybill_document")
        or (source.get("waybill_document") if isinstance(source, dict) else None),
        config,
    )
