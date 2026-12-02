"""Verified outcome facts, conserved hold release and explicit physical stock outcomes."""

from decimal import Decimal
from fractions import Fraction
from uuid import UUID, uuid4

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.catalog.precision import MAX_QUANTITY, decimal_quantity, text
from api.v1.app.store.models.store_model import Store

from . import ledger
from .after_sales_models import AfterSaleSettlement, NetReleaseBasis, RefundStockOutcome
from .ledger_models import LedgerEntry, LedgerItem, LedgerJournal
from .service import reject


def rows(db, item_id):
    return list(
        db.scalars(
            select(AfterSaleSettlement)
            .where(AfterSaleSettlement.item_id == item_id)
            .order_by(AfterSaleSettlement.settled_at, AfterSaleSettlement.id)
        )
    )


def retired(db, item_id, *, excluding_cancellations=False):
    return sum(
        (
            r.quantity
            for r in rows(db, item_id)
            if r.outcome == "refunded"
            and (not excluding_cancellations or r.source_kind != "cancellation")
        ),
        Decimal(0),
    )


def settled_source(db, kind, ident, item_id):
    return db.scalar(
        select(AfterSaleSettlement).where(
            AfterSaleSettlement.source_kind == kind,
            AfterSaleSettlement.source_id == ident,
            AfterSaleSettlement.item_id == item_id,
        )
    )


def seller_deductions(db, item_id):
    return sum(r.data.get("seller_deduction_minor", 0) for r in rows(db, item_id))


def net_already_released(db, item_id):
    total = 0
    for entry, j in db.execute(
        select(LedgerEntry, LedgerJournal)
        .join(LedgerJournal, LedgerJournal.id == LedgerEntry.journal_id)
        .where(
            LedgerEntry.item_id == item_id, LedgerEntry.account == "seller_available"
        )
    ):
        if j.kind == "proceeds_transfer" and j.provenance.get("authority_kind") in {
            "receipt_confirmed",
            "release_deadline",
            "dispute_opened",
            "dispute_resolved",
        }:
            total -= entry.amount_minor
        elif j.kind == "refund" and j.provenance.get("refund_id"):
            total -= entry.amount_minor
    return max(0, int(total))


def rebase(db, item, fact, now):
    from . import cancellations, disputes
    from .execution_models import ItemRelease

    last = db.scalar(
        select(ItemRelease)
        .where(ItemRelease.item_id == item.id)
        .order_by(ItemRelease.recorded_at.desc(), ItemRelease.id.desc())
        .limit(1)
    )
    old = db.scalar(
        select(NetReleaseBasis)
        .where(NetReleaseBasis.item_id == item.id)
        .order_by(NetReleaseBasis.sequence.desc())
        .limit(1)
    )
    qty = (
        last.cumulative_quantity
        if last
        else old.cumulative_quantity
        if old
        else Decimal(0)
    )
    cap = max(
        Decimal(0),
        item.quantity
        - retired(db, item.id, excluding_cancellations=True)
        - disputes.held_quantity(db, item.id)
        - cancellations.held_quantity(db, item.id),
    )
    db.add(
        NetReleaseBasis(
            id=uuid4(),
            item_id=item.id,
            settlement_id=fact.id,
            sequence=(old.sequence if old else 0) + 1,
            cumulative_quantity=min(qty, cap),
            cumulative_minor=net_already_released(db, item.id),
            observed_at=now,
        )
    )


def record(
    db,
    order,
    kind,
    ident,
    line,
    *,
    operation=None,
    journal=None,
    now=None,
    outcome=None,
    store_credit_grant=None,
    refund_funding=None,
    funding_minor=0,
    seller_funding_minor=None,
):
    now = now or utcnow()
    item = db.get(LedgerItem, UUID(line["item_id"]))
    old = settled_source(db, kind, ident, item.id)
    if old:
        return old
    debit = (
        sum(
            f["amount_minor"]
            for f in operation.funding
            if f["item_id"] == str(item.id)
            and f["account"] in {"seller_held", "seller_available", "seller_disputed"}
        )
        if operation
        else 0
    )
    fact = AfterSaleSettlement(
        id=uuid4(),
        order_id=order.id,
        item_id=item.id,
        source_kind=kind,
        source_id=ident,
        operation_id=operation.id if operation else None,
        quantity=decimal_quantity(line["refund_quantity"]),
        outcome=outcome or ("repriced" if kind == "revised_price" else "refunded"),
        data={
            "seller_deduction_minor": debit
            + (funding_minor if seller_funding_minor is None else seller_funding_minor),
            **({"wallet_funding_minor": funding_minor} if refund_funding else {}),
            **({"wallet_funding_id": str(refund_funding.id)} if refund_funding else {}),
            "store_credit_grant_id": str(store_credit_grant.id)
            if store_credit_grant
            else None,
            "cash_payment_confirmed": bool(operation or journal)
            and store_credit_grant is None,
            "line": line,
            "journal_id": str(journal.id) if journal else None,
        },
        settled_at=now,
    )
    db.add(fact)
    db.flush()
    from . import store_credit

    store_credit.restore(db, order, fact, line)
    if kind == "dispute":
        from .dispute_models import DisputeItem
        from .refund_execution import balance, reserved

        held = db.get(DisputeItem, (ident, item.id))
        consumed = (
            sum(
                f["amount_minor"]
                for f in operation.funding
                if f["item_id"] == str(item.id) and f["account"] == "seller_disputed"
            )
            if operation
            else 0
        )
        other = 0
        for claim in db.scalars(
            select(DisputeItem).where(
                DisputeItem.item_id == item.id, DisputeItem.case_id != ident
            )
        ):
            if not settled_source(db, "dispute", claim.case_id, item.id):
                other += claim.held_minor
        leftover = min(
            max(0, held.held_minor - consumed),
            max(
                0,
                balance(db, item.id, "seller_disputed")
                - other
                - reserved(
                    db,
                    item.id,
                    "seller_disputed",
                    excluding=operation.id if operation else None,
                ),
            ),
        )
        if leftover:
            ledger.transfer(
                db,
                order.store_id,
                item.id,
                ledger.ProceedsTransfer(
                    operation_id=fact.id,
                    authority_id=str(fact.id),
                    authority_kind="dispute_resolved",
                    source="seller_disputed",
                    target="seller_held",
                    amount_minor=leftover,
                ),
                now=now,
            )
    rebase(db, item, fact, now)
    db.flush()
    if kind == "cancellation" and fact.outcome == "refunded":
        from api.infrastructure.jobs import service as jobs

        jobs.enqueue(
            db,
            "commerce.refund.stock",
            {"order_id": order.id, "settlement_id": fact.id},
        )
    return fact


def finish_kept(db, user, order_id, case_id, *, now=None):
    from . import disputes, return_readiness

    now = now or utcnow()
    order, case = disputes.access(db, user, order_id, case_id, lock=True)
    view = disputes.view(db, case, now=now, messages=False)
    r = return_readiness.project(view)
    if not r["outcome_ready"]:
        reject("The current outcome is still under review")
    outcomes = (
        view["human_decision"]["outcomes"]
        if view["human_decision"]
        else {i["item_id"]: view["resolution"]["outcome"] for i in view["items"]}
    )
    for item in view["items"]:
        if outcomes.get(item["item_id"]) == "keep_without_refund":
            from .after_sales_models import RefundOperation

            pending = list(
                db.scalars(
                    select(RefundOperation).where(
                        RefundOperation.source_kind == "dispute",
                        RefundOperation.source_id == case.id,
                    )
                )
            )
            for op in pending:
                if any(i["item_id"] == item["item_id"] for i in op.plan["items"]):
                    if op.state in {"prepared", "awaiting_confirmation"}:
                        op.state = "cancelled"
                        db.flush()
                    elif op.state in {
                        "submitting",
                        "unknown",
                        "pending",
                        "needs_review",
                        "failed",
                    }:
                        reject(
                            "Reconcile the in-flight refund before changing its financial outcome"
                        )
            record(
                db,
                order,
                "dispute",
                case.id,
                {
                    "item_id": item["item_id"],
                    "refund_quantity": "0",
                    "case_quantity": item["quantity"],
                    "reason": "kept",
                    "commission_reversal_minor": 0,
                },
                now=now,
                outcome="kept",
            )
    return {"recorded": True, "refund_completed": False, "funds_released": False}


def stock(
    db,
    actor_id,
    settlement_id,
    client_id,
    disposition,
    resalable,
    *,
    now=None,
    automatic=False,
):
    from .order_models import CheckoutOrder
    from .payment_models import StockAllocation

    now = now or utcnow()
    stub = db.get(AfterSaleSettlement, settlement_id)
    if not stub:
        reject("Stock outcome unavailable", 404)
    order = db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == stub.order_id).with_for_update()
    )
    store = db.scalar(select(Store).where(Store.id == order.store_id).with_for_update())
    if store.owner_id != actor_id:
        reject("Only the store owner can assess returned stock", 403)
    hashed = ledger.digest([str(actor_id), str(client_id), disposition, resalable])
    old = db.scalar(
        select(RefundStockOutcome).where(RefundStockOutcome.settlement_id == stub.id)
    )
    if old:
        if old.fingerprint != hashed and not automatic:
            reject("This returned-stock outcome is already recorded")
        return {
            "disposition": old.disposition,
            "quantity_base": text(old.quantity_base),
        }
    if stub.outcome != "refunded" or stub.quantity <= 0:
        reject("A verified quantity refund is required before stock restoration")
    item = db.get(LedgerItem, stub.item_id)
    selection = item.terms["selection"]
    quantity = (
        Fraction(selection["base_quantity"])
        * Fraction(stub.quantity)
        / Fraction(item.quantity)
    )
    base = Decimal(quantity.numerator) / Decimal(quantity.denominator)
    if base != base.quantize(Decimal(".000001")):
        reject("Returned stock cannot be represented exactly")
    if stub.source_kind == "dispute":
        from .after_sales_models import ReturnCompletion

        confirmed = db.scalar(
            select(ReturnCompletion.id).where(
                ReturnCompletion.case_id == stub.source_id,
                ReturnCompletion.item_id == item.id,
            )
        )
        if disposition == "restock" and not confirmed:
            reject("Inspect and confirm actual returned goods before restocking")
    elif stub.source_kind != "cancellation":
        reject("This adjustment does not restore physical stock")
    if disposition == "restock" and not resalable:
        reject(
            "Confirm these are the original, resalable items; opened/perishable food is not restockable here"
        )
    product = db.scalar(
        select(CatalogProduct)
        .where(CatalogProduct.id == UUID(selection["product_id"]))
        .with_for_update()
    )
    variant = db.scalar(
        select(CatalogVariant)
        .where(CatalogVariant.id == UUID(selection["variant_id"]))
        .with_for_update()
    )
    if (
        not product
        or product.store_id != store.id
        or not variant
        or variant.product_id != product.id
    ):
        reject("Original stock selection needs review")
    if product.quantity_kind == "count" and base != base.to_integral_value():
        reject("Restore whole physical items only")
    allocated = db.scalar(
        select(StockAllocation.quantity_base).where(
            StockAllocation.order_id == order.id,
            StockAllocation.variant_id == variant.id,
        )
    )
    previous = db.execute(
        select(RefundStockOutcome.quantity_base)
        .join(
            AfterSaleSettlement,
            AfterSaleSettlement.id == RefundStockOutcome.settlement_id,
        )
        .join(LedgerItem, LedgerItem.id == AfterSaleSettlement.item_id)
        .where(
            AfterSaleSettlement.order_id == order.id,
            LedgerItem.terms["selection"]["variant_id"].astext == str(variant.id),
            RefundStockOutcome.disposition == "restock",
        )
    ).scalars()
    if not allocated or sum(previous, Decimal(0)) + base > allocated:
        reject("Restored quantity exceeds the original stock allocation")
    if disposition == "restock":
        if variant.on_hand_base + base > MAX_QUANTITY:
            reject("Stock exceeds the supported quantity")
        variant.on_hand_base += base
        variant.version += 1
        product.version += 1
    db.add(
        RefundStockOutcome(
            settlement_id=stub.id,
            actor_id=actor_id,
            client_id=client_id,
            fingerprint=hashed,
            disposition=disposition,
            quantity_base=base,
            recorded_at=now,
        )
    )
    db.flush()
    if disposition == "restock":
        from api.modules.catalog.models import StockMovement

        db.add(
            StockMovement(
                variant_id=variant.id,
                unit_id=UUID(selection["unit_id"]),
                actor_id=actor_id,
                command_id=client_id,
                fingerprint=hashed,
                kind="restock",
                quantity=stub.quantity,
                delta_base=base,
                balance_after=variant.on_hand_base,
                reason="Verified after-sales stock outcome",
                created_at=now,
            )
        )
        db.flush()
    return {"disposition": disposition, "quantity_base": text(base)}


def auto_stock(db, event):
    from uuid import uuid5

    fact = db.get(AfterSaleSettlement, UUID(event.refs["settlement_id"]))
    if (
        not fact
        or str(fact.order_id) != event.refs["order_id"]
        or fact.source_kind != "cancellation"
    ):
        return
    from .order_models import CheckoutOrder

    order = db.get(CheckoutOrder, fact.order_id)
    stock(
        db,
        db.get(Store, order.store_id).owner_id,
        fact.id,
        uuid5(fact.id, "automatic-cancel-stock"),
        "restock",
        True,
        automatic=True,
    )


def case_status(db, case_id, items):
    facts = list(
        db.scalars(
            select(AfterSaleSettlement).where(
                AfterSaleSettlement.source_kind == "dispute",
                AfterSaleSettlement.source_id == case_id,
            )
        )
    )
    done = {str(f.item_id) for f in facts}
    complete = bool(items) and all(i["item_id"] in done for i in items)
    return {
        "settlement_complete": complete,
        "refund_completed": complete and any(f.outcome == "refunded" for f in facts),
        "settled_item_ids": sorted(done),
    }
