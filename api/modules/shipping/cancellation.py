"""Cancel an original future label once; canonical reads retain refund authority."""

import json
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import cancellations
from api.modules.commerce.cancellation_models import (
    CancellationItem,
    RequestCancellation,
)
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import OrderFulfilment

from . import booking, crypto, pickup, service
from .models import ShippingBooking as Booking
from .models import ShippingBookingRead as Read
from .models import ShippingCancellation as Cancellation
from .models import ShippingOperation as Operation
from .provider import ShippingUnavailable


def requested(db, order, now):
    """Only final cancellations covering every purchased quantity authorize a write."""
    requests = list(
        db.scalars(
            select(RequestCancellation).where(RequestCancellation.order_id == order.id)
        )
    )
    final = [
        r.id
        for r in requests
        if cancellations.view(db, r, now=now)["state"] == "refund_pending"
    ]
    if not final:
        return False, False
    items = list(db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id)))
    totals = {}
    for line in db.scalars(
        select(CancellationItem).where(CancellationItem.request_id.in_(final))
    ):
        totals[line.item_id] = totals.get(line.item_id, 0) + line.quantity
    return True, bool(items) and all(totals.get(i.id, 0) == i.quantity for i in items)


def latest(db, row, config):
    observations = list(
        db.scalars(
            select(Read)
            .where(Read.booking_id == row.id, Read.outcome == "verified")
            .order_by(Read.created_at.desc(), Read.id.desc())
            .limit(101)
        )
    )
    if not observations or len(observations) > 100:
        raise ValueError("Canonical history needs review")
    value = json.loads(
        crypto.open_text(row.encrypted_latest, booking.aad(row, "latest"), config)
    )
    values = [pickup.evidence(row, observation, config) for observation in observations]
    if value not in values or any(pickup.status(v) in pickup.COLLECTED for v in values):
        raise ValueError("Collection history needs review")
    return pickup.status(value)


def eligible(db, order, row, config, now):
    from api.modules.commerce import shipments

    physical = db.get(OrderFulfilment, order.id)
    if (
        not shipments.paid_scope(db, order)
        or not physical
        or physical.state == "dispatched"
    ):
        raise ValueError("Order requires delivery reconciliation")
    op = db.get(Operation, row.quote_id)
    source = (
        json.loads(
            crypto.open_text(op.encrypted_request, service.aad(op, "request"), config)
        )
        if op
        else {}
    )
    terms = order.snapshot.get("fulfilment", {}).get("terms", {})
    from api.v1.app.store.models.store_model import Store

    store = db.get(Store, order.store_id)
    if (
        order.snapshot.get("fulfilment", {}).get("method") != "delivery"
        or not store
        or row.actor_id != store.owner_id
        or row.store_id != order.store_id
        or not source.get("paid_root")
        or source["paid_root"] != terms.get("shipping_quote_id")
        or not source.get("paid_scope")
        or not op
        or op.scope != row.scope
        or op.store_id != row.store_id
    ):
        raise ValueError("Original paid label needs review")
    scheduled = date.fromisoformat(source["command"]["pickup_date"])
    if scheduled <= now.astimezone(ZoneInfo(config.SHIPPING_TIMEZONE)).date():
        raise ValueError("Only future scheduled labels can be cancelled automatically")


async def process(factory, ident, config, *, adapter=None, now=None):
    service.configure(config)
    now = now or utcnow()
    lease = None
    with factory.begin() as db:
        stub = db.get(Booking, ident)
        if not stub or not stub.order_id or stub.scope != service.scope(config):
            return "irrelevant"
        # Match commerce's lock order; provider I/O runs only after commit.
        order = db.get(CheckoutOrder, stub.order_id, with_for_update=True)
        row = db.get(Booking, ident, with_for_update=True, populate_existing=True)
        if not order or row.scope != service.scope(config) or not row.provider_id:
            return "unavailable"
        active, full = requested(db, order, now)
        if not active:
            return "irrelevant"
        intent = db.get(Cancellation, ident, with_for_update=True)
        if row.state != "verified" or row.read_claim or not row.encrypted_latest:
            return "awaiting_lookup"
        try:
            status = latest(db, row, config)
            if status in pickup.CANCELLED:
                if intent:
                    intent.state, intent.reason, intent.checked_at = (
                        "confirmed",
                        "canonical_cancellation",
                        now,
                    )
                return "confirmed"
            if intent:
                # A crash/timeout after the durable fence must never repeat the POST.
                return intent.state
            if not full:
                raise ValueError("Partial cancellation requires parcel reconciliation")
            eligible(db, order, row, config, now)
            if status not in {"pending", "confirmed"}:
                raise ValueError("Shipment is no longer scheduled")
        except (ValueError, TypeError, KeyError):
            if not intent:
                db.add(
                    Cancellation(
                        booking_id=row.id,
                        order_id=order.id,
                        scope=row.scope,
                        provider_id=row.provider_id,
                        state="review",
                        reason="scheduled_cancellation_unavailable",
                        created_at=now,
                        checked_at=now,
                    )
                )
            else:
                intent.state, intent.reason, intent.checked_at = (
                    "review",
                    "collection_or_scope_review",
                    now,
                )
            return "review"
        lease = service.reserve(db, config, now)
        db.add(
            Cancellation(
                booking_id=row.id,
                order_id=order.id,
                scope=row.scope,
                provider_id=row.provider_id,
                state="submitting",
                reason="buyer_full_cancellation",
                created_at=now,
                submitted_at=now,
            )
        )
        reference = row.provider_id
    api = adapter or service.adapter_for(config)
    state, reason, retry = "unknown", "submission_uncertain", 0
    try:
        await api.cancel(reference)
        state, reason = "waiting", "awaiting_canonical_cancellation"
    except ShippingUnavailable as error:
        retry = error.retry_after
        if error.status == 400:
            state, reason = "review", "provider_rejected_cancellation"
    except (TimeoutError, ValueError, OSError):
        pass
    finally:
        try:
            if adapter is None:
                await api.close()
        finally:
            service.release(factory, config, lease, retry)
    with factory.begin() as db:
        intent = db.get(Cancellation, ident, with_for_update=True)
        # Do not overwrite a concurrent verified canonical result.
        if intent.state == "submitting":
            intent.state, intent.reason, intent.checked_at = state, reason, utcnow()
    return state


def wake_order(db, order, now):
    """Commit a tracking wake with a final cancellation, without provider I/O."""
    from api.v1.utils.config import settings

    from . import tracking

    if not settings.SHIPPING_ENABLED or not settings.SHIPPING_TRACKING_ENABLED:
        return
    try:
        tracking.configure(settings)
        scope = service.scope(settings)
    except ValueError:
        # The cancellation remains durable; correctly configured polling catches up.
        return
    for row in db.scalars(
        select(Booking)
        .where(Booking.order_id == order.id, Booking.scope == scope)
        .order_by(Booking.id)
    ):
        tracking.wake(db, row, settings, now)
