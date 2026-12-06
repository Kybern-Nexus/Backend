"""Canonical cash evidence; acknowledgements and wallet balances are not receipts."""

from datetime import datetime
from decimal import Decimal

from api.infrastructure.payluk_api import identifier, minor_units
from api.infrastructure.payluk_capture import validate_escrow_snapshot
from api.modules.buyer_wallet.contracts import withdrawal


def transaction_time(data, *, earliest, now):
    value = data.get("updatedAt") or data.get("createdAt")
    if not isinstance(value, str):
        raise TypeError("Missing financial transaction time")
    observed = datetime.fromisoformat(value)
    if observed.tzinfo is None or not earliest <= observed <= now:
        raise ValueError("Financial transaction time does not match")
    return observed


def payout_evidence(
    data,
    request,
    *,
    customer_id,
    bank,
    merchant_id,
    environment,
    earliest,
    now,
    operation_id=None,
):
    if request.currency != "NGN":
        raise ValueError("Payout currency does not match")
    ident, fee, state = withdrawal(
        data,
        reference=request.reference,
        customer_id=customer_id,
        bank=bank,
        amount_minor=request.bank_net_minor,
        fee_minor=request.fee_minor,
        provider_id=operation_id,
        merchant_id=merchant_id,
        environment=environment,
    )
    if minor_units(data["amount"]) + fee != request.amount_minor:
        raise ValueError("Payout debit does not match reservation")
    return ident, state, transaction_time(data, earliest=earliest, now=now)


def full_release_scope(request, *, quantity, seller_net_minor):
    # A standard escrow confirmation releases all of it. Never use it to fulfill
    # an item/quantity request that needs a partial provider release contract.
    if (
        request.currency != "NGN"
        or Decimal(request.cumulative_quantity) != quantity
        or request.amount_minor != seller_net_minor
    ):
        raise ValueError("Standard escrow requires full original release scope")


def release_evidence(
    expected, escrow, credit, *, amount_minor, now, commission_minor=0
):
    validate_escrow_snapshot(expected, escrow, now=now)
    details = credit.get("escrowDetails")
    expected_provider_credit = expected.merchandise_minor - expected.seller_fee_minor
    if (
        escrow.get("status") != "COMPLETED"
        or escrow.get("state") != "CLOSED"
        or credit.get("transactionType") != "escrow"
        or credit.get("creditType") != "credit"
        or credit.get("status") != "success"
        or credit.get("currency") != "NGN"
        or credit.get("customerId", expected.seller_id) != expected.seller_id
        or credit.get("environment", expected.environment) != expected.environment
        or (
            "merchantId" in credit
            and (
                type(credit["merchantId"]) is not int
                or credit["merchantId"] != expected.merchant_id
            )
        )
        or not isinstance(details, dict)
        or details.get("paymentToken") != expected.token
        or ("escrowId" in details and details["escrowId"] != expected.escrow_id)
        or (
            "amount" in details
            and minor_units(details["amount"]) != expected.merchandise_minor
        )
        or (
            "fee" in details
            and minor_units(details["fee"]) != expected.seller_fee_minor
        )
        or minor_units(credit.get("amount")) not in {amount_minor, expected_provider_credit}
        or minor_units(credit.get("fee")) not in {0, expected.seller_fee_minor}
        or amount_minor + commission_minor + expected.seller_fee_minor
        != expected.merchandise_minor
    ):
        raise ValueError("Seller cash does not match release")
    observed_at = transaction_time(credit, earliest=expected.created_at, now=now)
    return identifier(credit.get("id")), observed_at
