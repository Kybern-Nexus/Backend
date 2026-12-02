"""Original-party refunds after escrow release; canonical cash, never a second escrow refund."""

import json
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import identifier, minor_units
from api.infrastructure.payluk_capture import (
    CaptureNeedsReview,
    validate_escrow_snapshot,
)
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_financial_evidence import transaction_time
from api.infrastructure.payluk_order_bindings import historical_expected
from api.modules.commerce import refund_fees
from api.modules.commerce.ledger_models import LedgerItem, LedgerJournal
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt

from .contracts import digest
from .models import WalletObservation

REASON = "released_refund_funding_required"


def is_released(refund):
    return refund.reason == REASON and refund.credited_minor == 0


def observation(db, refund, phase, config):
    row = db.scalar(
        select(WalletObservation)
        .where(
            WalletObservation.refund_id == refund.id, WalletObservation.phase == phase
        )
        .order_by(WalletObservation.observed_at.desc(), WalletObservation.id.desc())
        .limit(1)
    )
    if not row:
        raise ValueError("Released refund evidence unavailable")
    aad = f"payluk:wallet-observation:v1:{row.id}:{refund.id}:{refund.credential_scope}:{phase}:{row.record_digest}"
    data = json.loads(
        open_payload(row.encrypted_record, aad, config), parse_float=Decimal
    )
    if digest(data) != row.record_digest:
        raise ValueError("Released refund evidence changed")
    return row, data


def credit(db, refund, escrow, data, config):
    try:
        expected = historical_expected(
            db, refund.buyer_id, refund.attempt_id, config=config, lock_rows=False
        )
        validate_escrow_snapshot(expected, escrow, now=utcnow())
    except CaptureNeedsReview:
        raise ValueError("Released escrow proof does not reconcile") from None
    items = list(
        db.scalars(select(LedgerItem).where(LedgerItem.attempt_id == refund.attempt_id))
    )
    if len(items) != 1:
        raise ValueError("Released refund requires one original standard escrow item")
    collected = refund_fees.collected(db, items[0].id)
    if any(
        line["commission_reversal_minor"] > items[0].commission_minor - collected
        for line in refund.plan["items"]
    ):
        raise ValueError(
            "Historical refundable company revenue requires reconciliation"
        )
    details = data.get("escrowDetails") if isinstance(data, dict) else None
    if (
        escrow.get("status") != "COMPLETED"
        or escrow.get("state") != "CLOSED"
        or not isinstance(details, dict)
        or details.get("paymentToken") != expected.token
        or details.get("escrowId", expected.escrow_id) != expected.escrow_id
        or data.get("transactionType") != "escrow"
        or data.get("creditType") != "credit"
        or data.get("status") != "success"
        or data.get("currency") != "NGN"
        or data.get("customerId", expected.seller_id) != expected.seller_id
        or data.get("merchantId", config.PAYLUK_MERCHANT_ID)
        != config.PAYLUK_MERCHANT_ID
        or data.get("environment", expected.environment) != expected.environment
        or not 0 <= collected <= items[0].commission_minor
        or minor_units(data.get("amount"))
        != expected.merchandise_minor - expected.seller_fee_minor - collected
        or minor_units(data.get("fee")) != 0
    ):
        raise ValueError("Original seller release credit does not reconcile")
    identifier(data.get("id"))
    transaction_time(data, earliest=expected.created_at, now=utcnow())
    return collected


def proof(db, refund, config):
    inspect, escrow = observation(db, refund, "inspect", config)
    observed, data = observation(db, refund, "released_credit", config)
    collected = credit(db, refund, escrow, data, config)
    order = db.get(CheckoutOrder, refund.order_id)
    attempt = db.get(PaymentAttempt, refund.attempt_id)
    sale = db.scalar(
        select(LedgerJournal).where(
            LedgerJournal.attempt_id == attempt.id,
            LedgerJournal.kind == "sale_allocation",
            LedgerJournal.sealed.is_(True),
        )
    )
    if (
        order.status != "paid"
        or attempt.state != "confirmed"
        or not sale
        or attempt.settled_terms.get("authority") != "confirmed_payment"
        or sale.amount_minor != attempt.settled_terms["payable_total_minor"]
    ):
        raise ValueError("Original released sale requires reconciliation")
    return digest(
        [
            str(inspect.id),
            inspect.record_digest,
            str(observed.id),
            observed.record_digest,
            collected,
        ]
    )


def original_sources(db, refund):
    """Only this approved case's held funds; uncollected commission is reversible."""
    from api.modules.commerce.dispute_models import DisputeItem
    from api.modules.commerce.refund_execution import balance, reserved

    result = []
    for line in refund.plan["items"]:
        item = db.get(LedgerItem, UUID(line["item_id"]))
        for account in ("seller_disputed", "seller_held", "commission_pending"):
            cap = max(
                0,
                balance(db, item.id, account)
                - reserved(db, item.id, account, excluding_wallet=refund.id),
            )
            if account == "seller_disputed":
                claim = (
                    db.get(DisputeItem, (refund.source_id, item.id))
                    if refund.source_kind == "dispute"
                    else None
                )
                cap = min(cap, claim.held_minor if claim else 0)
            elif account == "commission_pending":
                cap = min(
                    cap,
                    line["commission_reversal_minor"],
                    max(0, item.commission_minor - refund_fees.collected(db, item.id)),
                )
            if cap:
                result.append((item, account, cap))
    return result
