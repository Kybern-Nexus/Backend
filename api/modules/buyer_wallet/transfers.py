"""Strict customer-scoped wallet-transfer facts; a sender debit is not buyer cash."""

import re

from api.infrastructure.payluk_api import identifier, minor_units
from api.infrastructure.payluk_financial_evidence import transaction_time


def recipient(data, customer_id):
    if (
        not isinstance(data, dict)
        or identifier(data.get("id")) != customer_id
        or data.get("status") != "active"
    ):
        raise ValueError("Refund recipient unavailable")
    phone = data.get("phone")
    if not isinstance(phone, str):
        raise ValueError("Recipient phone unavailable")
    phone = re.sub(r"[\s()+-]", "", phone)
    if phone.startswith("234") and len(phone) == 13:
        phone = "0" + phone[3:]
    name = " ".join(
        str(data.get(k) or "").strip() for k in ("firstname", "lastname")
    ).strip()
    if not re.fullmatch(r"0[789]\d{9}", phone) or not name or len(name) > 160:
        raise ValueError("Recipient details unavailable")
    return {"phone": phone, "name": name}


def verified_phone(data, expected):
    if not isinstance(data, dict) or any(
        data.get(k) != expected[k] for k in ("phone", "name")
    ):
        raise ValueError("Recipient does not match the original buyer")


def receipt(
    data,
    *,
    reference,
    customer_id,
    amount_minor,
    direction,
    wallet,
    earliest,
    now,
    merchant_id,
    environment,
    fee_minor=None,
    operation_id=None,
):
    if not isinstance(data, dict):
        raise ValueError("Missing wallet transfer")
    ident = identifier(data.get("id"))
    details = data.get("walletDetails")
    if (
        data.get("reference") != reference
        or data.get("transactionType") != "wallet_transfer"
        or data.get("creditType") != direction
        or data.get("currency") != "NGN"
        or data.get("customerId", customer_id) != customer_id
        or data.get("merchantId", merchant_id) != merchant_id
        or data.get("environment", environment) != environment
        or operation_id is not None
        and ident != operation_id
        or minor_units(data.get("amount")) != amount_minor
        or not isinstance(details, dict)
        or any(details.get(k) != wallet[k] for k in ("phone", "name", "narration"))
    ):
        raise ValueError("Unmatched wallet transfer")
    fee = minor_units(data.get("fee"))
    if fee_minor is not None and fee != fee_minor:
        raise ValueError("Transfer fee changed")
    if direction == "credit" and fee != 0:
        raise ValueError("Refund recipient cannot bear a transfer fee")
    state = data.get("status")
    if state not in {"pending", "success", "failed", "reversed"}:
        raise ValueError("Unknown transfer outcome")
    return ident, fee, state, transaction_time(data, earliest=earliest, now=now)
