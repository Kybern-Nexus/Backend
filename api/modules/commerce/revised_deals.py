"""Price-only paid retention targets; no refund, ledger rewrite or stock mutation."""

from typing import Annotated
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import MAX_MONEY, text
from api.v1.app.store.models.store_model import Store

from . import shipments
from .allocation import item_commission
from .cancellation_models import (
    CancellationDecision,
    CancellationItem,
    RequestCancellation,
)
from .dispute_models import DisputeItem
from .ledger import digest
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt
from .payouts import gate
from .retention_models import RetentionAcceptance, RetentionProposal
from .service import reject


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Price(Input):
    item_id: UUID
    new_total_minor: Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)]


class Propose(Input):
    client_id: UUID
    items: list[Price] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        if len({line.item_id for line in self.items}) != len(self.items):
            raise ValueError("Select each paid line once")
        return self


class Command(Input):
    client_id: UUID
    acknowledged: Annotated[bool, Field(strict=True)]


def accepted(db, request_id):
    return db.scalar(
        select(RetentionAcceptance).where(RetentionAcceptance.request_id == request_id)
    )


def latest(db, request_id):
    return db.scalar(
        select(RetentionProposal)
        .where(RetentionProposal.request_id == request_id)
        .order_by(RetentionProposal.created_at.desc(), RetentionProposal.id.desc())
        .limit(1)
    )


def public(db, row):
    is_acceptance = isinstance(row, RetentionAcceptance)
    from .after_sales_models import AfterSaleSettlement

    settled = bool(isinstance(row, RetentionAcceptance)) and all(
        db.scalar(
            select(AfterSaleSettlement.id).where(
                AfterSaleSettlement.source_kind == "revised_price",
                AfterSaleSettlement.source_id == row.id,
                AfterSaleSettlement.item_id == UUID(i["item_id"]),
            )
        )
        for i in row.terms["items"]
        if i["refund_due_minor"] > 0
    )
    return {
        "id": str(row.id),
        "request_id": str(row.request_id),
        "proposal_id": str(row.proposal_id) if is_acceptance else str(row.id),
        "state": "deal_accepted" if is_acceptance else "proposed",
        "created_at": row.accepted_at if is_acceptance else row.created_at,
        "expires_at": row.terms["expires_at"],
        "items": [
            {
                key: line[key]
                for key in (
                    "item_id",
                    "product_name",
                    "variant_name",
                    "unit_name",
                    "quantity",
                    "original_paid_total_minor",
                    "new_paid_total_minor",
                    "refund_due_minor",
                )
            }
            for line in row.terms["items"]
        ],
        "delivery_unchanged": True,
        "full_original_quantities": True,
        "refund_execution_pending": is_acceptance and not settled,
        "additional_refund_fees_minor": None,
        "refund_completed": settled,
    }


def locked(db, actor_id, order_id, request_id, *, seller):
    stub = db.get(CheckoutOrder, order_id)
    store = db.get(Store, stub.store_id) if stub else None
    if (
        not stub
        or not store
        or actor_id != (store.owner_id if seller else stub.buyer_id)
    ):
        reject("Order unavailable", 404)
    gate(db, store.id)
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    request = db.scalar(
        select(RequestCancellation).where(
            RequestCancellation.id == request_id,
            RequestCancellation.order_id == order.id,
        )
    )
    if not request:
        reject("Cancellation request unavailable", 404)
    return order, request


def waiting(db, order, request, now):
    if (
        request.mode != "wait_for_seller"
        or now < request.requested_at
        or now >= request.wait_until
    ):
        reject("The original buyer response window is not open")
    if accepted(db, request.id) or db.scalar(
        select(CancellationDecision.id).where(
            CancellationDecision.request_id == request.id
        )
    ):
        reject("This cancellation request has already been decided")
    tracked = shipments.view(db, order, now=now)
    if (
        not shipments.paid_scope(db, order)
        or not tracked
        or tracked["payment_blocked"]
        or tracked["state"] == "dispatched"
        or tracked["handover_verified"]
        or tracked["cancellation_requested"]
    ):
        reject("A current undispatched paid order is required")


def plan(db, order, request, prices):
    selected = set(
        db.scalars(
            select(CancellationItem.item_id).where(
                CancellationItem.request_id == request.id
            )
        )
    )
    if set(prices) != selected:
        reject("Reprice every selected paid line exactly once")
    items = list(
        db.scalars(
            select(LedgerItem)
            .where(LedgerItem.order_id == order.id, LedgerItem.id.in_(selected))
            .order_by(LedgerItem.id)
            .with_for_update()
        )
    )
    if len(items) != len(selected):
        reject("Paid item unavailable", 404)
    result = []
    for item in items:
        if db.scalar(
            select(DisputeItem.item_id).where(DisputeItem.item_id == item.id).limit(1)
        ):
            reject("Disputed items require financial settlement review")
        other_requests = list(
            db.scalars(
                select(CancellationItem.request_id).where(
                    CancellationItem.item_id == item.id,
                    CancellationItem.request_id != request.id,
                )
            )
        )
        for other in other_requests:
            if not accepted(db, other):
                reject("Another cancellation affects this paid line")
        existing = db.scalar(
            select(RetentionAcceptance.id)
            .where(RetentionAcceptance.terms["item_ids"].contains([str(item.id)]))
            .limit(1)
        )
        if existing:
            reject("An accepted price adjustment already requires settlement review")
        attempt = db.get(PaymentAttempt, item.attempt_id)
        facts = (attempt.settled_terms or {}).get("items", []) if attempt else []
        fact = next(
            (
                value
                for value in facts
                if str(value.get("line_key")) == str(item.line_key)
            ),
            None,
        )
        rate = fact.get("commission_basis_points") if fact else None
        if (
            type(rate) is not int
            or rate not in {0, 300, 500}
            or item.commission_minor
            != item_commission(item.commission_basis_minor, waiver_eligible=rate == 0, basis_points=rate)
        ):
            reject("Locked commission eligibility requires authoritative review", 503)
        if item.buyer_tax_minor or item.seller_tax_minor:
            reject("A revised trusted tax quote is required", 503)
        new = prices[item.id]
        discount = item.commission_basis_minor - item.paid_merchandise_minor
        if (
            new > item.paid_merchandise_minor
            or discount < 0
            or new + discount > MAX_MONEY
        ):
            reject(
                "Only a reduction of the original paid merchandise price is supported"
            )
        commission = item_commission(new + discount, waiver_eligible=rate == 0, basis_points=rate)
        net = new - commission - item.provider_fee_minor
        if net < 0:
            reject("The revised price cannot cover known fees and commission")
        selection = item.terms["selection"]
        result.append(
            {
                "item_id": str(item.id),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "unit_name": selection["unit_name"],
                "quantity": text(item.quantity),
                "original_paid_total_minor": item.paid_merchandise_minor,
                "new_paid_total_minor": new,
                "refund_due_minor": item.paid_merchandise_minor - new,
                "promotion_minor": discount,
                "commission_basis_points": rate,
                "new_commission_basis_minor": new + discount,
                "new_commission_minor": commission,
                "known_provider_fee_minor": item.provider_fee_minor,
                "new_seller_net_minor": net,
                "original_commission_minor": item.commission_minor,
                "original_seller_net_minor": item.seller_net_minor,
            }
        )
    if not any(line["refund_due_minor"] > 0 for line in result):
        reject("A revised deal must reduce at least one paid price")
    return {
        "authority": "commercial_agreement_pending_settlement",
        "net_basis": "before_unknown_additional_refund_fees",
        "final_provider_quote": False,
        "item_ids": sorted(str(i) for i in selected),
        "items": result,
        "expires_at": request.wait_until.isoformat(),
        "delivery_unchanged": True,
        "additional_refund_fees_minor": None,
    }


@observed("retention.propose")
def proposal(db, user, order_id, request_id, body, *, now=None):
    now = now or utcnow()
    order, request = locked(db, user.id, order_id, request_id, seller=True)
    payload = body.model_dump(mode="json")
    payload["items"].sort(key=lambda line: line["item_id"])
    fingerprint = digest(payload)
    old = db.scalar(
        select(RetentionProposal).where(
            RetentionProposal.request_id == request.id,
            RetentionProposal.seller_id == user.id,
            RetentionProposal.client_id == body.client_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This revised-deal command changed")
        return public(db, old)
    if (
        db.scalar(
            select(func.count())
            .select_from(RetentionProposal)
            .where(RetentionProposal.request_id == request.id)
        )
        >= 100
    ):
        reject("This request already has the maximum number of proposals")
    waiting(db, order, request, now)
    previous = latest(db, request.id)
    if previous and now <= previous.created_at:
        reject("A new proposal must follow its recorded history")
    terms = plan(
        db, order, request, {line.item_id: line.new_total_minor for line in body.items}
    )
    row = RetentionProposal(
        id=uuid4(),
        order_id=order.id,
        request_id=request.id,
        seller_id=user.id,
        client_id=body.client_id,
        fingerprint=fingerprint,
        created_at=now,
        expires_at=request.wait_until,
        terms=terms,
    )
    db.add(row)
    db.flush()
    return public(db, row)


@observed("retention.accept")
def accept(db, buyer_id, order_id, request_id, proposal_id, body, *, now=None):
    now = now or utcnow()
    order, request = locked(db, buyer_id, order_id, request_id, seller=False)
    fingerprint = digest(
        {"proposal_id": str(proposal_id), **body.model_dump(mode="json")}
    )
    previous = accepted(db, request.id)
    if previous:
        if previous.client_id != body.client_id or previous.fingerprint != fingerprint:
            reject("This revised deal was already accepted with different confirmation")
        return public(db, previous)
    if body.acknowledged is not True:
        reject("Explicitly acknowledge the revised full-quantity terms")
    waiting(db, order, request, now)
    row = latest(db, request.id)
    if not row or row.id != proposal_id:
        reject("A newer proposal is available. Review the latest terms")
    if now < row.created_at:
        reject("Acceptance cannot precede the proposal")
    prices = {
        UUID(line["item_id"]): line["new_paid_total_minor"]
        for line in row.terms["items"]
    }
    current = plan(db, order, request, prices)
    if current != row.terms:
        reject("The price plan changed and needs authoritative review")
    result = RetentionAcceptance(
        id=uuid4(),
        request_id=request.id,
        proposal_id=row.id,
        buyer_id=buyer_id,
        client_id=body.client_id,
        fingerprint=fingerprint,
        accepted_at=now,
        terms=row.terms,
    )
    db.add(result)
    db.flush()
    return public(db, result)
