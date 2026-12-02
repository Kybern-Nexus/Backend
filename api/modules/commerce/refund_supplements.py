"""Signed financial-partner merchant funding, never a browser wallet deposit."""

from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow

from . import ledger
from .after_sales_models import RefundSupplement
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt
from .service import reject

AUTHORITY = None


class VerifiedFunding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    event_id: str = Field(min_length=1, max_length=200)
    order_id: UUID
    item_id: UUID
    source_kind: str
    source_id: UUID
    amount_minor: int = Field(strict=True, gt=0, le=9007199254740991)
    observed_at: AwareDatetime


def total(db, item_id):
    return int(
        db.scalar(
            select(func.coalesce(func.sum(RefundSupplement.amount_minor), 0)).where(
                RefundSupplement.item_id == item_id
            )
        )
        or 0
    )


def case_cash_hold(db, case_id):
    from api.modules.buyer_wallet.funding_models import RefundFunding
    from api.modules.buyer_wallet.models import WalletRefund

    return bool(
        db.scalar(
            select(RefundFunding.id)
            .join(WalletRefund, WalletRefund.id == RefundFunding.refund_id)
            .where(
                WalletRefund.source_kind == "dispute",
                WalletRefund.source_id == case_id,
                RefundFunding.reconciliation_required_at.is_not(None),
            )
            .limit(1)
        )
    )


def covers_case_shortfall(db, case):
    from .dispute_models import DisputeItem

    lines = list(db.scalars(select(DisputeItem).where(DisputeItem.case_id == case.id)))
    return (
        not case_cash_hold(db, case.id)
        and bool(lines)
        and any(line.shortfall_minor > 0 for line in lines)
        and all(
            int(
                db.scalar(
                    select(
                        func.coalesce(func.sum(RefundSupplement.amount_minor), 0)
                    ).where(
                        RefundSupplement.item_id == line.item_id,
                        RefundSupplement.source_kind == "dispute",
                        RefundSupplement.source_id == case.id,
                    )
                )
                or 0
            )
            >= line.shortfall_minor
            for line in lines
        )
    )


def record(db, fact, *, authority=None, now=None):
    now = now or utcnow()
    authority = authority if authority is not None else AUTHORITY
    if authority is None or not authority.verify(db, fact):
        reject("Merchant refund funding requires verified partner evidence", 403)
    order = db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == fact.order_id).with_for_update()
    )
    item = db.get(LedgerItem, fact.item_id)
    if (
        not order
        or not item
        or item.order_id != order.id
        or fact.observed_at > now
        or fact.observed_at < item.created_at
    ):
        reject("Funding evidence does not match the paid order")
    attempt = db.get(PaymentAttempt, item.attempt_id)
    if attempt.provider != fact.provider:
        reject("Funding profile mismatch")
    hashed = ledger.digest(fact.model_dump(mode="json"))
    old = db.scalar(
        select(RefundSupplement).where(
            RefundSupplement.provider == fact.provider,
            RefundSupplement.event_id == fact.event_id,
        )
    )
    if old:
        if old.fingerprint != hashed:
            reject("Conflicting merchant funding evidence")
        return old
    from .refund_plans import scope

    plan = scope(db, order, fact.source_kind, fact.source_id, now=now)
    if str(item.id) not in {i["item_id"] for i in plan["items"]}:
        reject("Funding evidence must identify an approved refund item")
    row = RefundSupplement(
        id=uuid4(),
        order_id=order.id,
        item_id=item.id,
        source_kind=fact.source_kind,
        source_id=fact.source_id,
        provider=fact.provider,
        event_id=fact.event_id,
        fingerprint=hashed,
        amount_minor=fact.amount_minor,
        recorded_at=now,
    )
    db.add(row)
    db.flush()
    ledger.post(
        db,
        attempt,
        order,
        kind="funding",
        key=ledger.source_key(fact.provider, "refund_supplement", fact.event_id),
        entries=[
            (None, "provider_clearing", fact.amount_minor),
            (item.id, "seller_held", -fact.amount_minor),
        ],
        effective_at=fact.observed_at,
        now=now,
        provenance={
            "refund_supplement_id": str(row.id),
            "source_kind": fact.source_kind,
            "source_id": str(fact.source_id),
        },
    )
    return row


def consumed(db, item_id):
    from .after_sales_models import AfterSaleSettlement

    value = 0
    for settled in db.scalars(
        select(AfterSaleSettlement).where(AfterSaleSettlement.item_id == item_id)
    ):
        funded = int(
            db.scalar(
                select(func.coalesce(func.sum(RefundSupplement.amount_minor), 0)).where(
                    RefundSupplement.item_id == item_id,
                    RefundSupplement.source_kind == settled.source_kind,
                    RefundSupplement.source_id == settled.source_id,
                )
            )
            or 0
        )
        value += min(
            funded,
            settled.data.get(
                "wallet_funding_minor", settled.data.get("seller_deduction_minor", 0)
            ),
        )
    return value
