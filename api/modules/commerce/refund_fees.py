"""Disclosed voluntary-refund deductions; never infer collection from delivery."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow

from .allocation import money
from .refund_fee_models import CommissionCollection, RefundFeeConsent
from .service import reject

POLICY = "voluntary-refund-retained-fees-v2"
# Only a canonical provider adapter may supply financial evidence; no HTTP writer.
COLLECTION_AUTHORITY = None


def record_collection(db, fact, *, authority=None, now=None):
    from .ledger import digest
    from .ledger_models import LedgerItem
    from .order_models import CheckoutOrder
    from .payment_models import PaymentAttempt

    now = now or utcnow()
    authority = authority or COLLECTION_AUTHORITY
    if authority is None or not authority.verify(db, fact):
        reject("Commission collection requires verified provider evidence", 403)
    item = db.get(LedgerItem, UUID(fact["item_id"]))
    if not item:
        reject("Paid commission item unavailable", 404)
    db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == item.order_id).with_for_update()
    )
    attempt = db.get(PaymentAttempt, item.attempt_id)
    amount = money(fact["amount_minor"])
    paid_at = datetime.fromisoformat(item.terms["commission_locked_at"])
    if (
        not amount
        or fact["provider"] != attempt.provider
        or not paid_at <= fact["collected_at"] <= now
    ):
        reject("Commission receipt does not match the paid sale")
    hashed = digest({**fact, "collected_at": fact["collected_at"].isoformat()})
    old = db.scalar(
        select(CommissionCollection).where(
            CommissionCollection.provider == fact["provider"],
            CommissionCollection.reference == fact["reference"],
        )
    )
    if old:
        if old.fingerprint != hashed:
            reject("Conflicting commission collection receipt")
        return old
    total = recorded_total(db, item.id)
    if total + amount > item.commission_minor:
        reject("Collection exceeds the locked sale commission")
    row = CommissionCollection(
        item_id=item.id,
        provider=fact["provider"],
        reference=fact["reference"],
        amount_minor=amount,
        fingerprint=hashed,
        collected_at=fact["collected_at"],
    )
    db.add(row)
    db.flush()
    return row


def collected(db, item_id):
    from .ledger_models import LedgerItem
    from .orchestration_models import FinanceCase

    item = db.get(LedgerItem, item_id)
    if item and db.scalar(
        select(FinanceCase.id)
        .where(
            FinanceCase.target_kind == "settlement",
            FinanceCase.target_id == item.attempt_id,
            FinanceCase.financial_hold.is_(True),
        )
        .limit(1)
    ):
        raise ValueError("Commission collection needs reconciliation")
    from .commission_safety import pending

    if item and pending(db, attempt_id=item.attempt_id):
        raise ValueError("Commission update needs reconciliation")
    return recorded_total(db, item_id)


def recorded_total(db, item_id):
    """Historical receipts, not permission to deduct or make a payout."""
    return int(
        db.scalar(
            select(func.coalesce(func.sum(CommissionCollection.amount_minor), 0)).where(
                CommissionCollection.item_id == item_id
            )
        )
        or 0
    )


def deduction(*, gross_minor, provider_fee_minor, collected_commission_minor):
    for value in (gross_minor, provider_fee_minor, collected_commission_minor):
        money(value)
    if provider_fee_minor + collected_commission_minor >= gross_minor:
        raise ValueError(
            "Retained charges must leave a positive refund; review required"
        )
    return {
        "gross_minor": gross_minor,
        "retained_provider_fee_minor": provider_fee_minor,
        "retained_commission_minor": collected_commission_minor,
        "amount_minor": gross_minor - provider_fee_minor - collected_commission_minor,
    }


def applies(order, reason):
    return order.snapshot.get("return_policy", {}).get("refund_fees", {}).get(
        "policy"
    ) == POLICY and reason in {"change_of_mind", "undispatched_cancellation"}


def acknowledged(db, order, plan):
    return bool(
        db.scalar(
            select(RefundFeeConsent.id).where(
                RefundFeeConsent.order_id == order.id,
                RefundFeeConsent.buyer_id == order.buyer_id,
                RefundFeeConsent.source_kind == plan["source_kind"],
                RefundFeeConsent.source_id == UUID(plan["source_id"]),
                RefundFeeConsent.version == plan["version"],
            )
        )
    )


def consent(db, order, plan):
    if not (plan["eligible"] or plan.get("seller_funding_eligible")) or not plan.get(
        "deductions_minor"
    ):
        reject("No current fee-bearing refund to confirm")
    if not acknowledged(db, order, plan):
        db.add(
            RefundFeeConsent(
                order_id=order.id,
                buyer_id=order.buyer_id,
                source_kind=plan["source_kind"],
                source_id=UUID(plan["source_id"]),
                version=plan["version"],
                plan=plan,
                confirmed_at=utcnow(),
            )
        )
        db.flush()
