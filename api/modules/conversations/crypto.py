"""Dedicated rotating AEAD keys; row/store/participant binding prevents substitution."""

import base64
import json
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from api.v1.utils.config import settings


def keys():
    try:
        value = json.loads(
            settings.CONVERSATION_ENCRYPTION_KEYS.get_secret_value() or "{}"
        )
        result = {
            name: base64.b64decode(raw, validate=True) for name, raw in value.items()
        }
        if settings.CONVERSATION_ACTIVE_KEY_ID not in result or any(
            len(key) != 32 for key in result.values()
        ):
            raise ValueError()
        return result
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(503, "Conversation encryption is not configured") from None


def seal(text, aad):
    available = keys()
    kid = settings.CONVERSATION_ACTIVE_KEY_ID
    nonce = os.urandom(12)
    raw = AESGCM(available[kid]).encrypt(nonce, text.encode(), aad.encode())
    return json.dumps(
        {"key": kid, "data": base64.b64encode(nonce + raw).decode()},
        separators=(",", ":"),
    )


def open_text(value, aad):
    try:
        envelope = json.loads(value)
        raw = base64.b64decode(envelope["data"], validate=True)
        key = keys()[envelope["key"]]
        return AESGCM(key).decrypt(raw[:12], raw[12:], aad.encode()).decode()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            503, "Conversation content is temporarily unavailable"
        ) from None


def binding(conversation, ident, kind, author=""):
    return f"v1:{conversation.store_id}:{conversation.buyer_id}:{conversation.id}:{ident}:{kind}:{author}"
