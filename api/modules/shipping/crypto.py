"""Dedicated rotating shipping keys; no reuse of payment or chat key material."""

import base64
import json
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def keys(config):
    try:
        entries = json.loads(config.SHIPPING_ENCRYPTION_KEYS.get_secret_value())
        values = {k: base64.b64decode(v, validate=True) for k, v in entries.items()}
        if (
            not values
            or config.SHIPPING_ACTIVE_KEY_ID not in values
            or any(
                not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", k) or len(v) != 32
                for k, v in values.items()
            )
        ):
            raise ValueError()
        return values
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Shipping encryption unavailable") from None


def seal(value, aad, config):
    kid = config.SHIPPING_ACTIVE_KEY_ID
    nonce = os.urandom(12)
    encrypted = AESGCM(keys(config)[kid]).encrypt(nonce, value.encode(), aad.encode())
    return json.dumps(
        {"key": kid, "data": base64.b64encode(nonce + encrypted).decode()}
    )


def open_text(value, aad, config):
    try:
        envelope = json.loads(value)
        data = base64.b64decode(envelope["data"], validate=True)
        return (
            AESGCM(keys(config)[envelope["key"]])
            .decrypt(data[:12], data[12:], aad.encode())
            .decode()
        )
    except Exception:  # noqa: BLE001 -- private decryption failures share one safe error
        raise ValueError("Shipping content unavailable") from None
