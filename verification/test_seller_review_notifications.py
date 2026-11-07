"""Canonical seller-review alerts: transactionality, current authority and no stale sends."""
# ruff: noqa: F811

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from api.infrastructure import telemetry
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.conversations import schemas
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession, SellerReview
from api.modules.notifications import events, runner, seller_reviews
from api.modules.notifications.models import EmailDelivery
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from verification.test_conversations import catalog, chat, identity, work  # noqa: F401
from verification.test_telemetry import signals  # noqa: F401

pytestmark = pytest.mark.integration


def requested(chat):
    factory, seller, buyer, _store, _cid, nid = chat
    with factory.begin() as db:
        for ident in (seller, buyer):
            db.get(User, ident).email_verified = True
        neg = db.get(NegotiationSession, nid)
        review = conversations.request_review(
            db,
            db.get(User, buyer),
            nid,
            schemas.ReviewRequest(expected_epoch=neg.epoch, consent_to_wait=True),
        )
        event = seller_reviews.publish(db, review)
        return review.id, event.id


def consume(factory, event_id):
    return jobs.consume(
        factory, event_id, {kind: events.accept_event for kind in events.SOURCE_EVENTS}
    )


def decide(chat, rid, decision):
    factory, seller, _buyer, _store, _cid, nid = chat
    with factory.begin() as db:
        review = conversations.decide_review(
            db,
            db.get(User, seller),
            rid,
            schemas.ReviewDecision(
                expected_epoch=db.get(NegotiationSession, nid).epoch,
                decision=decision,
                confirmed=True,
                total_minor=70000 if decision == "approve" else None,
                conditions="PRIVATE_REVIEW_CANARY" if decision == "approve" else "",
            ),
        )
        return seller_reviews.publish(db, review).id


def test_requested_review_queues_atomically_and_only_notifies_current_owner(chat):
    factory, seller, _buyer, _store, cid, nid = chat
    rid, event_id = requested(chat)
    with factory() as db:
        source = db.get(OutboxEvent, event_id)
        assert source.refs == {"review_id": str(rid), "negotiation_id": str(nid)}
    assert consume(factory, event_id) == "completed"
    assert consume(factory, event_id) == "completed"
    with factory() as db:
        notices = list(db.scalars(select(Notification)))
        owned = [n for n in notices if n.href == f"/messages?conversation_id={cid}"]
        assert len(owned) == 1 and owned[0].user_id == seller
        deliveries = list(
            db.scalars(select(EmailDelivery).where(EmailDelivery.event_id == event_id))
        )
        assert len(deliveries) == 1 and deliveries[0].user_id == seller
        assert owned[0].title == "Seller review requested"


def test_review_and_notification_source_both_roll_back(chat):
    factory, _seller, buyer, _store, _cid, nid = chat
    with factory() as db:
        row = conversations.request_review(
            db,
            db.get(User, buyer),
            nid,
            schemas.ReviewRequest(expected_epoch=1, consent_to_wait=True),
        )
        rid, event_id = row.id, seller_reviews.publish(db, row).id
        db.flush()
        db.rollback()
    with factory() as db:
        assert db.get(SellerReview, rid) is None
        assert db.get(OutboxEvent, event_id) is None


@pytest.mark.parametrize("decision", ["approve", "decline"])
def test_decision_notifies_buyer_and_suppresses_queued_obsolete_request(chat, decision):
    factory, _seller, buyer, _store, cid, _nid = chat
    rid, pending_id = requested(chat)
    consume(factory, pending_id)
    decided_id = decide(chat, rid, decision)
    with factory() as db:
        delivery = db.scalar(
            select(EmailDelivery).where(EmailDelivery.event_id == pending_id)
        )
        task = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.email",
                OutboxEvent.refs["delivery_id"].astext == str(delivery.id),
            )
        )
        task_id = task.id
    send = AsyncMock(return_value="accepted")
    assert (
        asyncio.run(runner.process_event(factory, task_id, adapter=send))
        == "suppressed"
    )
    send.assert_not_called()
    assert consume(factory, decided_id) == "completed"
    with factory() as db:
        notification = db.scalar(
            select(Notification).where(
                Notification.user_id == buyer,
                Notification.href == f"/messages?conversation_id={cid}",
            )
        )
        assert notification.title == "Seller review updated"
        assert (
            "70000" not in notification.body
            and "PRIVATE_REVIEW_CANARY" not in notification.body
        )
        assert "does not accept a deal or secure stock" in notification.body


@pytest.mark.parametrize("approved", [False, True])
def test_withdrawal_and_revocation_notify_only_the_other_participant(chat, approved):
    factory, seller, buyer, _store, _cid, nid = chat
    rid, _ = requested(chat)
    if approved:
        decide(chat, rid, "approve")
    with factory.begin() as db:
        row = conversations.withdraw_review(
            db,
            db.get(User, seller if approved else buyer),
            rid,
            db.get(NegotiationSession, nid).epoch,
        )
        event_id = seller_reviews.publish(db, row).id
    consume(factory, event_id)
    with factory() as db:
        recipients = list(
            db.scalars(
                select(EmailDelivery.user_id).where(EmailDelivery.event_id == event_id)
            )
        )
        assert recipients == [buyer if approved else seller]


@pytest.mark.parametrize(
    "reason",
    [
        "closed",
        "suspended",
        "deleted",
        "wrong_buyer",
        "wrong_scope",
        "inactive_buyer",
        "inactive_seller",
    ],
)
def test_obsolete_or_mismatched_reviews_never_create_notifications(chat, reason):
    factory, _seller, _buyer, store_id, _cid, nid = chat
    rid, event_id = requested(chat)
    with factory.begin() as db:
        if reason == "closed":
            conversations.control(
                db,
                db.get(User, chat[2]),
                nid,
                schemas.Control(
                    expected_epoch=db.get(NegotiationSession, nid).epoch, action="close"
                ),
            )
        elif reason == "suspended":
            db.get(Store, store_id).store_status = StoreStatus.SUSPENDED
        elif reason == "deleted":
            db.get(Store, store_id).deleted_at = utcnow()
        elif reason == "inactive_buyer":
            db.get(User, chat[2]).is_active = False
        elif reason == "inactive_seller":
            db.get(User, chat[1]).is_active = False
        elif reason == "wrong_buyer":
            db.get(SellerReview, rid).buyer_id = chat[1]
        else:
            db.get(OutboxEvent, event_id).refs = {
                "review_id": str(rid),
                "negotiation_id": str(uuid4()),
            }
    consume(factory, event_id)
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(EmailDelivery)
                .where(EmailDelivery.event_id == event_id)
            )
            == 0
        )


def test_expired_or_revoked_approval_is_not_sent(chat):
    factory, seller, _buyer, _store, _cid, nid = chat
    rid, _ = requested(chat)
    event_id = decide(chat, rid, "approve")
    with factory.begin() as db:
        row = db.get(SellerReview, rid)
        row.expires_at = utcnow() - timedelta(seconds=1)
    with factory() as db:
        assert events.context(db, db.get(OutboxEvent, event_id), utcnow()) is None
    with factory.begin() as db:
        conversations.withdraw_review(
            db, db.get(User, seller), rid, db.get(NegotiationSession, nid).epoch
        )
    with factory() as db:
        assert events.context(db, db.get(OutboxEvent, event_id), utcnow()) is None


def test_seller_review_trace_continues_to_delivery_without_private_payload(
    chat, signals
):
    factory, _seller, _buyer, store, _cid, _nid = chat
    runtime, exported, _logs, _metrics = signals
    marker = "PRIVATE_REVIEW_CANARY"
    with factory.begin() as db:
        db.get(Store, store).store_name = marker + str(store)
    with telemetry.span("conversation.write"):
        _rid, event_id = requested(chat)
    consume(factory, event_id)
    with factory() as db:
        source = db.get(OutboxEvent, event_id)
        assert telemetry.valid_parent(source.traceparent)
        deliveries = list(
            db.scalars(select(EmailDelivery).where(EmailDelivery.event_id == event_id))
        )
        child = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.email",
                OutboxEvent.refs["delivery_id"].astext == str(deliveries[0].id),
            )
        )
        assert child.traceparent.split("-")[1] == source.traceparent.split("-")[1]
        assert marker not in str(source.refs) + str(child.refs)
    runtime.traces.force_flush()
    spans = exported.get_finished_spans()
    assert {"conversation.write", "work.consume"} <= {span.name for span in spans}
    assert marker not in repr([dict(span.attributes) for span in spans])
