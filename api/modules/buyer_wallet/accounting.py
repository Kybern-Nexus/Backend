"""Mirror a verified provider wallet credit without inventing bank settlement."""

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import ledger
from api.modules.commerce.after_sales_settlement import record
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.refund_execution import balance


def post_credit(db, refund, credit):
    order = db.get(CheckoutOrder, refund.order_id)
    attempt = db.get(PaymentAttempt, refund.attempt_id)
    remaining = credit.amount_minor
    entries = []
    # Full original-escrow refunds only. Reverse commission first; the original
    # non-refundable provider fee cannot be used to manufacture refund cash.
    accounts = (
        "commission_pending",
        "fulfilment_pending",
        "taxes_payable",
        "seller_disputed",
        "seller_held",
        "seller_available",
    )
    items = list(
        db.scalars(
            select(LedgerItem)
            .where(LedgerItem.order_id == order.id)
            .order_by(LedgerItem.id)
        )
    )
    for account in accounts:
        for item in items:
            available = max(0, balance(db, item.id, account))
            take = min(remaining, available)
            if take:
                entries.append((item.id, account, take))
                remaining -= take
    if remaining:
        raise ValueError("Verified credit requires order accounting reconciliation")
    entries.append((None, "provider_clearing", -credit.amount_minor))
    journal = ledger.post(
        db,
        attempt,
        order,
        kind="refund",
        key=ledger.source_key("payluk", "buyer_wallet_credit", credit.provider_id),
        entries=entries,
        effective_at=credit.observed_at,
        now=utcnow(),
        provenance={
            "wallet_refund_id": str(refund.id),
            "wallet_credit_id": str(credit.id),
            "source_kind": refund.source_kind,
            "source_id": str(refund.source_id),
            "wallet_credited_minor": credit.amount_minor,
            "bank_payment_confirmed": False,
            "original_fee_pending_minor": refund.expected_minor - credit.amount_minor,
        },
    )
    credit.journal_id = journal.id
    db.flush()
    if credit.amount_minor == refund.expected_minor:
        for line in refund.plan["items"]:
            record(
                db,
                order,
                refund.source_kind,
                refund.source_id,
                line,
                journal=journal,
                now=utcnow(),
            )
