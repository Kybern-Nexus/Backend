"""Real RabbitMQ/Celery delivery of a recipient-safe in-app notification."""

# ruff: noqa: F401,F811
from uuid import UUID

import pytest
from sqlalchemy import func, select

from api.infrastructure.jobs.models import InboxReceipt, OutboxEvent
from api.modules.notifications.models import EmailDelivery
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.notifications.preferences import PreferenceUpdate, update_preferences
from verification.test_broker_delivery import broker, until
from verification.test_conversations import catalog, chat, identity, work
from verification.test_notification_delivery import notices
from verification.test_offers import price_offer
from verification.test_order_fulfilment import funded, scenario, prepared, buyer_cart

pytestmark = [pytest.mark.integration, pytest.mark.broker]


def test_real_worker_consumes_source_event_and_redelivery_stays_deduplicated(
    notices, broker
):
    factory, _, buyer, _, conversation, nid = notices
    _, publisher, start, _, _, app, _ = broker
    with factory.begin() as db:
        update_preferences(
            db, buyer, PreferenceUpdate(in_app=True, email=False, expected_revision=0)
        )
        offer, _ = price_offer(db, buyer, nid)
        event_id = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "notifications.offer_issued",
                OutboxEvent.refs["offer_id"].astext == offer["id"],
            )
        )
    start()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))

    def completed():
        with factory() as db:
            return (
                db.get(OutboxEvent, event_id).status == "completed"
                and db.scalar(
                    select(Notification.id).where(
                        Notification.user_id == buyer,
                        Notification.href
                        == f"/messages?conversation_id={conversation}",
                    )
                )
                is not None
            )

    until(completed)
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))
    until(lambda: bool(app.control.ping(timeout=0.5)))
    with factory() as db:
        assert db.get(InboxReceipt, event_id)
        assert db.get(OutboxEvent, event_id).handler_attempts == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.user_id == buyer,
                    Notification.href == f"/messages?conversation_id={conversation}",
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(EmailDelivery.state).where(EmailDelivery.event_id == event_id)
            )
            == "suppressed"
        )


def test_real_worker_sends_queued_email_to_local_mailpit(notices, broker, monkeypatch):
    import json
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen

    from api.v1.app.user.models.user_model import User

    # The worker is a separate process: synthetic SMTP stays on loopback Mailpit.
    for key, value in {
        "SMTP_HOST": "127.0.0.1",
        "SMTP_PORT": "1025",
        "SMTP_FROM": "updates@example.test",
        "SMTP_SECURITY": "none",
        "SMTP_USER": "",
        "SMTP_PASS": "",
    }.items():
        monkeypatch.setenv(key, value)
    factory, _, buyer, _, _, nid = notices
    _, publisher, start, _, _, _, _ = broker
    with factory.begin() as db:
        offer, _ = price_offer(db, buyer, nid)
        event_id = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "notifications.offer_issued",
                OutboxEvent.refs["offer_id"].astext == offer["id"],
            )
        )
        address = db.get(User, buyer).email
    start()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))

    def ready():
        with factory() as db:
            return (
                db.scalar(
                    select(EmailDelivery.id).where(EmailDelivery.event_id == event_id)
                )
                is not None
            )

    until(ready)
    with factory() as db:
        delivery = db.scalar(
            select(EmailDelivery).where(EmailDelivery.event_id == event_id)
        )
        ident = delivery.id
        job = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.email",
                OutboxEvent.refs["delivery_id"].astext == str(ident),
            )
        )
        publisher.publish(job)

    def accepted():
        with factory() as db:
            return db.get(EmailDelivery, ident).state == "accepted"

    until(accepted)
    url = "http://127.0.0.1:8025/api/v1/search?" + urlencode({"query": "to:" + address})
    with urlopen(url, timeout=10) as response:
        messages = json.load(response)["messages"]
    assert len(messages) == 1 and messages[0]["Subject"] == "New offer to review"
    request = Request(
        "http://127.0.0.1:8025/api/v1/messages",
        data=json.dumps({"IDs": [messages[0]["ID"]]}).encode(),
        headers={"Content-Type": "application/json"},
        method="DELETE",
    )
    with urlopen(request, timeout=10) as response:
        assert response.status in (200, 204)


def test_real_worker_routes_seller_review_event_and_redelivery_once(notices, broker):
    from verification.test_seller_review_notifications import requested

    factory, seller, _buyer, _store, conversation, _nid = notices
    _, publisher, start, _, _, app, _ = broker
    with factory.begin() as db:
        update_preferences(
            db, seller, PreferenceUpdate(in_app=True, email=False, expected_revision=0)
        )
    _review_id, event_id = requested(notices)
    start()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))

    def completed():
        with factory() as db:
            return db.get(OutboxEvent, event_id).status == "completed"

    until(completed)
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))
    until(lambda: bool(app.control.ping(timeout=0.5)))
    with factory() as db:
        assert db.get(InboxReceipt, event_id)
        assert db.get(OutboxEvent, event_id).handler_attempts == 1
        rows = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id == seller,
                    Notification.href == f"/messages?conversation_id={conversation}",
                )
            )
        )
        assert len(rows) == 1 and rows[0].title == "Seller review requested"


def test_real_worker_routes_paid_order_to_buyer_and_merchant(funded, broker):
    ctx, order, *_ = funded
    factory, seller, buyer, *_ = ctx
    _, publisher, start, _, _, app, _ = broker
    with factory.begin() as db:
        for ident in (seller, buyer):
            update_preferences(
                db,
                ident,
                PreferenceUpdate(in_app=True, email=False, expected_revision=0),
            )
        event_id = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "notifications.order_paid",
                OutboxEvent.refs["order_id"].astext == order["id"],
            )
        )
    start()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))

    def completed():
        with factory() as db:
            return db.get(OutboxEvent, event_id).status == "completed"

    until(completed)
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))
    until(lambda: bool(app.control.ping(timeout=0.5)))
    with factory() as db:
        assert db.get(OutboxEvent, event_id).handler_attempts == 1
        rows = list(
            db.scalars(
                select(Notification).where(
                    Notification.user_id.in_([seller, buyer]),
                    Notification.type == "order",
                )
            )
        )
        assert {row.user_id: row.href for row in rows} == {
            buyer: f"/orders/{order['id']}",
            seller: f"/seller/orders/{order['id']}",
        }
        assert len(rows) == 2


def test_real_worker_routes_private_case_activity_without_copying_statement(
    funded, broker
):
    from verification.test_item_disputes import open_dispute
    from api.modules.commerce.dispute_models import DisputeEntry

    ctx, order, *_ = funded
    factory, seller, *_ = ctx
    _, publisher, start, _, _, app, _ = broker
    case = open_dispute(funded)
    with factory.begin() as db:
        update_preferences(
            db, seller, PreferenceUpdate(in_app=True, email=False, expected_revision=0)
        )
        entry = db.scalar(
            select(DisputeEntry).where(DisputeEntry.case_id == UUID(case["id"]))
        )
        event_id = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "notifications.case_activity",
                OutboxEvent.refs["record_id"].astext == str(entry.id),
            )
        )
    start()
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))

    def completed():
        with factory() as db:
            return db.get(OutboxEvent, event_id).status == "completed"

    until(completed)
    with factory() as db:
        publisher.publish(db.get(OutboxEvent, event_id))
    until(lambda: bool(app.control.ping(timeout=0.5)))
    with factory() as db:
        assert db.get(OutboxEvent, event_id).handler_attempts == 1
        notice = db.scalar(
            select(Notification).where(
                Notification.user_id == seller,
                Notification.title == "Case activity to review",
            )
        )
        assert notice.href == f"/seller/orders/{order['id']}"
        assert "PRIVATE_DISPUTE_DETAIL" not in notice.body
