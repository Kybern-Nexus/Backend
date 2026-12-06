"""Exact remaining shipment scope, immutable packing checks and handover quantities."""

from decimal import Decimal
from uuid import UUID, uuid4, uuid5

from sqlalchemy import func, select

from api.modules.catalog.precision import text

from .ledger import digest
from .ledger_models import LedgerItem
from .packing_models import PackingScope
from .service import reject

NAMESPACE = UUID("34ecb451-10c0-4673-8ee3-d951c7d97559")


def plan(db, order, *, now=None):
    from . import cancellations
    from .after_sales_models import RefundOperation
    from .after_sales_settlement import retired
    from .receipts import receipt_evidence
    from .shipment_models import OrderFulfilment

    proof = receipt_evidence(db, order.id)
    physical = db.get(OrderFulfilment, order.id)
    packed = (
        latest(db, order.id) if physical and physical.state == "dispatched" else None
    )
    frozen = (proof.data.get("item_quantities") if proof else None) or (
        packed.quantities if packed else None
    )
    if (proof or (physical and physical.state == "dispatched")) and frozen is None:
        frozen = {
            str(i.id): text(i.quantity)
            for i in db.scalars(
                select(LedgerItem).where(LedgerItem.order_id == order.id)
            )
            if not proof or str(i.id) in proof.data.get("item_ids", [])
        }
    items = []
    quantities = {}
    partial = False
    for item in db.scalars(
        select(LedgerItem)
        .where(LedgerItem.order_id == order.id)
        .order_by(LedgerItem.id)
    ):
        qty = max(
            Decimal(0),
            item.quantity
            - cancellations.held_quantity(db, item.id)
            - retired(db, item.id, excluding_cancellations=True),
        )
        if frozen is not None:
            qty = Decimal(frozen.get(str(item.id), "0"))
        partial = partial or qty != item.quantity
        s = item.terms["selection"]
        items.append(
            {
                "item_id": str(item.id),
                "product_name": s["product_name"],
                "variant_name": s["variant_name"],
                "unit_name": s["unit_name"],
                "original_quantity": text(item.quantity),
                "quantity": text(qty),
            }
        )
        if qty:
            quantities[str(item.id)] = text(qty)
    version = uuid5(NAMESPACE, digest([str(order.id), quantities]))
    waiting = frozen is None and any(
        cancellations.view(db, r, now=now)["state"] == "waiting_for_seller"
        for r in db.scalars(
            select(cancellations.RequestCancellation).where(
                cancellations.RequestCancellation.order_id == order.id
            )
        )
    )
    refund_pending = frozen is None and any(
        any(Decimal(line["refund_quantity"]) > 0 for line in op.plan["items"])
        for op in db.scalars(
            select(RefundOperation).where(
                RefundOperation.order_id == order.id,
                RefundOperation.bank_paid_at.is_(None),
                RefundOperation.state.in_(
                    [
                        "awaiting_confirmation",
                        "prepared",
                        "submitting",
                        "unknown",
                        "pending",
                        "failed",
                        "needs_review",
                    ]
                ),
            )
        )
    )
    from api.modules.buyer_wallet.models import WalletRefund

    if frozen is None and db.scalar(
        select(WalletRefund.id).where(WalletRefund.order_id == order.id).limit(1)
    ):
        refund_pending = True
    return {
        "refund_pending": refund_pending,
        "waiting_for_decision": waiting,
        "items": items,
        "item_quantities": quantities,
        "scope_version": str(version),
        "partial": partial,
    }


def latest(db, order_id):
    return db.scalar(
        select(PackingScope)
        .where(PackingScope.order_id == order_id)
        .order_by(PackingScope.sequence.desc())
        .limit(1)
    )


def matches(db, order, current):
    packed = latest(db, order.id)
    return (
        packed.scope_version == UUID(current["scope_version"])
        if packed
        else not current["partial"]
    )


def validate(current, command, *, physical=False):
    if physical and current.get("refund_pending"):
        reject("Refund processing must be resolved before the final shipment handover")
    if physical and current["waiting_for_decision"]:
        reject(
            "The seller-response wait must finish before the final shipment handover"
        )
    supplied = getattr(command, "expected_scope_version", None)
    if (current["partial"] and supplied is None) or (
        supplied and str(supplied) != current["scope_version"]
    ):
        reject("Review the current eligible item quantities before fulfilment")
    if not current["item_quantities"]:
        reject("All item quantities are held; fulfilment is paused")


def record(db, order, command, current, now):
    prior = latest(db, order.id)
    if prior and now < prior.occurred_at:
        reject("Packing review cannot precede recorded history")
    row = PackingScope(
        id=uuid4(),
        order_id=order.id,
        client_id=command.client_id,
        fingerprint=digest(command.model_dump(mode="json", exclude_none=True)),
        scope_version=UUID(current["scope_version"]),
        quantities=current["item_quantities"],
        sequence=(
            db.scalar(
                select(func.coalesce(func.max(PackingScope.sequence), 0)).where(
                    PackingScope.order_id == order.id
                )
            )
            + 1
        ),
        occurred_at=now,
    )
    db.add(row)
    db.flush()
    return row
