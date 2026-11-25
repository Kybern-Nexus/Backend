"""Real paid-order sources, participant destinations and no notification authority."""
# ruff: noqa: F401,F811

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import func, select

from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.commerce import receipts, shipments
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import (
    FulfilmentEvent,
    LifecycleEvent,
    OrderFulfilment,
)
from api.modules.notifications import events, order_updates, runner
from api.modules.notifications.models import EmailDelivery
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from verification.test_fulfilment_lifecycle import (
    act,
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    packing,
    perform,
    prepared,
    ready,
    scenario,
    work,
)
from verification.test_receipt_confirmation import (
    balance_snapshot,
    confirm,
    received,
    selection,
)

from verification.test_shipping_packing import paid_delivery, shipping

pytestmark = pytest.mark.integration


def source(factory, order_id, kind):
    with factory() as db:
        return db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == kind,
                OutboxEvent.refs["order_id"].astext == str(order_id),
            )
        )


def test_paid_order_source_is_atomic_deduplicated_and_uses_owned_destinations(funded):
    ctx, order, *_ = funded
    factory, seller, buyer, *_ = ctx
    oid = UUID(order["id"])
    event_id = source(factory, oid, "notifications.order_paid")
    assert event_id
    with factory.begin() as db:
        event = db.get(OutboxEvent, event_id)
        assert set(event.refs) == {"fulfilment_event_id", "order_id"}
        events.accept_event(db, event)
        events.accept_event(db, event)
    with factory() as db:
        rows = list(
            db.scalars(
                select(Notification).where(Notification.user_id.in_([buyer, seller]))
            )
        )
        rows = [row for row in rows if row.type == "order"]
        assert len(rows) == 2
        assert {row.user_id: row.href for row in rows} == {
            buyer: f"/orders/{oid}",
            seller: f"/seller/orders/{oid}",
        }
        assert (
            db.scalar(
                select(func.count())
                .select_from(EmailDelivery)
                .where(EmailDelivery.event_id == event_id)
            )
            == 2
        )
        assert all("released to the merchant" in row.body for row in rows)


def test_packing_does_not_alert_buyer_and_ready_does_not_acknowledge_collection(funded):
    ctx, order, *_ = funded
    factory, _seller, buyer, *_ = ctx
    oid = UUID(order["id"])
    act(funded, packing())
    assert source(factory, oid, "notifications.order_pickup_ready") is None
    result = perform(funded, "ready", merchant=True)
    assert result["tracking"]["collection_deadline"] is None
    event_id = source(factory, oid, "notifications.order_pickup_ready")
    with factory.begin() as db:
        events.accept_event(db, db.get(OutboxEvent, event_id))
    with factory() as db:
        row = db.scalar(select(Notification).where(Notification.user_id == buyer))
        assert row.title == "Order ready for pickup" and row.href == f"/orders/{oid}"
        assert not db.scalar(
            select(LifecycleEvent.id).where(
                LifecycleEvent.order_id == oid, LifecycleEvent.kind == "notice"
            )
        )
        tracked = shipments.view(db, db.get(CheckoutOrder, oid))
        assert (
            tracked["collection_deadline"] is None
            and not tracked["release_clock_started"]
        )


def test_queued_pickup_prompt_is_suppressed_after_buyer_acknowledges_notice(funded):
    ctx, order, *_ = funded
    factory = ctx[0]
    ready(funded)
    event_id = source(factory, order["id"], "notifications.order_pickup_ready")
    with factory.begin() as db:
        db.get(User, ctx[2]).email_verified = True
        events.accept_event(db, db.get(OutboxEvent, event_id))
        delivery = db.scalar(
            select(EmailDelivery).where(EmailDelivery.event_id == event_id)
        )
        job = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.email",
                OutboxEvent.refs["delivery_id"].astext == str(delivery.id),
            )
        )
        job_id = job.id
    perform(funded, "notice")
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, job_id, adapter=send)) == "suppressed"
    )
    send.assert_not_called()


def test_ready_notification_source_rolls_back_with_the_domain_action(funded):
    ctx, order, *_ = funded
    oid = UUID(order["id"])
    act(funded, packing())
    with ctx[0]() as db:
        row = shipments.view(db, db.get(CheckoutOrder, oid))
        from uuid import uuid4

        from api.modules.commerce.shipment_lifecycle import Command
        from api.modules.commerce.shipment_lifecycle import perform as action

        action(
            db,
            db.get(User, ctx[1]),
            oid,
            "ready",
            Command(client_id=uuid4(), expected_revision=row["lifecycle_revision"]),
            merchant=True,
        )
        assert source_in_transaction(db, oid, "notifications.order_pickup_ready")
        db.rollback()
    assert source(ctx[0], oid, "notifications.order_pickup_ready") is None


def source_in_transaction(db, oid, kind):
    return db.scalar(
        select(OutboxEvent.id).where(
            OutboxEvent.event_type == kind,
            OutboxEvent.refs["order_id"].astext == str(oid),
        )
    )


def test_verified_handover_and_exact_receipt_updates_never_move_balances(received):
    scope = received
    factory, seller, _buyer, *_ = scope.ctx
    before = balance_snapshot(factory, scope.ident, scope.item_id)
    event_id = source(factory, scope.ident, "notifications.order_handover_verified")
    with factory.begin() as db:
        events.accept_event(
            db,
            db.get(OutboxEvent, event_id),
            now=scope.handed_at + timedelta(seconds=1),
        )
    rid = confirm(scope, selection(scope.item_id))
    receipt_event = source(
        factory, scope.ident, "notifications.order_receipt_confirmed"
    )
    with factory.begin() as db:
        event = db.get(OutboxEvent, receipt_event)
        assert event.refs["receipt_id"] == str(rid)
        events.accept_event(db, event, now=scope.handed_at + timedelta(seconds=2))
        deliveries = list(
            db.scalars(
                select(EmailDelivery.user_id).where(
                    EmailDelivery.event_id == receipt_event
                )
            )
        )
        assert deliveries == [seller]
    assert balance_snapshot(factory, scope.ident, scope.item_id) == before


@pytest.mark.parametrize("change", ["scope", "advanced", "inactive", "suspended_store"])
def test_paid_notifications_recheck_current_scope_and_recipient_access(funded, change):
    ctx, order, *_ = funded
    oid, factory = UUID(order["id"]), ctx[0]
    event_id = source(factory, oid, "notifications.order_paid")
    if change == "advanced":
        act(funded, packing())
    with factory.begin() as db:
        event = db.get(OutboxEvent, event_id)
        if change == "scope":
            from uuid import uuid4

            event.refs = {**event.refs, "order_id": str(uuid4())}
        elif change == "inactive":
            db.get(User, ctx[2]).is_active = False
        elif change == "suspended_store":
            db.get(Store, ctx[3]).store_status = StoreStatus.SUSPENDED
        events.accept_event(db, event)
    with factory() as db:
        rows = list(
            db.scalars(
                select(EmailDelivery.user_id).where(EmailDelivery.event_id == event_id)
            )
        )
        assert set(rows) == (
            {ctx[1]}
            if change == "inactive"
            else {ctx[2]}
            if change == "suspended_store"
            else set()
        )


def test_dispatch_alert_uses_merchant_report_without_claiming_verified_receipt(
    paid_delivery,
):
    from verification.test_order_fulfilment import dispatch

    factory, merchant, _cfg, order_id, *_ = paid_delivery
    with factory() as db:
        order = db.get(CheckoutOrder, order_id)
        buyer = order.buyer_id
        address = order.snapshot["fulfilment"]["address"]["line"]
    # Use an actually quoted MartsPlaza delivery order. Merchant-priced delivery
    # is deferred; a seller's report is still not verified delivery authority.
    command = dispatch(
        carrier="Private carrier canary", tracking_reference="PRIVATE-TRACKING-CANARY"
    )
    for _ in range(2):
        with factory.begin() as db:
            shipments.advance(db, db.get(User, merchant), order_id, command)
    event_id = source(factory, order_id, "notifications.order_dispatched")
    with factory.begin() as db:
        event = db.get(OutboxEvent, event_id)
        events.accept_event(db, event)
        events.accept_event(db, event)
        row = db.scalar(select(Notification).where(Notification.user_id == buyer))
        assert row.title == "Merchant reported dispatch"
        assert "not verified delivery" in row.body
        assert "CANARY" not in str(event.refs) + row.body
        assert address not in str(event.refs) + row.body
        assert not receipts.handover(db, order_id)
        assert (
            db.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.event_type == "notifications.order_dispatched",
                    OutboxEvent.refs["order_id"].astext == str(order_id),
                )
            )
            == 1
        )
