"""Durable notification transactions, redelivery and ambiguous external outcomes."""
# ruff: noqa: F811

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import delete, select

from api.infrastructure.jobs.models import (
    InboxReceipt,
    OutboxEvent,
    PersistedDeadline,
    WorkReplayAudit,
    utcnow,
)
from api.modules.notifications import events, runner
from api.modules.notifications.models import EmailDelivery
from api.modules.offers import service as offers
from api.modules.offers.models import Offer
from api.v1.app.notifications import preferences
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.test_conversations import catalog, chat, identity, work  # noqa: F401
from verification.test_offers import confirmation, price_offer

pytestmark = pytest.mark.integration


@pytest.fixture
def notices(chat):
    factory, _seller, _buyer, _store, _cid, nid = chat
    try:
        yield chat
    finally:
        from verification.notification_cleanup import cleanup
        with factory.begin() as db:
            cleanup(db, [nid])


def prepared(notices):
    factory, _seller, buyer, _store, _cid, nid = notices
    with factory.begin() as db:
        offer, _command = price_offer(db, buyer, nid)
        event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.offer_issued",
                OutboxEvent.refs["offer_id"].astext == offer["id"],
            )
        )
        events.accept_event(db, event)
        events.accept_event(db, event)
        delivery = db.scalar(
            select(EmailDelivery).where(EmailDelivery.event_id == event.id)
        )
        work_event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.email",
                OutboxEvent.refs["delivery_id"].astext == str(delivery.id),
            )
        )
        return offer, event.id, delivery.id, work_event.id


def test_source_events_deduplicate_and_email_redelivery_does_not_resend(notices):
    factory, _seller, buyer, _store, cid, _nid = notices
    offer, event_id, delivery_id, work_id = prepared(notices)
    with factory() as db:
        rows = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id == buyer, Notification.type == "conversation"
                )
            )
        )
        assert len(rows) == 1 and rows[0].href == f"/messages?conversation_id={cid}"
        assert "total_minor" not in str(db.get(OutboxEvent, event_id).refs)
        assert str(db.get(Offer, UUID(offer["id"])).total_minor) not in rows[0].body
        assert (
            len(
                list(
                    db.scalars(
                        select(EmailDelivery).where(EmailDelivery.event_id == event_id)
                    )
                )
            )
            == 1
        )
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send)) == "accepted"
    )
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send)) == "accepted"
    )
    send.assert_awaited_once()
    with factory() as db:
        assert db.get(EmailDelivery, delivery_id).attempts == 1


def test_temporary_failure_retries_only_after_backoff(notices):
    factory = notices[0]
    _, _, delivery_id, work_id = prepared(notices)
    now = utcnow()
    send = AsyncMock(side_effect=["retry", "accepted"])
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send, now=now))
        == "queued"
    )
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send, now=now))
        == "scheduled"
    )
    assert send.await_count == 1
    assert (
        asyncio.run(
            runner.process_event(
                factory,
                work_id,
                adapter=send,
                now=now
                + timedelta(seconds=settings.NOTIFICATION_EMAIL_RETRY_SECONDS + 1),
            )
        )
        == "accepted"
    )
    with factory() as db:
        assert db.get(EmailDelivery, delivery_id).attempts == 2


def test_ambiguous_send_never_blindly_retries(notices):
    factory = notices[0]
    _, _, _, work_id = prepared(notices)
    send = AsyncMock(side_effect=RuntimeError("PRIVATE-SMTP-CONTENT"))
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send)) == "uncertain"
    )
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send)) == "uncertain"
    )
    send.assert_awaited_once()


def test_crashed_send_reservation_recovers_as_uncertain(notices):
    factory = notices[0]
    _, _, _, work_id = prepared(notices)
    now = utcnow()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            runner.process_event(
                factory,
                work_id,
                adapter=AsyncMock(side_effect=asyncio.CancelledError()),
                now=now,
            )
        )
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send, now=now))
        == "busy"
    )
    assert (
        asyncio.run(
            runner.process_event(
                factory,
                work_id,
                adapter=send,
                now=now
                + timedelta(seconds=settings.NOTIFICATION_EMAIL_LEASE_SECONDS + 1),
            )
        )
        == "uncertain"
    )
    send.assert_not_awaited()


def test_recipient_preference_rechecked_before_external_send(notices):
    factory, _seller, buyer, *_ = notices
    _, _, _, work_id = prepared(notices)
    with factory.begin() as db:
        preferences.update_preferences(
            db,
            buyer,
            preferences.PreferenceUpdate(in_app=True, email=False, expected_revision=0),
        )
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send))
        == "suppressed"
    )
    send.assert_not_awaited()


def test_agreement_event_uses_buyer_and_current_store_owner(notices):
    factory, seller, buyer, _store, _cid, nid = notices
    with factory.begin() as db:
        offer, _command = price_offer(db, buyer, nid)
        summary = offers.summary(db, db.get(User, buyer), UUID(offer["id"]))
        deal = offers.accept(
            db, db.get(User, buyer), UUID(offer["id"]), confirmation(summary)
        )
        event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.agreement_accepted",
                OutboxEvent.refs["agreement_id"].astext == deal["id"],
            )
        )
        events.accept_event(db, event)
        recipients = set(
            db.scalars(
                select(EmailDelivery.user_id).where(EmailDelivery.event_id == event.id)
            )
        )
        assert recipients == {seller, buyer}
        assert "payment" in db.scalar(
            select(Notification.body).where(
                Notification.user_id == buyer, Notification.type == "conversation"
            )
        )


def test_offer_and_notification_event_roll_back_together(notices):
    factory, _seller, buyer, _store, _cid, nid = notices
    with pytest.raises(RuntimeError), factory.begin() as db:
        offer, _command = price_offer(db, buyer, nid)
        raise RuntimeError("forced rollback")
    with factory() as db:
        assert db.get(Offer, UUID(offer["id"])) is None
        assert (
            db.scalar(
                select(OutboxEvent.id).where(
                    OutboxEvent.event_type == "notifications.offer_issued",
                    OutboxEvent.refs["offer_id"].astext == offer["id"],
                )
            )
            is None
        )


def test_parallel_worker_attempts_reserve_one_external_call(notices):
    factory = notices[0]
    _, _, _, work_id = prepared(notices)

    async def run():
        entered, release = asyncio.Event(), asyncio.Event()

        async def send(*args):
            entered.set()
            await release.wait()
            return "accepted"

        adapter = AsyncMock(side_effect=send)
        first = asyncio.create_task(
            runner.process_event(factory, work_id, adapter=adapter)
        )
        await entered.wait()
        assert await runner.process_event(factory, work_id, adapter=adapter) == "busy"
        release.set()
        assert await first == "accepted"
        adapter.assert_awaited_once()

    asyncio.run(run())


def test_retry_exhaustion_is_terminal(notices, monkeypatch):
    factory = notices[0]
    _, _, _ident, work_id = prepared(notices)
    monkeypatch.setattr(settings, "NOTIFICATION_EMAIL_MAX_ATTEMPTS", 1)
    send = AsyncMock(return_value="retry")
    assert asyncio.run(runner.process_event(factory, work_id, adapter=send)) == "failed"
    assert asyncio.run(runner.process_event(factory, work_id, adapter=send)) == "failed"
    send.assert_awaited_once()


def test_expired_offer_suppressed_before_email(notices):
    factory = notices[0]
    offer, _, _, work_id = prepared(notices)
    with factory() as db:
        expired = db.get(Offer, UUID(offer["id"])).expires_at + timedelta(seconds=1)
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send, now=expired))
        == "suppressed"
    )
    send.assert_not_awaited()


def test_consumer_receipt_does_not_recreate_deleted_inbox_update(notices):
    from api.infrastructure.jobs.service import consume

    factory = notices[0]
    _, source, _, _ = prepared(notices)
    handlers = {kind: events.accept_event for kind in events.SOURCE_EVENTS}
    assert consume(factory, source, handlers) == "completed"
    with factory.begin() as db:
        db.execute(
            delete(Notification).where(
                Notification.user_id == notices[2], Notification.type == "conversation"
            )
        )
    assert consume(factory, source, handlers) == "completed"
    with factory() as db:
        assert not db.scalar(
            select(Notification.id).where(
                Notification.user_id == notices[2], Notification.type == "conversation"
            )
        )


def test_persisted_retry_deadline_runs_through_outbox_consumer(notices):
    from api.infrastructure.jobs import service as jobs

    factory = notices[0]
    _, _, delivery_id, work_id = prepared(notices)
    now = utcnow()
    send = AsyncMock(side_effect=["retry", "accepted"])
    assert (
        asyncio.run(runner.process_event(factory, work_id, adapter=send, now=now))
        == "queued"
    )
    with factory() as db:
        row = db.get(EmailDelivery, delivery_id)
        deadline = db.get(PersistedDeadline, row.recovery_id)
        due, event_id = deadline.due_at, deadline.event_id
    jobs.promote_deadlines(factory, now=due, limit=10000)
    assert (
        jobs.consume(
            factory, event_id, {"notifications.email": runner.accept_event}, now=due
        )
        == "completed"
    )
    assert (
        asyncio.run(runner.process_event(factory, event_id, adapter=send, now=due))
        == "accepted"
    )
    assert send.await_count == 2
