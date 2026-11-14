"""Dedicated rotating Payluk intake keys, bound to the notification row/scope."""

import base64
import json
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def keyring(config):
    try:
        values = json.loads(config.PAYLUK_ENCRYPTION_KEYS.get_secret_value())
        keys = {name: base64.b64decode(raw, validate=True) for name, raw in values.items()}
        if (
            not keys
            or config.PAYLUK_ACTIVE_KEY_ID not in keys
            or any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", name) or len(key) != 32 for name, key in keys.items())
        ):
            raise ValueError()
        return keys
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Payluk intake encryption is unavailable") from None


def seal(raw, aad, config):
    keys = keyring(config)
    nonce = os.urandom(12)
    encrypted = AESGCM(keys[config.PAYLUK_ACTIVE_KEY_ID]).encrypt(nonce, raw, aad.encode())
    return json.dumps({"key": config.PAYLUK_ACTIVE_KEY_ID, "data": base64.b64encode(nonce + encrypted).decode()})


def open_payload(envelope, aad, config):
    try:
        payload = json.loads(envelope)
        raw = base64.b64decode(payload["data"], validate=True)
        return AESGCM(keyring(config)[payload["key"]]).decrypt(raw[:12], raw[12:], aad.encode())
    except Exception:
        raise ValueError("Payluk intake content is unavailable") from None
