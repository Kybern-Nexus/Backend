"""Bounded staging transport and exact-money provider reads; no retrying writes."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import json
import re

import httpx

from api.infrastructure.payluk import StagingConfig


MAX_MINOR = 9007199254740991


class PaylukAPIUnavailable(RuntimeError):
    def __init__(self, *, retry_after=60):
        super().__init__("Payluk verification is unavailable")
        self.retry_after = min(3600, max(5, retry_after))


def minor_units(value):
    """Payluk uses naira. Reject floats/bools/rounding instead of guessing kobo."""
    if type(value) not in {str, int, Decimal}:
        raise ValueError("Exact Payluk amount required")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or amount > Decimal(MAX_MINOR) / 100:
            raise ValueError()
        if amount != amount.quantize(Decimal("0.01")):
            raise ValueError()
        return int(amount * 100)
    except (ValueError, InvalidOperation):
        raise ValueError("Exact Payluk amount required") from None


def major_units(value):
    if type(value) is not int or not 0 <= value <= MAX_MINOR:
        raise ValueError("Integer kobo required")
    return f"{value // 100}.{value % 100:02d}"


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]{24}", value):
        raise ValueError("Invalid provider reference")
    return value


def payment_token(value):
    if not isinstance(value, str) or not re.fullmatch(r"PY_[a-zA-Z0-9_-]{4,100}", value):
        raise ValueError("Invalid provider reference")
    return value


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous provider response")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("Invalid provider number")


@dataclass(frozen=True)
class CanonicalRecord:
    data: dict = field(repr=False)


class StagingAPI:
    def __init__(self, config: StagingConfig, *, transport=None):
        self.client = httpx.AsyncClient(
            base_url=config.base_url.rstrip("/"),
            headers={"Authorization": "Bearer " + config.secret_key, "Accept": "application/json"},
            timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
            transport=transport,
        )

    async def close(self):
        await self.client.aclose()

    async def _request(self, method, path, *, customer_id=None, **kwargs):
        headers = {"customer-id": identifier(customer_id)} if customer_id else {}
        if kwargs.pop('json_content', False):
            headers['Content-Type'] = 'application/json'
        try:
            async with self.client.stream(method, path, headers=headers, **kwargs) as response:
                if response.status_code not in {200, 201}:
                    try:
                        retry = int(response.headers.get("retry-after", "60"))
                    except ValueError:
                        retry = 60
                    raise PaylukAPIUnavailable(retry_after=retry)
                raw = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if len(raw) + len(chunk) > 262144:
                        raise PaylukAPIUnavailable()
                    raw.extend(chunk)
                payload = json.loads(raw, parse_float=Decimal, parse_constant=invalid_constant, object_pairs_hook=unique_object)
                if not isinstance(payload, dict) or type(payload.get("status")) is not int or payload["status"] not in {200, 201} or "data" not in payload:
                    raise PaylukAPIUnavailable()
                return payload["data"]
        except (httpx.HTTPError, ValueError, RecursionError):
            raise PaylukAPIUnavailable() from None

    async def escrow(self, token, *, customer_id=None):
        data = await self._request("GET", "/v1/escrow/verify/" + payment_token(token), customer_id=customer_id)
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def transaction(self, reference, *, customer_id=None):
        if not isinstance(reference, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", reference):
            raise ValueError("Invalid provider reference")
        path = "/v1/payment/history" if customer_id else "/v1/merchant/transactions"
        data = await self._request("GET", path, customer_id=customer_id, params={"reference": reference})
        # The filtered API contract returns a flat array, never the first item
        # from an unfiltered page. Zero/multiple matches are uncertainty.
        if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict) or data[0].get("reference") != reference:
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data[0])

    async def create_standard(self, *, seller_id, amount_minor, purpose, max_delivery_days=7):
        """Low-level staging contract probe. Caller commits its create fence first.

        This alone is not an accepted MartsPlaza checkout quote or funds adapter.
        """
        if type(amount_minor) is not int or amount_minor < 100000 or amount_minor > MAX_MINOR:
            raise ValueError("Standard escrow amount is below the provider minimum")
        if not isinstance(purpose, str) or not 1 <= len(purpose) <= 120 or type(max_delivery_days) is not int or not 1 <= max_delivery_days <= 365:
            raise ValueError("Invalid escrow terms")
        fields = {"amount": major_units(amount_minor), "purpose": purpose, "whoPays": "seller",
                  "maxDelivery": str(max_delivery_days), "deliveryTimeline": "days", "totalQuantity": "1"}
        data = await self._request("POST", "/v1/escrow/create", customer_id=seller_id,
                                   files={name: (None, value) for name, value in fields.items()})
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)
