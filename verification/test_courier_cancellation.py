"""Durable scheduled cancellation fences; provider acknowledgment is never finality."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.shipbubble_adapter import ShipbubblePreparation
from api.modules.commerce import cancellations
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.shipping import cancellation, pickup, service
from api.modules.shipping.models import ShippingCancellation as Intent
from verification.test_courier_pickup import (
    CanonicalAPI,
    bookings,
    buyer_cart,
    catalog,
    chat,
    command,
    courier,
    identity,
    paid_delivery,
    post,
    read,
    refresh,
    shipping,
    work,
)
from verification.test_shipping_preparation import reset

pytestmark = pytest.mark.integration


class CancelAPI(CanonicalAPI):
    def __init__(self, factory, cfg):
        super().__init__(factory, cfg)
        self.cancels = []
        self.timeout = False
        self.reject = False

    async def cancel(self, reference):
        from api.modules.shipping.provider import ShippingUnavailable

        self.cancels.append(reference)
        if self.timeout:
            raise TimeoutError()
        if self.reject:
            raise ShippingUnavailable(400)


def setup(c, *, partial=False, wait=False):
    assert post(c, "ship", command(read(c))).status_code == 200
    api = CancelAPI(c[0], c[2])
    for ident, _ in bookings(c):
        refresh(c, api, ident)
    with c[0].begin() as db:
        order = db.get(CheckoutOrder, c[1])
        items = list(
            db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id))
        )
        cancellations.request(
            db,
            order.buyer_id,
            order.id,
            cancellations.Request(
                client_id=uuid4(),
                mode="wait_for_seller" if wait else "cancel_now",
                reason="Buyer cancels before courier collection",
                items=[
                    {
                        "item_id": i.id,
                        "quantity": str(i.quantity / 2 if partial else i.quantity),
                    }
                    for i in items
                ],
            ),
        )
    return api


def run(c, api, ident, **kwargs):
    reset((c[0], None, c[2]))
    return asyncio.run(cancellation.process(c[0], ident, c[2], adapter=api, **kwargs))


def test_success_waits_for_canonical_confirmation_and_never_repeats_post(courier):
    c = courier
    api = setup(c)
    for ident, ref in bookings(c):
        assert run(c, api, ident) == "waiting"
        assert run(c, api, ident) == "waiting"
        with c[0]() as db:
            assert pickup.cancellation_pending(db, db.get(CheckoutOrder, c[1]), c[2])
        api.statuses[ref] = "cancelled"
        refresh(c, api, ident)
        assert run(c, api, ident) == "confirmed"
    assert len(api.cancels) == 2
    with c[0]() as db:
        assert not pickup.cancellation_pending(db, db.get(CheckoutOrder, c[1]), c[2])
        assert all(
            r.state == "confirmed"
            for r in db.scalars(select(Intent).where(Intent.order_id == c[1]))
        )
    value = read(c)
    courier = value["tracking"]["courier_booking"]
    assert courier["state"] == "cancelled"
    assert len(courier["parcels"]) == 2
    assert all(
        p["courier_status"] == "Cancelled" and p["waybill_path"] is None
        for p in courier["parcels"]
    )
    assert not courier["can_book"] and not courier["can_record_collection"]
    assert not value["tracking"]["handover_verified"]
    assert not read(c)["funds_released"]


@pytest.mark.parametrize("failure", ["timeout", "reject", "crash"])
def test_uncertain_or_rejected_submission_is_not_replayed(courier, failure):
    c = courier
    api = setup(c)
    ident, ref = bookings(c)[0]
    if failure == "crash":
        from api.modules.shipping.models import ShippingBooking

        with c[0].begin() as db:
            row = db.get(ShippingBooking, ident)
            db.add(
                Intent(
                    booking_id=ident,
                    order_id=c[1],
                    scope=row.scope,
                    provider_id=ref,
                    state="submitting",
                    reason="buyer_full_cancellation",
                    created_at=utcnow(),
                    submitted_at=utcnow(),
                )
            )
    else:
        setattr(api, failure, True)
        assert run(c, api, ident) == ("review" if failure == "reject" else "unknown")
    for _ in range(2):
        run(c, api, ident)
    assert len(api.cancels) == (0 if failure == "crash" else 1)
    api.statuses[ref] = "cancelled"
    refresh(c, api, ident)
    assert run(c, api, ident) == "confirmed"


@pytest.mark.parametrize(
    "kind", ["partial", "waiting", "same_day", "collected", "scope"]
)
def test_ineligible_scope_never_submits(courier, kind):
    c = courier
    api = setup(c, partial=kind == "partial", wait=kind == "waiting")
    ident, ref = bookings(c)[0]
    kwargs = {}
    if kind == "same_day":
        kwargs["now"] = utcnow() + timedelta(days=2)
    if kind == "collected":
        api.statuses[ref] = "picked_up"
        refresh(c, api, ident)
    if kind == "scope":
        c = (
            *c[:2],
            c[2].model_copy(
                update={"SHIPBUBBLE_API_KEY": SecretStr("sb_sandbox_other_account")}
            ),
            *c[3:],
        )
    assert run(c, api, ident, **kwargs) in {"review", "irrelevant"}
    assert not api.cancels


def test_submission_fence_and_label_binding_are_immutable(courier):
    c = courier
    api = setup(c)
    ident, _ = bookings(c)[0]
    assert run(c, api, ident) == "waiting"
    for update in [
        "submitted_at=NULL",
        "provider_id='SB-another-label'",
        "order_id=gen_random_uuid()",
    ]:
        with pytest.raises(DBAPIError):
            with c[0].begin() as db:
                db.execute(
                    text(
                        "UPDATE shipping_cancellations SET "
                        + update
                        + " WHERE booking_id=:id"
                    ),
                    {"id": ident},
                )
    with pytest.raises(DBAPIError, match="Archive courier cancellation history"):
        from importlib import import_module

        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        migration = import_module(
            "api.v1.database.migrations.versions.t02k20261202_courier_cancellations"
        )
        with c[0].begin() as db:
            with Operations.context(MigrationContext.configure(db.connection())):
                migration.downgrade()


def test_transport_uses_published_cancel_endpoint_and_accepts_no_data_envelope(courier):
    c = courier
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path))
        return httpx.Response(
            200,
            json={"status": "success", "message": "Shipment successfully cancelled"},
        )

    async def exercise():
        api = ShipbubblePreparation(c[2], transport=httpx.MockTransport(handler))
        try:
            await api.cancel("SB-synthetic-label")
            with pytest.raises(ValueError):
                await api.cancel("../another-endpoint")
        finally:
            await api.close()

    asyncio.run(exercise())
    assert seen == [("POST", "/v1/shipping/labels/cancel/SB-synthetic-label")]


def test_tracking_worker_recovers_cancelled_label_without_repeating_submission(
    courier, monkeypatch
):
    from sqlalchemy import delete

    from api.infrastructure.jobs.models import OutboxEvent
    from api.modules.shipping import tracking
    from api.modules.shipping.models import ShippingBooking, ShippingTrackingCursor

    c = courier
    cfg = c[2].model_copy(update={"SHIPPING_TRACKING_ENABLED": True})
    monkeypatch.setattr("api.v1.utils.config.settings", cfg)
    api = setup(c)
    pairs = bookings(c)
    ident, ref = pairs[0]
    with c[0]() as db:
        event_ids = [db.get(ShippingTrackingCursor, key).event_id for key, _ in pairs]
        assert len(event_ids) == 2 and all(event_ids)
    booking_ids = [key for key, _ in pairs]
    try:
        for tick in range(2):
            reset((c[0], None, cfg))
            if tick:
                api.statuses[ref] = "cancelled"
            with c[0].begin() as db:
                cursor = tracking.wake(
                    db, db.get(ShippingBooking, ident), cfg, utcnow()
                )
                event = cursor.event_id
                event_ids.append(event)
            outcome = asyncio.run(
                tracking.process_event(c[0], event, config=cfg, adapter=api)
            )
            assert outcome == ("verified" if tick else "unavailable")
            with c[0].begin() as db:
                db.get(OutboxEvent, event).status = "completed"
        assert api.cancels == [ref]
        # The second tick canonical read is finality, a third tick just observes it.
        assert run(c, api, ident) == "confirmed"
        with c[0]() as db:
            assert db.get(Intent, ident).state == "confirmed"
    finally:
        with c[0].begin() as db:
            db.execute(
                delete(ShippingTrackingCursor).where(
                    ShippingTrackingCursor.booking_id.in_(booking_ids)
                )
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(event_ids)))
