"""Actual persisted readiness, explicit decisions, isolation and code abuse budgets."""

# ruff: noqa: F401
from datetime import timedelta
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from verification.test_order_fulfilment import (
    funded as funded,
    scenario,
    prepared,
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
    packing,
    act,
)
from api.modules.commerce import shipment_lifecycle as lifecycle, shipments, orders
from api.modules.commerce.shipment_models import (
    OrderFulfilment,
    FulfilmentControl,
    LifecycleEvent,
)
from api.modules.commerce.ledger import item_balances
from api.v1.app.user.models.user_model import User
from api.infrastructure.jobs.models import utcnow

pytestmark = pytest.mark.integration


def perform(funded, kind, *, merchant=False, now=None, client_id=None, **data):
    ctx, order, *_ = funded
    with ctx[0].begin() as db:
        user = db.get(User, ctx[1] if merchant else ctx[2])
        row = db.get(FulfilmentControl, UUID(order["id"]))
        revision = row.revision if row else 0
        cls = {
            "extension_proposed": lifecycle.Extension,
            "extension_decision": lifecycle.Decision,
            "handover": lifecycle.Handover,
        }.get(kind, lifecycle.Command)
        return lifecycle.perform(
            db,
            user,
            UUID(order["id"]),
            kind,
            cls(client_id=client_id or uuid4(), expected_revision=revision, **data),
            merchant=merchant,
            now=now,
        )


def ready(funded):
    act(funded, packing())
    return perform(funded, "ready", merchant=True)


def test_ready_is_durable_but_clock_needs_explicit_buyer_notice(funded):
    result = ready(funded)["tracking"]
    assert result["ready_notice_pending"] and result["collection_deadline"] is None
    ctx, order, *_ = funded
    with ctx[0]() as db:
        a = orders.read(db, ctx[2], UUID(order["id"]))["fulfilment_tracking"]
        b = orders.read(db, ctx[2], UUID(order["id"]))["fulfilment_tracking"]
        assert a == b and a["collection_deadline"] is None
    result = perform(funded, "notice")["tracking"]
    assert result["pickup_ready_notified"] and not result["ready_notice_pending"]
    notice = next(e["occurred_at"] for e in result["timeline"] if e["kind"] == "notice")
    assert result["collection_deadline"] == notice + timedelta(days=7)
    assert not result["handover_verified"] and not result["release_clock_started"]


def test_extension_needs_buyer_consent_preserves_original_deadline(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        original = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
    now = original + timedelta(seconds=1)
    result = perform(
        funded,
        "extension_proposed",
        merchant=True,
        now=now,
        until=now + timedelta(days=2),
        reason="Packing delay",
    )["tracking"]
    assert result["deadline_missed"] and result["effective_due_at"] == original
    with pytest.raises(HTTPException):
        act(funded, packing(), now=now)
    result = perform(funded, "extension_decision", now=now, accept=True)["tracking"]
    assert not result["deadline_missed"] and result[
        "effective_due_at"
    ] == now + timedelta(days=2)
    assert result["action_due_at"] == original
    assert act(funded, packing(), now=now)["state"] == "packed"


def test_declined_extension_does_not_extend_and_can_be_reproposed(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        due = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
    now = due + timedelta(seconds=1)
    perform(
        funded,
        "extension_proposed",
        merchant=True,
        now=now,
        until=now + timedelta(days=1),
        reason="Supply delay",
    )
    result = perform(funded, "extension_decision", now=now, accept=False)["tracking"]
    assert result["deadline_missed"] and result["extension"]["status"] == "declined"
    assert "extension" in result["actions"]


def test_overdue_buyer_cancellation_blocks_shipping_without_fake_refund(funded):
    ctx, order, aid, obs, item = funded
    with ctx[0]() as db:
        due = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
        balances = item_balances(db, item)
    with pytest.raises(HTTPException):
        perform(funded, "cancel_requested")
    result = perform(funded, "cancel_requested", now=due)["tracking"]
    assert result["cancellation_requested"] and result["refund_execution_pending"]
    assert not result["actions"] and not result["handover_verified"]
    with pytest.raises(HTTPException):
        act(funded, packing(), now=due)
    with ctx[0]() as db:
        assert item_balances(db, item) == balances
        assert db.get(orders.CheckoutOrder, UUID(order["id"])).status == "paid"


def test_merchant_only_cancels_after_collection_expiry(funded):
    ready(funded)
    tracked = perform(funded, "notice")["tracking"]
    with pytest.raises(HTTPException):
        perform(funded, "cancel_requested", merchant=True)
    result = perform(
        funded, "cancel_requested", merchant=True, now=tracked["collection_deadline"]
    )["tracking"]
    assert result["cancellation_requested"] and result["refund_execution_pending"]


def test_codes_are_private_expire_rotate_and_dont_release_funds(funded):
    ready(funded)
    perform(funded, "notice")
    now = utcnow()
    issued = perform(funded, "code", now=now)
    assert len(issued["code"]) == 8 and issued["code"].isdigit()
    ctx, order, aid, obs, item = funded
    with ctx[0]() as db:
        control = db.get(FulfilmentControl, UUID(order["id"]))
        assert control.code_digest != issued["code"]
        balances = item_balances(db, item)
        assert issued["code"] not in str(orders.read(db, ctx[2], UUID(order["id"])))
    with pytest.raises(HTTPException):
        perform(funded, "code", now=now)
    rotated = perform(funded, "code", now=now + timedelta(minutes=1))
    assert (
        perform(
            funded,
            "handover",
            merchant=True,
            now=now + timedelta(minutes=1),
            code=issued["code"],
        )["status"]
        == 400
    )
    result = perform(
        funded,
        "handover",
        merchant=True,
        now=now + timedelta(minutes=1),
        code=rotated["code"],
    )["tracking"]
    assert result["handover_verified"] and result["release_clock_started"]
    assert result["confirmation_due_at"] == now + timedelta(minutes=1, days=3)
    assert result["buyer_actions"] == [] and result["actions"] == []
    with ctx[0]() as db:
        assert item_balances(db, item) == balances
        event = db.scalar(
            select(LifecycleEvent).where(
                LifecycleEvent.order_id == UUID(order["id"]),
                LifecycleEvent.kind == "handover_verified",
            )
        )
        assert event.data["item_ids"] == [str(item)]
        assert not event.data["quality_accepted"] and not event.data["funds_released"]
        assert issued["code"] not in str(event.data)
    with pytest.raises(HTTPException):
        perform(funded, "handover", merchant=True, code=rotated["code"])


def test_invalid_attempts_persist_and_rotation_does_not_reset_lock(funded):
    ready(funded)
    perform(funded, "notice")
    now = utcnow()
    issued = perform(funded, "code", now=now)
    wrong = "00000000" if issued["code"] != "00000000" else "11111111"
    for _ in range(5):
        assert (
            perform(funded, "handover", merchant=True, now=now, code=wrong)["status"]
            == 400
        )
    assert (
        perform(funded, "handover", merchant=True, now=now, code=issued["code"])[
            "status"
        ]
        == 429
    )
    rotated = perform(funded, "code", now=now + timedelta(minutes=1))
    assert (
        perform(
            funded,
            "handover",
            merchant=True,
            now=now + timedelta(minutes=1),
            code=rotated["code"],
        )["status"]
        == 429
    )
    assert (
        perform(
            funded,
            "handover",
            merchant=True,
            now=now + timedelta(minutes=16),
            code=rotated["code"],
        )["status"]
        == 400
    )


def test_buyer_cannot_use_merchant_endpoint_or_foreign_order(funded):
    with pytest.raises(HTTPException):
        perform(funded, "ready")
    ctx, order, *_ = funded
    with ctx[0].begin() as db:
        with pytest.raises(HTTPException):
            lifecycle.perform(
                db,
                db.get(User, ctx[1]),
                UUID(order["id"]),
                "notice",
                lifecycle.Command(client_id=uuid4(), expected_revision=0),
            )


def test_lifecycle_events_are_append_only(funded):
    ready(funded)
    ctx, order, *_ = funded
    with pytest.raises(DBAPIError):
        with ctx[0].begin() as db:
            db.execute(
                update(LifecycleEvent)
                .where(LifecycleEvent.order_id == UUID(order["id"]))
                .values(data={})
            )


def test_same_timestamp_extension_replay_uses_monotonic_sequence(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        due = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
    now = due + timedelta(seconds=1)
    perform(
        funded,
        "extension_proposed",
        merchant=True,
        now=now,
        until=now + timedelta(days=1),
        reason="Packing delayed",
    )
    tracked = perform(funded, "extension_decision", now=now, accept=True)["tracking"]
    assert (
        tracked["extension"]["status"] == "accepted" and not tracked["deadline_missed"]
    )
    with pytest.raises(HTTPException):
        act(funded, packing(), now=due)


def test_stage_history_prevents_lifecycle_clock_regression(funded):
    now = utcnow() + timedelta(minutes=1)
    act(funded, packing(), now=now)
    with pytest.raises(HTTPException):
        perform(funded, "ready", merchant=True, now=now - timedelta(seconds=1))


def test_expired_proposal_can_be_replaced_without_silent_acceptance(funded):
    ctx, order, *_ = funded
    with ctx[0]() as db:
        due = db.get(OrderFulfilment, UUID(order["id"])).action_due_at
    now = due + timedelta(seconds=1)
    perform(
        funded,
        "extension_proposed",
        merchant=True,
        now=now,
        until=now + timedelta(hours=1),
        reason="Packing delayed",
    )
    later = now + timedelta(hours=2)
    with ctx[0]() as db:
        tracked = shipments.view(
            db, db.get(orders.CheckoutOrder, UUID(order["id"])), now=later
        )
        assert tracked["extension"]["status"] == "expired"
        assert (
            "extension" in tracked["actions"]
            and "accept_extension" not in tracked["buyer_actions"]
        )
    tracked = perform(
        funded,
        "extension_proposed",
        merchant=True,
        now=later,
        until=later + timedelta(days=1),
        reason="Revised packing plan",
    )["tracking"]
    assert (
        tracked["extension"]["status"] == "pending"
        and tracked["effective_due_at"] == due
    )


def test_collection_reminder_and_expiry_do_not_release_funds(funded):
    ready(funded)
    tracked = perform(funded, "notice")["tracking"]
    ctx, order, *_ = funded
    with ctx[0]() as db:
        row = db.get(orders.CheckoutOrder, UUID(order["id"]))
        reminder = shipments.view(
            db, row, now=tracked["collection_deadline"] - timedelta(days=1)
        )
        assert (
            reminder["collection_reminder_due"]
            and not reminder["release_clock_started"]
        )
        expired = shipments.view(db, row, now=tracked["collection_deadline"])
        assert expired["deadline_missed"] and not expired["collection_reminder_due"]
        assert (
            "code" not in expired["buyer_actions"]
            and "handover" not in expired["actions"]
        )


def test_merchant_pickup_filter_applies_before_count_and_pagination(funded):
    from api.modules.commerce import shipments

    ctx, order, *_ = funded
    with ctx[0]() as db:
        actor = db.get(User, ctx[1])
        actual = db.get(shipments.CheckoutOrder, UUID(order["id"])).snapshot[
            "fulfilment"
        ]["method"]
        assert shipments.merchant_listing(db, actor, method=actual)["total"] == 1
        other = "delivery" if actual == "pickup" else "pickup"
        excluded = shipments.merchant_listing(db, actor, method=other)
        assert excluded["total"] == 0 and excluded["items"] == []
