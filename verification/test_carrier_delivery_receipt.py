"""Canonical delivery enables explicit buyer review, never a local silence release."""

# ruff: noqa: F401, F811
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.modules.commerce import disputes, item_release, receipts
from api.modules.commerce.coverage import LocalCoverage
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.receipt_models import ReceiptConfirmation
from api.modules.commerce.shipment_models import LifecycleEvent
from api.modules.notifications import order_updates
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

pytestmark = pytest.mark.integration


def delivered(c):
    assert post(c, "ship", command(read(c))).status_code == 200
    api = CanonicalAPI(c[0], c[2])
    rows = bookings(c)
    for ident, reference in rows:
        api.statuses[reference] = "delivered"
        assert refresh(c, api, ident)["refresh_outcome"] == "verified"
    return api, rows


def test_all_parcels_required_and_delivery_notice_is_idempotent(courier):
    c = courier
    assert post(c, "ship", command(read(c))).status_code == 200
    api = CanonicalAPI(c[0], c[2])
    rows = bookings(c)
    api.statuses[rows[0][1]] = "delivered"
    refresh(c, api, rows[0][0])
    with c[0]() as db:
        assert receipts.receipt_evidence(db, c[1]) is None
    api.statuses[rows[1][1]] = "completed"
    refresh(c, api, rows[1][0])
    refresh(c, api, rows[1][0])
    with c[0].begin() as db:
        order = db.get(CheckoutOrder, c[1])
        proof = receipts.receipt_evidence(db, order.id)
        assert proof.kind == "carrier_delivered" and proof.sequence > 0
        assert proof.data["item_ids"] and proof.data["item_quantities"]
        assert receipts.handover(db, order.id) is None

        from api.modules.engagement import reviews
        from api.v1.app.user.models.user_model import User

        reviewed_order, review_items = reviews.eligible(
            db, db.get(User, order.buyer_id), order.id
        )
        assert reviewed_order.id == order.id and review_items
        summary = receipts.summary(db, order)
        assert (
            summary["carrier_delivery_reported"] and summary["confirmation_available"]
        )
        assert (
            not summary["handover_verified"] and summary["confirmation_due_at"] is None
        )
        event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.order_carrier_delivered",
                OutboxEvent.refs["order_id"].astext == str(order.id),
            )
        )
        recipients, title, body, _hrefs = order_updates.context(db, event, utcnow())
        assert recipients == [order.buyer_id] and "Courier" in title
        assert "If the seller requests payment release, MartsPlaza will notify you" in body
        assert "Courier delivery alone does not start" in body
        assert "24 hours" not in body
        assert (
            db.scalar(
                select(func.count())
                .select_from(LifecycleEvent)
                .where(
                    LifecycleEvent.order_id == order.id,
                    LifecycleEvent.kind == "carrier_delivered",
                )
            )
            == 1
        )
        assert not db.scalar(
            select(PersistedDeadline.id).where(
                PersistedDeadline.event_type == "commerce.release.review",
                PersistedDeadline.refs["order_id"].astext == str(order.id),
            )
        )
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        future = proof.occurred_at + timedelta(days=4)
        plan = item_release.assess(db, order, item, LocalCoverage(), now=future)
        assert plan["cumulative_quantity"] == "0"
    tracked = read(c)["tracking"]
    assert tracked["carrier_delivery_reported"] and not tracked["handover_verified"]
    assert not read(c)["funds_released"]


def test_buyer_confirms_delivered_items_explicitly_and_retry_is_safe(courier):
    c = courier
    delivered(c)
    with c[0].begin() as db:
        order = db.get(CheckoutOrder, c[1])
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        cmd = receipts.Confirm(
            client_id=uuid4(),
            items=[{"item_id": item.id, "quantity": str(item.quantity)}],
        )
        result = receipts.confirm(db, order.buyer_id, order.id, cmd)
        assert receipts.confirm(db, order.buyer_id, order.id, cmd).id == result.id
        assert receipts.remaining(db, item) == 0
        assessment = item_release.assess(db, order, item, LocalCoverage())
        assert assessment["cumulative_quantity"] == receipts.text(item.quantity)
        assert "handover_unverified" not in assessment["blockers"]
        assert receipts.handover(db, order.id) is None
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReceiptConfirmation)
                .where(ReceiptConfirmation.order_id == order.id)
            )
            == 1
        )
        assert receipts.summary(db, order)["confirmation_available"] is False
        from api.modules.engagement import reviews
        from api.v1.app.user.models.user_model import User

        buyer = db.get(User, order.buyer_id)
        review = reviews.create(
            db,
            buyer,
            order.id,
            "store",
            order.store_id,
            reviews.Feedback(rating=4, body="Received and checked my purchase"),
        )
        assert review.order_id == order.id


def test_disputed_quantity_stays_held_after_courier_delivery(courier):
    c = courier
    delivered(c)
    with c[0].begin() as db:
        order = db.get(CheckoutOrder, c[1])
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id == order.id))
        # Use the normal buyer dispute service, not a forged coverage snapshot.
        from api.v1.app.user.models.user_model import User

        buyer = db.get(User, order.buyer_id)
        disputes.open_case(
            db,
            buyer.id,
            order.id,
            disputes.OpenCase(
                client_id=uuid4(),
                items=[{"item_id": item.id, "quantity": str(item.quantity)}],
                reason="missing",
                detail="Courier says delivered but I have not received this item",
            ),
        )
        assert receipts.remaining(db, item) == 0
        plan = item_release.assess(
            db, order, item, LocalCoverage(), now=utcnow() + timedelta(days=4)
        )
        assert plan["cumulative_quantity"] == "0"
        assert "item_dispute_pending" in plan["blockers"]
        from api.modules.engagement import reviews

        negative = reviews.create(
            db,
            buyer,
            order.id,
            "store",
            order.store_id,
            reviews.Feedback(
                rating=1, body="Courier marked delivered but my goods are missing"
            ),
        )
        assert negative.order_id == order.id
