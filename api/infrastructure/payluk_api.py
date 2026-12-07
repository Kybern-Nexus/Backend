"""Bounded provider transport and exact-money provider reads; no retrying writes."""

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import httpx

from api.infrastructure.payluk import PaylukConfig

MAX_MINOR = 9007199254740991


class PaylukAPIUnavailable(RuntimeError):
    def __init__(self, *, retry_after=60):
        super().__init__("Payluk verification is unavailable")
        self.retry_after = min(3600, max(5, retry_after))


class PaylukAPIRetryable(PaylukAPIUnavailable):
    """Definitive pre-write rejection (423 Locked / 429 Rate Limit); safe to retry."""

    pass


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
    def __init__(self, config: PaylukConfig, *, transport=None):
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
                    if response.status_code in {423, 429}:
                        raise PaylukAPIRetryable(retry_after=retry)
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
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            items = [item for item in data["data"] if isinstance(item, dict) and item.get("reference") == reference]
        elif isinstance(data, list):
            items = data
        else:
            raise PaylukAPIUnavailable()
        if len(items) != 1 or not isinstance(items[0], dict) or items[0].get("reference") != reference:
            raise PaylukAPIUnavailable()
        return CanonicalRecord(items[0])

    async def escrow_credit(self, token, *, customer_id, created_at):
        """Bounded customer-scoped history read; credit references differ from funding."""
        token = payment_token(token)
        cid = identifier(customer_id)
        paginated_fallback = False
        try:
            data = await self._request(
                "GET", "/v1/payment/history", customer_id=cid,
                params={"fromDate": created_at.date().isoformat(), "type": "escrow"},
            )
        except PaylukAPIUnavailable:
            # Payluk staging currently rejects fromDate with 400 and returns paginated data without it.
            paginated_fallback = True
            data = await self._request(
                "GET", "/v1/payment/history", customer_id=cid,
                params={"type": "escrow"},
            )
        if paginated_fallback and isinstance(data, dict) and isinstance(data.get("data"), list):
            data = data["data"]
        if not isinstance(data, list) or len(data) > 10000:
            raise PaylukAPIUnavailable()
        matches = [row for row in data if isinstance(row, dict)
                   and row.get("transactionType") == "escrow"
                   and row.get("creditType") == "credit"
                   and isinstance(row.get("escrowDetails"), dict)
                   and row["escrowDetails"].get("paymentToken") == token]
        if len(matches) != 1:
            raise PaylukAPIUnavailable()
        return CanonicalRecord(matches[0])

    async def create_standard(
        self,
        *,
        seller_id,
        amount_minor,
        purpose,
        max_delivery_days=7,
        additional_fee_minor: int = 0,
    ):
        """Low-level staging contract probe. Caller commits its create fence first.

        This alone is not an accepted MartsPlaza checkout quote or funds adapter.
        """
        if type(amount_minor) is not int or amount_minor < 100000 or amount_minor > MAX_MINOR:
            raise ValueError("Standard escrow amount is below the provider minimum")
        if type(additional_fee_minor) is not int or not 0 <= additional_fee_minor <= MAX_MINOR:
            raise ValueError("Invalid additional fee amount")
        if not isinstance(purpose, str) or not 1 <= len(purpose) <= 120 or type(max_delivery_days) is not int or not 1 <= max_delivery_days <= 365:
            raise ValueError("Invalid escrow terms")
        fields = {"amount": major_units(amount_minor), "purpose": purpose, "whoPays": "seller",
                  "maxDelivery": str(max_delivery_days), "deliveryTimeline": "days", "totalQuantity": "1"}
        data = await self._request("POST", "/v1/escrow/create", customer_id=seller_id,
                                   files={name: (None, value) for name, value in fields.items()})
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def set_additional_fee(self, token: str, additional_fee_minor: int):
        """Attach optional delivery fee to an unpaid standard escrow (no customer-id)."""
        if type(additional_fee_minor) is not int or not 0 < additional_fee_minor <= MAX_MINOR:
            raise ValueError("Invalid additional fee amount")
        from api.infrastructure.payluk_json import canonical

        payload = {"additionalFee": Decimal(major_units(additional_fee_minor))}
        data = await self._request(
            "PUT",
            "/v1/escrow/additional-fee/" + payment_token(token),
            content=canonical(payload).encode(),
            json_content=True,
        )
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def confirm_delivery(self, escrow_id, *, buyer_id):
        """Buyer confirms delivery on a standard escrow, releasing funds to seller."""
        data = await self._request(
            "POST",
            "/v1/escrow/confirm-payment/" + identifier(escrow_id),
            customer_id=identifier(buyer_id),
        )
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def claim_funds(self, token, *, seller_id):
        """Seller claims funds without buyer confirmation after delivery window + 24h."""
        data = await self._request(
            "GET",
            "/v1/escrow/claim-funds/" + payment_token(token),
            customer_id=identifier(seller_id),
        )
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def resolve_dispute(
        self,
        escrow_id,
        *,
        status: str,
        resolution: str,
        seller_amount_minor: int | None = None,
        buyer_amount_minor: int | None = None,
        additional_fee_refundable: bool = True,
    ):
        """Merchant super-admin resolves dispute: COMPLETED, REFUNDED, or SPLIT."""
        if status not in {"COMPLETED", "REFUNDED", "SPLIT"}:
            raise ValueError("Invalid dispute resolution status")
        if not isinstance(resolution, str) or not 1 <= len(resolution) <= 500:
            raise ValueError("Invalid dispute resolution note")
        fields = {
            "resolution": resolution,
            "status": status,
            "additionalFeeRefundable": "true" if additional_fee_refundable else "false",
        }
        if status == "SPLIT":
            if seller_amount_minor is None or buyer_amount_minor is None:
                raise ValueError("Split dispute resolution requires seller and buyer amounts")
            fields["sellerAmount"] = major_units(seller_amount_minor)
            fields["buyerAmount"] = major_units(buyer_amount_minor)
        data = await self._request(
            "POST",
            "/v1/escrow/dispute/resolve/" + identifier(escrow_id),
            files={k: (None, str(v)) for k, v in fields.items()},
        )
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def create_withdrawal(
        self,
        *,
        customer_id: str,
        amount_minor: int,
        bank_code: str,
        account_number: str,
        account_name: str,
        bank_name: str = "Bank",
        reference: str | None = None,
    ):
        """Customer initiates payout/withdrawal to Nigerian bank account."""
        from uuid import uuid4
        from api.infrastructure.payluk_json import canonical
        ref = reference or f"WD_{uuid4().hex[:16]}"
        payload = {
            "amount": Decimal(major_units(amount_minor)),
            "reference": ref,
            "transactionType": "withdrawal",
            "currency": "NGN",
            "withdrawalDetails": {
                "bankCode": bank_code,
                "accountNumber": account_number,
                "accountName": account_name,
                "bankName": bank_name,
            },
        }
        data = await self._request(
            "POST",
            "/v1/payment/create-intent",
            customer_id=identifier(customer_id),
            content=canonical(payload).encode(),
            json_content=True,
        )
        if not isinstance(data, dict):
            raise PaylukAPIUnavailable()
        return CanonicalRecord(data)

    async def verify_payment(self, reference: str, *, customer_id: str, otp: str | None = None):
        """Execute/settle a staged payment intent (withdrawal, deposit, etc.)."""
        payload = {"reference": reference}
        if otp:
            payload["otp"] = otp
        data = await self._request(
            "POST",
            "/v1/payment/verify",
            customer_id=identifier(customer_id),
            json=payload,
            json_content=True,
        )
        return CanonicalRecord(data if isinstance(data, dict) else {"raw": data})

