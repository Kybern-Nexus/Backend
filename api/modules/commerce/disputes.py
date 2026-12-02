"""Explicit private item claims, exact local holds and escalation; never a winner."""

from datetime import timedelta
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace
from typing import Literal
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogProduct
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import decimal_quantity, text
from api.modules.conversations.crypto import binding, open_text, seal
from api.v1.app.store.models.store_model import Store

from . import cancellations, ledger
from .dispute_models import DisputeCase, DisputeEntry, DisputeItem
from .ledger_models import LedgerItem
from .order_models import CheckoutOrder
from .receipts import Confirm
from .service import reject


class ReturnDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    food: bool = Field(strict=True)
    perishable_food: bool = Field(strict=True)
    opened: bool = Field(strict=True)
    used: bool = Field(strict=True)


class OpenCase(Confirm):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: Literal[
        "missing", "incorrect", "damaged", "misrepresented", "change_of_mind"
    ]
    detail: str = Field(min_length=5, max_length=8000)
    return_declaration: ReturnDeclaration | None = None


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID


class Statement(Command):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=8000)


def held_quantity(db, item_id):
    from .after_sales_models import AfterSaleSettlement

    return db.scalar(
        select(func.coalesce(func.sum(DisputeItem.quantity), 0)).where(
            DisputeItem.item_id == item_id,
            ~select(AfterSaleSettlement.id)
            .where(
                AfterSaleSettlement.source_kind == "dispute",
                AfterSaleSettlement.source_id == DisputeItem.case_id,
                AfterSaleSettlement.item_id == item_id,
            )
            .exists(),
        )
    ) or Decimal(0)


def aad(case, entry):
    scope = SimpleNamespace(id=case.id, store_id=case.store_id, buyer_id=case.buyer_id)
    return binding(
        scope,
        entry.id,
        "dispute:" + str(case.order_id) + ":" + entry.kind,
        entry.actor_id or "system",
    )


def access(db, user, order_id, case_id=None, *, lock=False):
    # No conversation write locks and no financial gate are acquired here.
    order = db.scalar(
        select(CheckoutOrder)
        .join(Store, Store.id == CheckoutOrder.store_id)
        .where(
            CheckoutOrder.id == order_id,
            (CheckoutOrder.buyer_id == user.id) | (Store.owner_id == user.id),
        )
    )
    if not order:
        reject("Order unavailable", 404)
    if lock:
        order = db.scalar(
            select(CheckoutOrder)
            .where(CheckoutOrder.id == order.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    case = (
        db.scalar(
            select(DisputeCase).where(
                DisputeCase.id == case_id, DisputeCase.order_id == order.id
            )
        )
        if case_id
        else None
    )
    if case_id and not case:
        reject("Item dispute unavailable", 404)
    return order, case


def state(db, case, now):
    from .human_decisions import summary as human_summary

    decision = human_summary(db, case, now=now)
    if decision:
        return decision["state"]
    from .resolutions import agreed

    if agreed(db, case.id):
        return "resolution_agreed"
    escalated = db.scalar(
        select(DisputeEntry.id)
        .where(
            DisputeEntry.case_id == case.id,
            DisputeEntry.kind.in_(["support_requested", "auto_escalated"]),
        )
        .limit(1)
    )
    return (
        "awaiting_support"
        if escalated or now >= case.escalation_due_at or case.financial_review_required
        else "open"
    )


def view(db, case, *, now=None, messages=True, page=1):
    from . import evidence, human_decisions, resolutions
    from .evidence_models import DisputeEvidence

    now = now or utcnow()
    items = []
    for line, item in db.execute(
        select(DisputeItem, LedgerItem)
        .join(LedgerItem, LedgerItem.id == DisputeItem.item_id)
        .where(DisputeItem.case_id == case.id)
        .order_by(DisputeItem.item_id)
    ):
        selection = item.terms["selection"]
        items.append(
            {
                "item_id": str(item.id),
                "quantity": text(line.quantity),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "unit_name": selection["unit_name"],
            }
        )
    from .refund_supplements import covers_case_shortfall, case_cash_hold

    financial_review_required = (
        case.financial_review_required
        and not covers_case_shortfall(db, case)
        or case_cash_hold(db, case.id)
    )
    result = {
        "id": str(case.id),
        "reference": case.reference,
        "order_id": str(case.order_id),
        "reason": case.reason,
        "opened_at": case.opened_at,
        "escalation_due_at": case.escalation_due_at,
        "state": state(db, case, now),
        "financial_review_required": financial_review_required,
        "funds_status": "financial_review_required"
        if financial_review_required
        else "affected_proceeds_held",
        "items": items,
        "attachments_available": True,
        "photo_limits": evidence.limits(),
        "support_decision_available": human_decisions.AUTHORITY is not None,
        "human_decision": human_decisions.summary(db, case, now=now),
        "resolution": resolutions.summary(db, case),
        "support_requested": support_requested(db, case),
        "refund_completed": False,
        "funds_released": False,
    }
    from .after_sales_settlement import case_status

    result.update(case_status(db, case.id, items))
    if messages:
        from .return_readiness import project

        result["return_readiness"] = project(result)
        from . import returns

        result["return_flow"] = returns.summary(db, case, result, now=now)
        flow = result["return_flow"]
        result["return_readiness"]["version"] = str(
            uuid5(UUID(result["return_readiness"]["version"]), flow["version"])
        )
        proposal = flow["proposal"]
        result["return_readiness"]["return_instructions_available"] = bool(
            proposal
            and not proposal["stale"]
            and flow["state"] != "outcome_review_pending"
        )
        arranged = {i["item_id"] for i in proposal["items"]} if proposal else set()
        for item in result["return_readiness"]["items"]:
            if item["item_id"] in arranged:
                item["return_delivery_verified_at"] = flow[
                    "return_delivery_verified_at"
                ]
                item["seller_confirmation_due_at"] = flow["seller_confirmation_due_at"]
                if item["return_required"]:
                    item["stage"] = flow["state"]
        rows = list(
            db.scalars(
                select(DisputeEntry)
                .where(DisputeEntry.case_id == case.id)
                .order_by(DisputeEntry.sequence.desc())
                .offset((page - 1) * 50)
                .limit(51)
            )
        )
        more = len(rows) > 50
        photos = {}
        if rows:
            for photo in db.scalars(
                select(DisputeEvidence).where(
                    DisputeEvidence.entry_id.in_([e.id for e in rows[:50]])
                )
            ):
                photos.setdefault(photo.entry_id, []).append(evidence.metadata(photo))
        result.update(
            {
                "messages": [
                    {
                        "id": str(e.id),
                        "kind": e.kind,
                        "author": "system"
                        if e.actor_id is None
                        else "buyer"
                        if e.actor_id == case.buyer_id
                        else "seller",
                        "text": open_text(e.ciphertext, aad(case, e))
                        if e.ciphertext
                        else None,
                        "occurred_at": e.occurred_at,
                        "evidence": photos.get(e.id, []),
                    }
                    for e in reversed(rows[:50])
                ],
                "messages_page": page,
                "has_more_messages": more,
            }
        )
    return result


def summary(db, order, *, now=None):
    from .after_sales_settlement import retired

    now = now or utcnow()
    cases = list(
        db.scalars(
            select(DisputeCase)
            .where(DisputeCase.order_id == order.id)
            .order_by(DisputeCase.opened_at.desc(), DisputeCase.id)
            .limit(21)
        )
    )
    available = []
    for item in db.scalars(
        select(LedgerItem)
        .where(LedgerItem.order_id == order.id)
        .order_by(LedgerItem.id)
    ):
        selection = item.terms["selection"]
        remaining = (
            item.quantity
            - held_quantity(db, item.id)
            - cancellations.held_quantity(db, item.id)
            - retired(db, item.id, excluding_cancellations=True)
        )
        available.append(
            {
                "item_id": str(item.id),
                "quantity": text(item.quantity),
                "remaining_quantity": text(remaining),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "unit_name": selection["unit_name"],
            }
        )
    from .return_policy import eligibility

    return {
        "change_of_mind": eligibility(db, order, now=now),
        "cases": [view(db, row, now=now, messages=False) for row in cases[:20]],
        "has_more": len(cases) > 20,
        "available_items": available,
        "can_open": order.status == "paid"
        and any(decimal_quantity(i["remaining_quantity"]) > 0 for i in available),
    }


def listing(db, order, *, page=1):
    rows = list(
        db.scalars(
            select(DisputeCase)
            .where(DisputeCase.order_id == order.id)
            .order_by(DisputeCase.opened_at.desc(), DisputeCase.id)
            .offset((page - 1) * 20)
            .limit(21)
        )
    )
    return {
        "cases": [view(db, row, messages=False) for row in rows[:20]],
        "has_more": len(rows) > 20,
        "page": page,
    }


def conversation_cases(db, conv):
    from api.modules.conversations.participants import account_id

    buyer_id = account_id(db, conv.buyer_id)
    rows = db.execute(
        select(DisputeCase, CheckoutOrder.reference)
        .join(CheckoutOrder, CheckoutOrder.id == DisputeCase.order_id)
        .where(
            CheckoutOrder.buyer_id == buyer_id,
            CheckoutOrder.store_id == conv.store_id,
        )
        .order_by(DisputeCase.opened_at.desc(), DisputeCase.id)
        .limit(20)
    )
    return [
        {
            "id": str(case.id),
            "reference": case.reference,
            "order_id": str(case.order_id),
            "order_reference": reference,
            "reason": case.reason,
            "state": state(db, case, utcnow()),
        }
        for case, reference in rows
    ]


def append(db, case, actor_id, kind, command, *, text=None, now):
    fingerprint = ledger.digest(
        {
            "kind": kind,
            "actor_id": str(actor_id) if actor_id else None,
            **command.model_dump(mode="json"),
        }
    )
    old = db.scalar(
        select(DisputeEntry).where(
            DisputeEntry.case_id == case.id, DisputeEntry.client_id == command.client_id
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This dispute command changed")
        return old
    from .resolutions import agreed as agreed_resolution

    agreement = agreed_resolution(db, case.id)
    epoch = db.get(DisputeEntry, agreement.entry_id).sequence if agreement else 0
    from .human_decisions import latest as latest_human

    human = latest_human(db, case.id)
    if human:
        epoch = max(epoch, human.data.get("baseline_sequence", 0) or 0)
    if kind == "support_requested" and db.scalar(
        select(DisputeEntry.id)
        .where(
            DisputeEntry.case_id == case.id,
            DisputeEntry.kind == kind,
            DisputeEntry.actor_id == actor_id,
            DisputeEntry.sequence > epoch,
        )
        .limit(1)
    ):
        reject("Support has already been requested by this participant")
    latest = db.scalar(
        select(func.max(DisputeEntry.occurred_at)).where(
            DisputeEntry.case_id == case.id
        )
    )
    if now < case.opened_at or (latest and now < latest):
        reject("Dispute activity cannot precede its recorded history")
    sequence = (
        db.scalar(
            select(func.coalesce(func.max(DisputeEntry.sequence), 0)).where(
                DisputeEntry.case_id == case.id
            )
        )
        + 1
    )
    if kind == "statement" and sequence > 1000:
        reject("This discussion has reached its limit. Request support.", 429)
    entry = DisputeEntry(
        id=uuid4(),
        case_id=case.id,
        actor_id=actor_id,
        client_id=command.client_id,
        fingerprint=fingerprint,
        sequence=sequence,
        kind=kind,
        occurred_at=now,
    )
    if text is not None:
        entry.ciphertext = seal(text, aad(case, entry))
    db.add(entry)
    db.flush()
    return entry


@observed("dispute.open")
def open_case(db, buyer_id, order_id, command, *, now=None):
    from . import shipments
    from .item_release import cumulative_money
    from .payouts import gate

    now = now or utcnow()
    stub = db.scalar(
        select(CheckoutOrder).where(
            CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == buyer_id
        )
    )
    if not stub:
        reject("Order unavailable", 404)
    gate(db, stub.store_id)
    order = cancellations.owned(db, buyer_id, order_id)
    payload = command.model_dump(mode="json", exclude_none=True)
    payload["items"].sort(key=lambda i: i["item_id"])
    fingerprint = ledger.digest(payload)
    old = db.scalar(
        select(DisputeCase).where(
            DisputeCase.order_id == order.id, DisputeCase.client_id == command.client_id
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This item dispute changed")
        return view(db, old, now=now)
    if command.reason == "change_of_mind":
        from .return_policy import check_claim

        check_claim(db, order, command.return_declaration, now)
    if order.status != "paid":
        reject("A paid item allocation is required to report an item problem")
    if (
        db.scalar(
            select(func.count(DisputeCase.id)).where(DisputeCase.order_id == order.id)
        )
        >= 100
    ):
        reject("Too many item cases for this order. Request support.")
    last = db.scalar(
        select(func.max(DisputeCase.opened_at)).where(DisputeCase.order_id == order.id)
    )
    if now < order.created_at or (last and now < last):
        reject("A dispute cannot precede the order or its recorded history")
    items = {
        i.id: i
        for i in db.scalars(
            select(LedgerItem)
            .where(LedgerItem.order_id == order.id)
            .order_by(LedgerItem.id)
            .with_for_update()
        )
    }
    plans = []
    review = shipments.paid_scope(db, order) is None
    for selection in command.items:
        item = items.get(selection.item_id)
        if not item:
            reject("Dispute item unavailable", 404)
        if now < item.created_at:
            reject("A dispute cannot precede its paid item allocation")
        qty = decimal_quantity(selection.quantity)
        before = held_quantity(db, item.id)
        from .after_sales_settlement import retired

        available = (
            item.quantity
            - before
            - cancellations.held_quantity(db, item.id)
            - retired(db, item.id, excluding_cancellations=True)
        )
        if qty > available:
            reject(
                "That quantity already has a case or cancellation, or exceeds the paid order"
            )
        frozen = item.terms["selection"]
        product = db.get(CatalogProduct, UUID(frozen["product_id"]))
        if product and product.quantity_kind == "count":
            physical = (
                Fraction(qty)
                * Fraction(frozen["base_quantity"])
                / Fraction(item.quantity)
            )
            if physical.denominator != 1:
                reject("Report a whole number of physical items")
        elif not product and qty != item.quantity:
            reject("Partial claims require known product measurement terms")
        required = cumulative_money(item, before + qty) - cumulative_money(item, before)
        balances = ledger.item_balances(db, item.id)
        review = review or any(value < 0 for value in balances.values())
        from .refund_execution import reserved as refund_reserved

        held = min(
            required,
            max(
                0, balances["seller_held"] - refund_reserved(db, item.id, "seller_held")
            ),
        )
        available = min(
            required - held,
            max(
                0,
                balances["seller_available"]
                - refund_reserved(db, item.id, "seller_available"),
            ),
        )
        shortfall = required - held - available
        review = review or shortfall > 0
        plans.append((item, qty, required, held, available, shortfall))
    ident = uuid4()
    row = DisputeCase(
        id=ident,
        order_id=order.id,
        buyer_id=buyer_id,
        store_id=order.store_id,
        client_id=command.client_id,
        fingerprint=fingerprint,
        reason=command.reason,
        reference=f"DP-{now:%y%m%d}-{ident.hex[:12].upper()}",
        opened_at=now,
        escalation_due_at=now + timedelta(hours=48),
        financial_review_required=review,
    )
    db.add(row)
    db.flush()
    for item, qty, required, held, available, shortfall in plans:
        db.add(
            DisputeItem(
                case_id=row.id,
                item_id=item.id,
                quantity=qty,
                required_hold_minor=required,
                held_minor=held + available,
                shortfall_minor=shortfall,
            )
        )
    db.flush()
    append(db, row, buyer_id, "opened", command, text=command.detail, now=now)
    for item, _, _, held, available, _ in plans:
        for source, amount in [("seller_held", held), ("seller_available", available)]:
            if amount:
                ledger.transfer(
                    db,
                    order.store_id,
                    item.id,
                    ledger.ProceedsTransfer(
                        operation_id=uuid5(row.id, str(item.id) + ":" + source),
                        authority_id=str(row.id) + ":" + source,
                        authority_kind="dispute_opened",
                        source=source,
                        target="seller_disputed",
                        amount_minor=amount,
                    ),
                    now=now,
                )
    jobs.schedule(
        db,
        "commerce.dispute.escalate",
        {"order_id": order.id, "case_id": row.id},
        row.escalation_due_at,
    )
    db.flush()
    return view(db, row, now=now)


@observed("dispute.statement")
def statement(db, user, order_id, case_id, command, *, now=None):
    now = now or utcnow()
    _, row = access(db, user, order_id, case_id, lock=True)
    append(db, row, user.id, "statement", command, text=command.text, now=now)
    return view(db, row, now=now)


@observed("dispute.escalate")
def escalate(db, user, order_id, case_id, command, *, now=None):
    now = now or utcnow()
    _, row = access(db, user, order_id, case_id, lock=True)
    append(db, row, user.id, "support_requested", command, now=now)
    return view(db, row, now=now)


@observed("dispute.expire")
def expire(db, event, *, now=None):
    now = now or utcnow()
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == UUID(event.refs["order_id"]))
        .with_for_update()
    )
    if not order:
        return
    case = db.scalar(
        select(DisputeCase).where(
            DisputeCase.id == UUID(event.refs["case_id"]),
            DisputeCase.order_id == order.id,
        )
    )
    if not case:
        return
    if now < case.escalation_due_at:
        raise ValueError("Dispute escalation is not due")
    from .human_decisions import latest as human_latest

    if human_latest(db, case.id):
        return
    from .resolutions import agreed

    if agreed(db, case.id):
        return
    if not db.scalar(
        select(DisputeEntry.id).where(
            DisputeEntry.case_id == case.id, DisputeEntry.kind == "auto_escalated"
        )
    ):
        append(
            db,
            case,
            None,
            "auto_escalated",
            Command(client_id=uuid5(case.id, "automatic-escalation")),
            now=now,
        )


def support_requested(db, case):
    from .resolutions import agreed

    agreement = agreed(db, case.id)
    epoch = db.get(DisputeEntry, agreement.entry_id).sequence if agreement else 0
    from .human_decisions import latest as latest_human

    human = latest_human(db, case.id)
    if human:
        epoch = max(epoch, human.data.get("baseline_sequence", 0) or 0)
    return bool(
        db.scalar(
            select(DisputeEntry.id)
            .where(
                DisputeEntry.case_id == case.id,
                DisputeEntry.kind.in_(["support_requested", "auto_escalated"]),
                DisputeEntry.sequence > epoch,
            )
            .limit(1)
        )
    )
