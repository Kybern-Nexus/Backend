"""Paid-item fulfilment foundation. Seller activity is never verified receipt.

Readiness, explicit deadline decisions and secure handover use shipment_lifecycle.
No carrier booking, refund or release is performed.
"""

import copy
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, func, or_, cast, Text
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from .ledger import digest
from .ledger_models import LedgerItem, LedgerJournal
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt, PaymentRecovery, StockAllocation
from .shipment_models import OrderFulfilment, FulfilmentItem, FulfilmentEvent
from .service import reject
from .fulfilment import merchant_store


class Packing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    expected_scope_version: UUID | None = None
    selection_checked: Annotated[bool, Field(strict=True)]
    packed: Annotated[bool, Field(strict=True)]

    @model_validator(mode="after")
    def consent(self):
        if not self.selection_checked or not self.packed:
            raise ValueError("Check the ordered selections and confirm packing")
        return self


class Dispatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    expected_scope_version: UUID | None = None
    handed_to_carrier: Annotated[bool, Field(strict=True)]
    carrier: str = Field(default="", max_length=100)
    tracking_reference: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def consent(self):
        if not self.handed_to_carrier:
            raise ValueError("Confirm actual handover to the carrier")
        return self


def paid_scope(db, order):
    if order.status != "paid":
        return None
    from api.modules.buyer_wallet.models import WalletRefund
    if db.scalar(select(WalletRefund.id).where(WalletRefund.order_id == order.id).limit(1)):
        return None
    attempt = db.scalar(
        select(PaymentAttempt).where(
            PaymentAttempt.order_id == order.id, PaymentAttempt.state == "confirmed"
        )
    )
    if (
        not attempt
        or not attempt.settled_terms
        or attempt.settled_terms.get("authority") != "confirmed_payment"
    ):
        return None
    if db.scalar(
        select(PaymentRecovery.attempt_id)
        .join(PaymentAttempt, PaymentAttempt.id == PaymentRecovery.attempt_id)
        .where(PaymentAttempt.order_id == order.id, PaymentRecovery.state == "open")
        .limit(1)
    ):
        return None
    journal = db.scalar(
        select(LedgerJournal).where(
            LedgerJournal.order_id == order.id,
            LedgerJournal.attempt_id == attempt.id,
            LedgerJournal.kind == "sale_allocation",
            LedgerJournal.sealed.is_(True),
        )
    )
    if (
        not journal
        or journal.amount_minor != attempt.settled_terms["payable_total_minor"]
    ):
        return None
    items = list(
        db.scalars(
            select(LedgerItem).where(
                LedgerItem.order_id == order.id, LedgerItem.attempt_id == attempt.id
            )
        )
    )
    if {str(i.line_key) for i in items} != {i["key"] for i in order.snapshot["items"]}:
        return None
    required = defaultdict(Decimal)
    for line in order.snapshot["items"]:
        required[UUID(line["variant_id"])] += Decimal(line["base_quantity"])
    allocated = {
        r.variant_id: r.quantity_base
        for r in db.scalars(
            select(StockAllocation).where(StockAllocation.order_id == order.id)
        )
    }
    if dict(required) != allocated:
        return None
    return attempt, items


@observed("fulfilment.record")
def ensure(db, order, *, now=None):
    """Called under the payment/order lock after financial allocation, once."""
    old = db.get(OrderFulfilment, order.id)
    if old:
        return old
    scope = paid_scope(db, order)
    if not scope:
        return None
    attempt, items = scope
    frozen = order.snapshot["fulfilment"]
    if frozen.get("status") != "confirmed" or frozen.get("method") not in {
        "pickup",
        "delivery",
    }:
        reject("Confirmed fulfilment terms required")
    method = frozen["method"]
    days = frozen["terms"].get(
        "ready_within_days" if method == "pickup" else "dispatch_within_days"
    )
    if type(days) is not int or not 1 <= days <= 7:
        reject("A confirmed promise within seven days is required")
    now = now or utcnow()
    paid_at = datetime.fromisoformat(attempt.settled_terms["commission_locked_at"])
    row = OrderFulfilment(
        order_id=order.id,
        attempt_id=attempt.id,
        method=method,
        state="preparing",
        revision=0,
        paid_at=paid_at,
        action_due_at=paid_at + timedelta(days=days),
        terms=copy.deepcopy(frozen),
        created_at=now,
    )
    db.add(row)
    db.flush()
    for item in items:
        db.add(
            FulfilmentItem(order_id=order.id, item_id=item.id, quantity=item.quantity)
        )
    event = FulfilmentEvent(
        order_id=order.id,
        client_id=attempt.id,
        kind="payment_confirmed",
        fingerprint=digest({"attempt": str(attempt.id), "kind": "payment_confirmed"}),
        data={},
        occurred_at=paid_at,
    )
    db.add(event)
    db.flush()
    from api.modules.notifications.order_updates import publish

    publish(db, event)
    return row


def view(db, order, *, now=None):
    row = db.get(OrderFulfilment, order.id)
    if not row:
        return None
    now = now or utcnow()
    events = list(
        db.scalars(
            select(FulfilmentEvent)
            .where(FulfilmentEvent.order_id == order.id)
            .order_by(FulfilmentEvent.occurred_at, FulfilmentEvent.id)
        )
    )
    overdue = row.state != "dispatched" and row.action_due_at <= now
    blocked = paid_scope(db, order) is None
    actions = []
    if not overdue and not blocked:
        if row.state == "preparing":
            actions = ["pack"]
        elif row.state == "packed" and row.method == "delivery":
            actions = ["dispatch"]
    result = {
        "state": row.state,
        "revision": row.revision,
        "method": row.method,
        "paid_at": row.paid_at,
        "action_due_at": row.action_due_at,
        "deadline_missed": overdue,
        "buyer_decision_required": overdue,
        "payment_blocked": blocked,
        "merchant_actions_available": bool(actions),
        "actions": actions,
        "provider_booking_available": False,
        "handover_verified": False,
        "release_clock_started": False,
        "collection_deadline": None,
        "pickup_ready_notified": False,
        "timeline": [
            {
                "kind": e.kind,
                "occurred_at": e.occurred_at,
                "source": "payment_record"
                if e.kind == "payment_confirmed"
                else "carrier_reported" if e.data.get("source") == "carrier_verified"
                else "merchant_reported",
                **{
                    k: v
                    for k, v in e.data.items()
                    if k in {"carrier", "tracking_reference"}
                },
            }
            for e in events
        ],
    }

    from .shipment_lifecycle import decorate

    result = decorate(db, order, row, result, now=now)
    from . import cancellations

    result["cancellation_summary"] = cancellations.summary(db, order, now=now)
    result["refund_execution_pending"] = bool(
        result["refund_execution_pending"]
        or result["cancellation_summary"]["refund_execution_pending"]
    )
    if result["cancellation_requested"]:
        from .after_sales_settlement import retired

        result["refund_execution_pending"] = result["cancellation_summary"][
            "refund_execution_pending"
        ] or any(
            retired(db, i.id) < i.quantity
            for i in db.scalars(
                select(LedgerItem).where(LedgerItem.order_id == order.id)
            )
        )
    result["collection_source"] = next((
        e["source"] for e in result["timeline"] if e["kind"] == "dispatched"
    ), None)
    from . import fulfilment_scope

    planned = fulfilment_scope.plan(db, order, now=now)
    result["eligible_items"] = planned["items"]
    result["scope_version"] = planned["scope_version"]
    packed_scope = fulfilment_scope.latest(db, order.id)
    result["packing_revision"] = packed_scope.sequence if packed_scope else 0
    result["packing_scope_changed"] = (
        row.state == "packed" and not fulfilment_scope.matches(db, order, planned)
    )
    result["dispatch_waiting_for_decision"] = planned["waiting_for_decision"]
    result["dispatch_waiting_for_refund"] = planned["refund_pending"]
    if planned["waiting_for_decision"] or planned["refund_pending"]:
        result["actions"] = [
            a for a in result["actions"] if a not in ("dispatch", "ready")
        ]
        result["buyer_actions"] = [
            a
            for a in result["buyer_actions"]
            if a not in ("notice", "code", "handover")
        ]
        result["merchant_actions_available"] = bool(result["actions"])
    if not planned["item_quantities"]:
        result["actions"] = []
        result["buyer_actions"] = []
        result["merchant_actions_available"] = False
    elif (
        result["packing_scope_changed"]
        and not result["handover_verified"]
        and not result["cancellation_requested"]
    ):
        result["actions"] = (
            ["pack"]
            if not result["deadline_missed"] and not result["payment_blocked"]
            else []
        )
        result["buyer_actions"] = [
            a for a in result["buyer_actions"] if a in ("cancel", "extension_decision")
        ]
        result["merchant_actions_available"] = bool(result["actions"])
    if row.method == "delivery":
        from api.modules.shipping.collection import project
        from api.v1.utils.config import settings

        result["courier_booking"] = project(db, order, planned, settings)
        result["delivery_handover_available"] = False
    return result


@observed("fulfilment.advance")
def advance(db, user, order_id, command: Packing | Dispatch, *, now=None):
    """Merchant lifecycle under the owned HTTP boundary; no carrier or release action."""
    store = merchant_store(db, user)
    order = db.scalar(
        select(CheckoutOrder)
        .where(CheckoutOrder.id == order_id, CheckoutOrder.store_id == store.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        reject("Order unavailable", 404)
    row = ensure(db, order, now=now)
    if not row:
        reject("Verified paid stock and financial allocations required")
    kind = "packed" if isinstance(command, Packing) else "dispatched"
    fingerprint = digest(
        {"kind": kind, **command.model_dump(mode="json", exclude_none=True)}
    )
    previous = db.scalar(
        select(FulfilmentEvent).where(
            FulfilmentEvent.order_id == order.id,
            FulfilmentEvent.client_id == command.client_id,
        )
    )
    if previous:
        if previous.fingerprint != fingerprint:
            reject("This fulfilment command changed")
        return view(db, order, now=now)
    if not paid_scope(db, order):
        reject("Resolve the payment recovery before fulfilment")
    now = now or utcnow()
    latest = db.scalar(
        select(func.max(FulfilmentEvent.occurred_at)).where(
            FulfilmentEvent.order_id == order.id
        )
    )
    from .shipment_lifecycle import events as lifecycle_events

    if (latest and now < latest) or any(
        e.occurred_at > now for e in lifecycle_events(db, order.id)
    ):
        reject("Fulfilment activity cannot precede its recorded history")
    from . import fulfilment_scope
    from .packing_models import PackingScope

    prior_scope = db.scalar(
        select(PackingScope).where(
            PackingScope.order_id == order.id,
            PackingScope.client_id == command.client_id,
        )
    )
    if prior_scope:
        if prior_scope.fingerprint != digest(
            command.model_dump(mode="json", exclude_none=True)
        ):
            reject("Packing command changed")
        return view(db, order, now=now)
    tracked = view(db, order, now=now)
    if kind == "dispatched" and tracked["cancellation_summary"]["dispatch_paused"]:
        reject("Fulfilment is paused while item cancellation is pending")
    if tracked["cancellation_requested"] or tracked["handover_verified"]:
        reject("Fulfilment is closed to further preparation")
    if tracked["effective_due_at"] <= now:
        reject(
            "The original promise was missed. Buyer agreement is required before extending it."
        )
    if row.revision != command.expected_revision:
        reject("Fulfilment changed. Refresh the order.")
    if (kind == "packed" and row.state not in ("preparing", "packed")) or (
        kind == "dispatched" and (row.state != "packed" or row.method != "delivery")
    ):
        reject("This fulfilment action is not available at the current stage")
    planned = fulfilment_scope.plan(db, order, now=now)
    fulfilment_scope.validate(planned, command, physical=kind == "dispatched")
    if kind == "dispatched" and not fulfilment_scope.matches(db, order, planned):
        reject("Review and repack the changed item quantities")
    if kind == "packed":
        if row.state == "packed" and fulfilment_scope.matches(db, order, planned):
            reject("Packing quantities are already current")
        fulfilment_scope.record(db, order, command, planned, now)
        if row.state == "packed":
            return view(db, order, now=now)
    row.state = kind
    row.revision += 1
    data = (
        {}
        if kind == "packed"
        else {
            "carrier": command.carrier,
            "tracking_reference": command.tracking_reference,
        }
    )
    event = FulfilmentEvent(
        order_id=order.id,
        client_id=command.client_id,
        kind=kind,
        fingerprint=fingerprint,
        data=data,
        occurred_at=now,
    )
    db.add(event)
    db.flush()
    from api.modules.notifications.order_updates import publish

    publish(db, event)
    return view(db, order, now=now)


def merchant_record(db, order):
    from . import disputes
    from api.v1.app.user.models.user_model import User

    from .execution_models import ItemRelease

    released = db.scalar(
        select(func.count(ItemRelease.id)).where(ItemRelease.order_id == order.id)
    )
    buyer = db.get(User, order.buyer_id)
    name = (
        " ".join(v for v in [buyer.first_name, buyer.last_name] if v).strip()
        if buyer
        else ""
    )
    tracking = view(db, order)
    case_summary = disputes.summary(db, order)
    from .order_completion import project as completion

    shipping_booking = None
    from api.v1.utils.config import settings

    if settings.SHIPPING_ENABLED:
        try:
            from api.modules.shipping import booking as ship_booking
            from api.modules.shipping import tracking as ship_tracking
            from api.modules.shipping.models import (
                ShippingBooking,
                ShippingTrackingCursor,
            )

            ship_booking.configure(settings)
            rows = list(db.scalars(
                select(ShippingBooking)
                .where(ShippingBooking.order_id == order.id, ShippingBooking.store_id == order.store_id)
                .order_by(ShippingBooking.created_at, ShippingBooking.id)
            ))
            if rows:
                parcels = [
                    {**ship_booking.view(row, settings),
                     "tracking": ship_tracking.view(db, row, settings, cursor=db.get(ShippingTrackingCursor, row.id))}
                    for row in rows
                ]
                shipping_booking = {**parcels[0], "parcels": parcels, "parcel_count": len(parcels)}
                from api.modules.shipping import local_partners

                if local_partners.is_local_dispatch_booking(rows[0]):
                    shipping_booking["local_dispatch"] = local_partners.merchant_local_dispatch(
                        db, rows[0], settings
                    )
                    for parcel in parcels[:1]:
                        parcel["local_dispatch"] = shipping_booking["local_dispatch"]
        except Exception:
            shipping_booking = None
    return {
        "id": str(order.id),
        "reference": order.reference,
        "store_name": order.snapshot["store_name"],
        "buyer_name": name or "Buyer",
        "created_at": order.created_at,
        "items": [
            {
                k: line[k]
                for k in [
                    "product_name",
                    "variant_name",
                    "quantity",
                    "unit_name",
                    "total_minor",
                ]
            }
            for line in order.snapshot["items"]
        ],
        "known_total_minor": order.snapshot["known_total_minor"],
        "store_credit": order.snapshot.get("store_credit"),
        "goods_subtotal_minor": order.snapshot.get("goods_subtotal_minor"),
        "fulfilment": order.snapshot["fulfilment"],
        "tracking": tracking,
        "completion": completion(db, order, tracking, case_summary),
        "funds_released": bool(released),
        "disputes": case_summary,
        "shipping_booking": shipping_booking,
    }


def merchant_read(db, user, order_id):
    store = merchant_store(db, user)
    order = db.scalar(
        select(CheckoutOrder)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(CheckoutOrder.id == order_id, CheckoutOrder.store_id == store.id)
    )
    if not order:
        reject("Order unavailable", 404)
    return merchant_record(db, order)


def merchant_listing(db, user, *, page=1, state="all", query="", method="all"):
    store = merchant_store(db, user)
    condition = [CheckoutOrder.store_id == store.id]
    if method not in {"all", "pickup", "delivery"}:
        reject("Choose a valid fulfilment method", 422)
    if method != "all":
        condition.append(
            CheckoutOrder.snapshot["fulfilment"]["method"].astext == method
        )
    if state != "all":
        condition.append(OrderFulfilment.state == state)
    if query.strip():
        value = (
            "%"
            + query.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
            + "%"
        )
        condition.append(
            or_(
                CheckoutOrder.reference.ilike(value, escape="\\"),
                cast(CheckoutOrder.snapshot["items"], Text).ilike(value, escape="\\"),
            )
        )
    statement = (
        select(CheckoutOrder)
        .join(OrderFulfilment, OrderFulfilment.order_id == CheckoutOrder.id)
        .where(*condition)
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = list(
        db.scalars(
            statement.order_by(CheckoutOrder.created_at.desc(), CheckoutOrder.id.desc())
            .offset((page - 1) * 20)
            .limit(20)
        )
    )
    return {
        "store_name": store.store_name,
        "items": [merchant_record(db, order) for order in rows],
        "total": total,
        "page": page,
        "page_size": 20,
    }
