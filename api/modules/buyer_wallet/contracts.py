"""Strict Payluk wallet facts. No balance response can manufacture a refund."""

from hashlib import sha256

from api.infrastructure.payluk_api import identifier, minor_units
from api.infrastructure.payluk_json import canonical


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def credit(
    data, *, token, customer_id, expected_minor, merchant_id=None, environment="test"
):
    """Only the exact successful escrow credit is spendable; fee is not cash."""
    if environment not in {"test", "live"} or not isinstance(data, dict):
        raise ValueError("Invalid wallet credit")
    ident = identifier(data.get("id"))
    details = data.get("escrowDetails")
    if (
        not isinstance(details, dict)
        or details.get("paymentToken") != token
        or data.get("transactionType") != "escrow"
        or data.get("creditType") != "credit"
        or data.get("status") != "success"
        or data.get("currency") != "NGN"
        or ("environment" in data and data["environment"] != environment)
        or ("merchantId" in data and data["merchantId"] != merchant_id)
        or data.get("customerId", customer_id) != customer_id
    ):
        raise ValueError("Unmatched wallet credit")
    amount = minor_units(data.get("amount"))
    if not 0 < amount <= expected_minor:
        raise ValueError("Unexpected wallet credit amount")
    return ident, amount


def withdrawal(
    data,
    *,
    reference,
    customer_id,
    bank,
    amount_minor,
    provider_id=None,
    fee_minor=None,
    merchant_id=None,
    environment="test",
):
    if environment not in {"test", "live"} or not isinstance(data, dict):
        raise ValueError("Invalid withdrawal evidence")
    ident = identifier(data.get("id"))
    details = data.get("withdrawalDetails")
    if (
        data.get("reference") != reference
        or data.get("transactionType") != "withdrawal"
        or data.get("creditType") != "debit"
        or data.get("currency") != "NGN"
        or ("environment" in data and data["environment"] != environment)
        or ("merchantId" in data and data["merchantId"] != merchant_id)
        or data.get("customerId", customer_id) != customer_id
        or provider_id is not None
        and ident != provider_id
        or not isinstance(details, dict)
        or any(
            details.get(k) != bank[k]
            for k in ("accountNumber", "accountName", "bankCode", "bankName")
        )
        or minor_units(data.get("amount")) != amount_minor
    ):
        raise ValueError("Unmatched withdrawal evidence")
    fee = minor_units(data.get("fee"))
    if fee_minor is not None and fee != fee_minor:
        raise ValueError("Withdrawal fee changed")
    state = data.get("status")
    if state not in {"pending", "success", "failed", "reversed"}:
        raise ValueError("Unknown withdrawal status")
    return ident, fee, state
