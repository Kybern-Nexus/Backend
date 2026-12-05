"""Read-only collection evidence; deliberately not an order/payment command.

The caller must supply a backend-owned, durable order/attempt binding and an
accepted quote. This module does not create either, accept browser payment
claims, or call payments.observe. Its result remains evidence until that bridge
is implemented and financial-policy acceptance is recorded.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from api.infrastructure.payluk_api import (
    MAX_MINOR,
    identifier,
    minor_units,
    payment_token,
)


class CaptureNeedsReview(ValueError):
    def __init__(self):
        super().__init__("Payluk payment evidence requires review")


@dataclass(frozen=True, repr=False)
class ExpectedCapture:
    escrow_id: str
    token: str
    buyer_id: str
    seller_id: str
    reference: str
    merchandise_minor: int
    delivery_minor: int
    seller_fee_minor: int
    created_at: datetime
    merchant_id: int
    environment: str = "test"
    settlement_type: str = "STANDARD"

    def __post_init__(self):
        for value in [self.escrow_id, self.buyer_id, self.seller_id]:
            identifier(value)
        payment_token(self.token)
        if (
            self.environment not in {"test", "live"}
            or self.settlement_type not in {"STANDARD", "MILESTONE"}
            or type(self.merchant_id) is not int or not 0 < self.merchant_id <= 9223372036854775807
            or self.buyer_id == self.seller_id
            or not isinstance(self.reference, str)
            or not re.fullmatch(r"mp-[a-f0-9]{32}", self.reference)
            or any(type(value) is not int or not 0 <= value <= MAX_MINOR
                   for value in [self.merchandise_minor, self.delivery_minor, self.seller_fee_minor])
            or self.merchandise_minor <= 0
            or self.merchandise_minor + self.delivery_minor > MAX_MINOR
            or not isinstance(self.created_at, datetime)
            or self.created_at.tzinfo is None or self.created_at.utcoffset() is None
        ):
            raise ValueError("Invalid backend payment binding")


@dataclass(frozen=True)
class CaptureEvidence:
    # Private provider identifiers never appear in repr/logging or public DTOs.
    reference: str = field(repr=False)
    charge_id: str = field(repr=False)
    escrow_id: str = field(repr=False)
    amount_minor: int = field(repr=False)
    funded_at: datetime = field(repr=False)
    currency: str = "NGN"


FUNDED_STATES = {
    "ONGOING": "OPENED", "DISPUTED": "OPENED", "INVESTIGATING": "OPENED",
    "COMPLETED": "CLOSED", "CLAIMED": "CLOSED",
}


def validate_escrow_snapshot(expected, escrow, *, now, allow_pending=False):
    """Validate identity/terms first; None means genuinely not yet funded."""
    try:
        if not isinstance(expected,ExpectedCapture) or not isinstance(escrow,dict):raise CaptureNeedsReview()
        if (
            identifier(escrow.get("id")) != expected.escrow_id
            or escrow.get("paymentToken") != expected.token
            or escrow.get("isSeller") is not True
            or escrow.get("whoPays") != "seller"
            or escrow.get("settlementType") != expected.settlement_type
            or (
                expected.settlement_type == "STANDARD"
                and (type(escrow.get("totalQuantity")) is not int or escrow["totalQuantity"] != 1)
            )
            or (
                expected.settlement_type == "MILESTONE"
                and "totalQuantity" in escrow
                and (type(escrow.get("totalQuantity")) is not int or escrow["totalQuantity"] != 1)
            )
            or not (allow_pending and escrow.get("status")=="PENDING" and escrow.get("state")=="AWAITING_PAYMENT"
                    or escrow.get("status") in FUNDED_STATES and FUNDED_STATES[escrow["status"]]==escrow.get("state"))
            or minor_units(escrow.get("amount")) != expected.merchandise_minor
            or minor_units(escrow.get("additionalFee")) != expected.delivery_minor
            or minor_units(escrow.get("fee")) != expected.seller_fee_minor
        ):
            raise CaptureNeedsReview()
        # Some provider reads omit these fields. When present they must agree
        # with the identities used for the authenticated read requests.
        for data in [escrow]:
            if "environment" in data and data["environment"] != expected.environment:
                raise CaptureNeedsReview()
            if "merchantId" in data and (type(data["merchantId"]) is not int or data["merchantId"] != expected.merchant_id):
                raise CaptureNeedsReview()
        for key, value in [("sellerId", expected.seller_id), ("buyerId", expected.buyer_id)]:
            if key in escrow and escrow[key] != value:
                raise CaptureNeedsReview()
        if allow_pending and escrow.get("status")=="PENDING":return None
        paid = escrow.get("paidAt")
        # Payluk's actual funded escrow represents this as Unix seconds string.
        if not isinstance(paid, str) or not re.fullmatch(r"[0-9]{1,12}", paid):
            raise CaptureNeedsReview()
        funded_at = datetime.fromtimestamp(int(paid), timezone.utc)
        if funded_at < expected.created_at.replace(microsecond=0) or funded_at > now + timedelta(seconds=30):
            raise CaptureNeedsReview()
        return funded_at
    except (ValueError,TypeError,KeyError,OverflowError,OSError):
        raise CaptureNeedsReview() from None


def validate_capture(expected, escrow, transaction, *, now):
    """Validate fresh canonical reads made in the expected seller/buyer scopes.

    A status, signature, matching amount, payment ID or SDK callback alone is
    insufficient. Refunded/split/reversed results require separate reconciliation.
    Late funding is retained as evidence for the existing recovery protocol;
    this validator never turns it into stock or bypasses order expiry.
    """
    try:
        if not isinstance(expected, ExpectedCapture) or not isinstance(escrow, dict) or not isinstance(transaction, dict):
            raise CaptureNeedsReview()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise CaptureNeedsReview()
        funded_at=validate_escrow_snapshot(expected,escrow,now=now)
        if "environment" in transaction and transaction["environment"]!=expected.environment:raise CaptureNeedsReview()
        if "merchantId" in transaction and (type(transaction["merchantId"]) is not int or transaction["merchantId"]!=expected.merchant_id):raise CaptureNeedsReview()
        details = transaction.get("escrowDetails")
        charge = identifier(transaction.get("id"))
        if (
            transaction.get("reference") != expected.reference
            or transaction.get("transactionType") != "escrow"
            or transaction.get("status") != "success"
            or transaction.get("creditType") != "debit"
            or transaction.get("currency") != "NGN"
            or ("customerId" in transaction and transaction["customerId"] != expected.buyer_id)
            or not isinstance(details, dict) or details.get("paymentToken") != expected.token
            or ("escrowId" in details and details["escrowId"] != expected.escrow_id)
            or minor_units(transaction.get("amount")) != expected.merchandise_minor + expected.delivery_minor
            or minor_units(transaction.get("fee")) != 0
        ):
            raise CaptureNeedsReview()
        return CaptureEvidence(expected.reference, charge, expected.escrow_id,
                               expected.merchandise_minor + expected.delivery_minor, funded_at)
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        raise CaptureNeedsReview() from None


async def collect_capture(api, expected, *, now=None):
    """Only GETs, with distinct customer scopes; transport never retries writes.

    Future orchestration must acquire the shared account budget/lease before
    these reads. No HTTP route or worker invokes this collector automatically.
    """
    if not isinstance(expected, ExpectedCapture):
        raise CaptureNeedsReview()
    escrow = await api.escrow(expected.token, customer_id=expected.seller_id)
    transaction = await api.transaction(expected.reference, customer_id=expected.buyer_id)
    return validate_capture(expected, escrow.data, transaction.data, now=now or datetime.now(timezone.utc))
