"""Review reminders are durable intents, never delivery claims or money authority."""

# ruff: noqa: F401
from datetime import timedelta
import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from api.modules.commerce import receipts, receipt_reminders as reminders, ledger
from api.modules.commerce.receipt_models import ReceiptReminder
from api.infrastructure.jobs.models import PersistedDeadline
from verification.test_receipt_confirmation import (
    received as received,
    confirm,
    selection,
)
from verification.test_fulfilment_lifecycle import (
    funded as funded,
    scenario as scenario,
    prepared as prepared,
    buyer_cart as buyer_cart,
    chat as chat,
    catalog as catalog,
    identity as identity,
    work as work,
)

pytestmark = pytest.mark.integration


def due(scope, kind):
    with scope.ctx[0]() as db:
        return db.scalar(
            select(PersistedDeadline).where(
                PersistedDeadline.event_type == kind,
                PersistedDeadline.refs["handover_id"].astext == str(scope.proof_id),
            )
        )


def test_original_reminder_schedule_is_idempotent_and_does_not_claim_delivery(received):
    scope = received
    with scope.ctx[0].begin() as db:
        proof = receipts.handover(db, scope.ident)
        receipts.schedule_handover(db, proof)
        receipts.schedule_handover(db, proof)
    for kind, hours in reminders.HOURS.items():
        event = due(scope, kind)
        assert event.due_at == scope.handed_at + timedelta(hours=hours)
        with pytest.raises(ValueError), scope.ctx[0].begin() as db:
            reminders.record(db, event, now=event.due_at - timedelta(microseconds=1))
    confirm(scope, selection(scope.item_id, "0.5"))
    event = due(scope, "commerce.receipt.remind_first")
    with scope.ctx[0].begin() as db:
        before = ledger.item_balances(db, scope.item_id)
        reminders.record(db, event, now=event.due_at)
        reminders.record(db, event, now=event.due_at)
        rows = list(
            db.scalars(
                select(ReceiptReminder).where(ReceiptReminder.order_id == scope.ident)
            )
        )
        assert len(rows) == 1 and rows[0].state == "awaiting_notifications"
        assert rows[0].items == [{"item_id": str(scope.item_id), "quantity": "0.5"}]
        assert rows[0].confirmation_due_at == scope.handed_at + timedelta(hours=72)
        assert ledger.item_balances(db, scope.item_id) == before
    with pytest.raises(DBAPIError), scope.ctx[0].begin() as db:
        db.execute(
            update(ReceiptReminder)
            .where(ReceiptReminder.order_id == scope.ident)
            .values(items=[])
        )


@pytest.mark.parametrize("completed", [True, False])
def test_completed_or_expired_window_suppresses_reminder(received, completed):
    scope = received
    if completed:
        confirm(scope, selection(scope.item_id, "1"))
    event = due(scope, "commerce.receipt.remind_final")
    at = event.due_at if completed else scope.handed_at + timedelta(hours=72)
    with scope.ctx[0].begin() as db:
        reminders.record(db, event, now=at)
        row = db.scalar(
            select(ReceiptReminder).where(ReceiptReminder.order_id == scope.ident)
        )
        assert row.state == "suppressed"
        assert row.reason == ("no_pending_items" if completed else "window_elapsed")
