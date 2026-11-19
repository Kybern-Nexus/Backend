"""Official SDK session contract on the checkout host: publishable key only."""

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from api.infrastructure.payluk_api import (
    identifier,
    invalid_constant,
    payment_token,
    unique_object,
)


class CheckoutUnavailable(RuntimeError):
    def __init__(self, code="checkout_unavailable"):
        super().__init__("Payluk checkout is unavailable")
        self.code = code


@dataclass(frozen=True)
class CheckoutSession:
    session: str = field(repr=False)


def return_origin_scope(return_origin):
    origin = urlsplit(return_origin)
    if (
        not origin.hostname or origin.username or origin.password
        or origin.path not in {"", "/"} or origin.query or origin.fragment
        or not (origin.scheme == "https" or origin.scheme == "http" and origin.hostname in {"localhost", "127.0.0.1", "::1"})
    ):
        raise ValueError("Invalid checkout return origin")
    return (origin.scheme, origin.hostname, origin.port or (443 if origin.scheme == "https" else 80))


class StagingCheckout:
    def __init__(self, config, *, return_origin, transport=None):
        # StagingConfig has validated the key/environment. Never reuse the
        # merchant API client: its Authorization header contains the secret key.
        self.public_key = config.public_key
        self.return_origin = return_origin_scope(return_origin)
        self.client = httpx.AsyncClient(
            base_url=config.checkout_base_url.rstrip("/"), follow_redirects=False,
            timeout=httpx.Timeout(20, connect=5), transport=transport,
        )

    async def close(self):
        await self.client.aclose()

    async def create_session(self, *, token, buyer_id, reference, redirect_url):
        payment_token(token)
        identifier(buyer_id)
        if not isinstance(reference, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", reference):
            raise ValueError("Invalid checkout reference")
        destination = urlsplit(redirect_url)
        if (
            not destination.hostname or destination.username or destination.password
            or destination.fragment
            or not (destination.scheme == "https" or destination.scheme == "http" and destination.hostname in {"localhost", "127.0.0.1", "::1"})
            or (destination.scheme, destination.hostname, destination.port or (443 if destination.scheme == "https" else 80)) != self.return_origin
        ):
            raise ValueError("Invalid checkout return URL")
        try:
            async with self.client.stream("POST", "/v1/checkout/session", json={
                "paymentToken": token, "customerId": buyer_id, "reference": reference,
                "redirectUrl": redirect_url, "publicKey": self.public_key,
            }) as response:
                raw = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if len(raw) + len(chunk) > 65536:
                        raise CheckoutUnavailable()
                    raw.extend(chunk)
                payload = json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant)
                if response.status_code == 400 and isinstance(payload, dict) and payload.get("message") == "Merchant account is not active":
                    raise CheckoutUnavailable("merchant_inactive")
                if response.status_code not in {200, 201} or not isinstance(payload, dict):
                    raise CheckoutUnavailable()
                session = payload.get("session")
                if not isinstance(session, str) or not 1 <= len(session) <= 16384:
                    raise CheckoutUnavailable()
                return CheckoutSession(session)
        except (httpx.HTTPError, ValueError, RecursionError):
            raise CheckoutUnavailable() from None
