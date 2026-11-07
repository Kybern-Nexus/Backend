"""Receipt reminders notify eligible buyers without mutating receipt/money authority."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from api.infrastructure.jobs.models import OutboxEvent
from api.modules.commerce import disputes, ledger, receipt_reminders
from api.modules.commerce.receipt_models import ReceiptReminder
from api.modules.notifications import events, reminders, runner
from api.modules.notifications.models import EmailDelivery
from api.v1.app.notifications.notification_model import Notification
from verification.test_fulfilment_lifecycle import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    prepared,
    scenario,
    work,
)
from verification.test_item_disputes import opening
from verification.test_receipt_confirmation import confirm, received, selection
from verification.test_receipt_reminders import due

pytestmark = pytest.mark.integration


def prepare(scope, stage=24):
    kind = (
        "commerce.receipt.remind_first"
        if stage == 24
        else "commerce.receipt.remind_final"
    )
    deadline = due(scope, kind)
    factory = scope.ctx[0]
    with factory.begin() as db:
        receipt_reminders.record(db, deadline, now=deadline.due_at)
        reminder = db.scalar(
            select(ReceiptReminder).where(
                ReceiptReminder.order_id == scope.ident, ReceiptReminder.stage == stage
            )
        )
        event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == reminders.EVENT,
                OutboxEvent.refs["reminder_id"].astext == str(reminder.id),
            )
        )
        return deadline, event.id, reminder.id


def queue(scope, event_id, at):
    with scope.ctx[0].begin() as db:
        event = db.get(OutboxEvent, event_id)
        events.accept_event(db, event, now=at)
        row = db.scalar(select(EmailDelivery).where(EmailDelivery.event_id == event_id))
        job = (
            db.scalar(
                select(OutboxEvent.id).where(
                    OutboxEvent.event_type == "notifications.email",
                    OutboxEvent.refs["delivery_id"].astext == str(row.id),
                )
            )
            if row
            else None
        )
        return job


def test_receipt_reminder_enqueues_once_and_notifies_only_buyer_without_moving_money(
    received,
):
    scope = received
    factory = scope.ctx[0]
    deadline, event_id, reminder_id = prepare(scope)
    with factory.begin() as db:
        before = ledger.item_balances(db, scope.item_id)
        receipt_reminders.record(db, deadline, now=deadline.due_at)
        reminders.publish(db, db.get(ReceiptReminder, reminder_id), now=deadline.due_at)
        assert (
            len(
                list(
                    db.scalars(
                        select(OutboxEvent).where(
                            OutboxEvent.event_type == reminders.EVENT,
                            OutboxEvent.refs["reminder_id"].astext == str(reminder_id),
                        )
                    )
                )
            )
            == 1
        )
    job = queue(scope, event_id, deadline.due_at)
    queue(scope, event_id, deadline.due_at)
    with factory() as db:
        rows = list(
            db.scalars(
                select(Notification).where(
                    Notification.href == f"/orders/{scope.ident}"
                )
            )
        )
        assert (
            len(rows) == 1
            and rows[0].user_id == scope.ctx[2]
            and rows[0].type == "order"
        )
        assert str(scope.ident) not in rows[0].body
        assert ledger.item_balances(db, scope.item_id) == before
        assert db.get(
            ReceiptReminder, reminder_id
        ).confirmation_due_at == scope.handed_at + timedelta(hours=72)
        assert db.get(ReceiptReminder, reminder_id).state == "awaiting_notifications"
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(
            runner.process_event(factory, job, adapter=send, now=deadline.due_at)
        )
        == "accepted"
    )
    assert (
        asyncio.run(
            runner.process_event(factory, job, adapter=send, now=deadline.due_at)
        )
        == "accepted"
    )
    send.assert_awaited_once()


@pytest.mark.parametrize("reason", ["confirmed", "window_elapsed", "disputed"])
def test_current_receipt_state_rechecked_before_external_delivery(received, reason):
    scope = received
    deadline, event_id, _ = prepare(scope)
    job = queue(scope, event_id, deadline.due_at)
    at = deadline.due_at + timedelta(seconds=1)
    if reason == "confirmed":
        confirm(scope, selection(scope.item_id, "1"), now=at)
    elif reason == "window_elapsed":
        at = scope.handed_at + timedelta(hours=72)
    else:
        with scope.ctx[0].begin() as db:
            disputes.open_case(
                db, scope.ctx[2], scope.ident, opening(scope.item_id, "1"), now=at
            )
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(scope.ctx[0], job, adapter=send, now=at))
        == "suppressed"
    )
    send.assert_not_awaited()


@pytest.mark.parametrize("at_window_end", [False, True])
def test_completed_or_expired_intent_does_not_create_inbox_update(
    received, at_window_end
):
    scope = received
    deadline, event_id, _ = prepare(scope)
    at = scope.handed_at + timedelta(hours=72) if at_window_end else deadline.due_at
    if not at_window_end:
        confirm(scope, selection(scope.item_id, "1"), now=deadline.due_at)
    assert queue(scope, event_id, at) is None
    with scope.ctx[0]() as db:
        assert not db.scalar(
            select(Notification.id).where(Notification.href == f"/orders/{scope.ident}")
        )


def test_first_and_final_reminders_are_independent_and_never_early(received):
    scope = received
    first, event_first, _ = prepare(scope, 24)
    final, event_final, _ = prepare(scope, 48)
    assert event_first != event_final
    with scope.ctx[0]() as db:
        assert (
            events.context(
                db,
                db.get(OutboxEvent, event_first),
                first.due_at - timedelta(microseconds=1),
            )
            is None
        )
        assert (
            events.context(
                db,
                db.get(OutboxEvent, event_final),
                final.due_at - timedelta(microseconds=1),
            )
            is None
        )
        assert events.context(db, db.get(OutboxEvent, event_final), final.due_at)[
            0
        ] == [scope.ctx[2]]


def test_receipt_intent_and_outbox_event_roll_back_together(received):
    scope = received
    deadline = due(scope, "commerce.receipt.remind_first")
    with pytest.raises(RuntimeError), scope.ctx[0].begin() as db:
        receipt_reminders.record(db, deadline, now=deadline.due_at)
        raise RuntimeError("forced rollback")
    with scope.ctx[0]() as db:
        assert not db.scalar(
            select(ReceiptReminder.id).where(ReceiptReminder.order_id == scope.ident)
        )
        assert not db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == reminders.EVENT,
                OutboxEvent.refs["order_id"].astext == str(scope.ident),
            )
        )


def test_historical_intent_recovery_is_dry_run_and_idempotent(received, monkeypatch):
    scope = received
    deadline = due(scope, "commerce.receipt.remind_first")
    with monkeypatch.context() as patch:
        patch.setattr(reminders, "publish", lambda *args, **kwargs: None)
        with scope.ctx[0].begin() as db:
            receipt_reminders.record(db, deadline, now=deadline.due_at)
    with scope.ctx[0].begin() as db:
        result = reminders.pending(db, now=deadline.due_at)
        assert result == {"eligible_intents": 1, "queued": 0, "dry_run": True}
        assert not db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == reminders.EVENT,
                OutboxEvent.refs["order_id"].astext == str(scope.ident),
            )
        )
        assert reminders.pending(db, apply=True, now=deadline.due_at)["queued"] == 1
        assert reminders.pending(db, apply=True, now=deadline.due_at)["queued"] == 0


def test_tampered_order_reference_cannot_notify_another_order(received):
    scope = received
    deadline, event_id, _ = prepare(scope)
    with scope.ctx[0]() as db:
        event = db.get(OutboxEvent, event_id)
        altered = SimpleNamespace(
            event_type=event.event_type, refs={**event.refs, "order_id": str(uuid4())}
        )
        assert events.context(db, altered, deadline.due_at) is None
