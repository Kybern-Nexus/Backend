"""Canonical append bridge, rollback, expiry and current after-sales access."""

# ruff: noqa: F401,F811
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from api.infrastructure import notification_monitoring
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.modules.commerce import disputes
from api.modules.commerce.dispute_models import DisputeCase, DisputeEntry
from api.modules.commerce.return_models import ReturnEvent
from api.modules.notifications import activity, events
from api.modules.notifications.models import EmailDelivery
from api.v1.app.notifications.notification_model import Notification
from verification.test_item_disputes import (
    buyer_cart,
    catalog,
    chat,
    funded_fixture,
    identity,
    open_dispute,
    opening,
    paid_dispute_scope,
    prepared,
    scenario,
    work,
)
from verification.test_notification_delivery import notices
from verification.test_offers import price_offer
from verification.test_seller_review_notifications import consume

pytestmark = pytest.mark.integration


def test_case_append_creates_reference_only_event_in_same_transaction(
    funded,
):
    scope = funded
    case = open_dispute(scope)
    ctx = scope[0]
    with ctx[0].begin() as db:
        entry = db.scalar(
            select(DisputeEntry).where(DisputeEntry.case_id == UUID(case["id"]))
        )
        source = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.case_activity",
                OutboxEvent.refs["record_id"].astext == str(entry.id),
            )
        )
        assert source and source.refs["order_id"] == str(scope[1]["id"])
        assert set(source.refs) == {"record_id", "order_id"}
        events.accept_event(db, source, now=scope[3].funded_at + timedelta(seconds=2))
        events.accept_event(db, source, now=scope[3].funded_at + timedelta(seconds=2))
        rows = list(
            db.scalars(
                select(EmailDelivery.user_id).where(EmailDelivery.event_id == source.id)
            )
        )
        assert rows == [ctx[1]]


def test_offer_expiry_is_scheduled_at_original_expiry_and_not_delivered_early(notices):
    factory, _seller, buyer, _store, _cid, nid = notices
    with factory.begin() as db:
        offer, _ = price_offer(db, buyer, nid)
        deadline = db.scalar(
            select(PersistedDeadline).where(
                PersistedDeadline.event_type == activity.OFFER_EXPIRY,
                PersistedDeadline.refs["offer_id"].astext == offer["id"],
            )
        )
        from api.modules.offers.models import Offer

        row = db.get(Offer, UUID(offer["id"]))
        assert deadline.due_at == row.expires_at
        source = SimpleNamespace(event_type=activity.OFFER_EXPIRY, refs=deadline.refs)
        assert (
            activity.context(db, source, row.expires_at - timedelta(seconds=1)) is None
        )
        assert activity.context(db, source, row.expires_at + timedelta(seconds=1))[
            0
        ] == [buyer]


def test_bridge_rollback_removes_source_with_immutable_record(funded):
    scope = funded
    case = open_dispute(scope)
    with scope[0][0]() as db:
        row = disputes.append(
            db,
            db.get(DisputeCase, UUID(case["id"])),
            scope[0][2],
            "statement",
            disputes.Statement(client_id=uuid4(), text="PRIVATE_ACTIVITY_CANARY"),
            text="PRIVATE_ACTIVITY_CANARY",
            now=scope[3].funded_at + timedelta(seconds=2),
        )
        ident = activity.uuid5(row.id, "notifications.case_activity")
        assert db.get(OutboxEvent, ident)
        db.rollback()
    with scope[0][0]() as db:
        assert db.get(OutboxEvent, ident) is None


def test_notification_snapshot_is_bounded_and_export_failure_keeps_business_usable(
    chat,
):
    factory = chat[0]
    with factory() as db:
        values = notification_monitoring.snapshot(db)
        assert set(values) == set(notification_monitoring.BUCKETS)
        assert all(type(count) is int and age >= 0 for count, age in values.values())
    runtime = SimpleNamespace(
        notification_work=values,
        notification_collection_ok=True,
        notification_updated_at=1,
    )

    def broken():
        raise RuntimeError("PRIVATE_DIAGNOSTIC_CANARY")

    assert not notification_monitoring.refresh(broken, runtime, timeout_ms=100)
    assert (
        runtime.notification_collection_ok is False
        and runtime.notification_work == values
    )
    with factory() as db:
        assert db.execute(select(1)).scalar() == 1


from verification.test_payouts import available_scope, eligible_scope, payout_scope
from verification.test_receipt_confirmation import received
from verification.test_refund_contracts import refund_scope
from verification.test_returns import return_scope


def test_return_proposal_notifies_buyer_without_private_instructions(return_scope):
    from verification.test_returns import act

    funded, case = return_scope
    act(return_scope)
    with funded[0][0].begin() as db:
        source = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.return_activity",
                OutboxEvent.refs["order_id"].astext == funded[1]["id"],
            )
        )
        events.accept_event(db, source, now=case["opened_at"] + timedelta(seconds=20))
        notice = db.scalar(
            select(Notification).where(Notification.user_id == funded[0][2])
        )
        assert notice.title == "Return activity to review"
        assert "PRIVATE_RETURN_ADDRESS" not in notice.body
        assert notice.href == f"/orders/{funded[1]['id']}"


def test_confirmed_refund_fact_notifies_only_canonical_order_participants(refund_scope):
    from api.modules.commerce import refund_execution as core
    from verification.test_refund_contracts import balances, fact, prepare

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        assert core.claim(db, ident)
    with funded[0][0].begin() as db:
        core.observe(db, ident, fact(refund_scope, ident))
    before = balances(funded)
    with funded[0][0].begin() as db:
        source = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.refund_outcome",
                OutboxEvent.refs["order_id"].astext == funded[1]["id"],
            )
        )
        assert source
        events.accept_event(db, source, now=utcnow() + timedelta(minutes=2))
        recipients = list(
            db.scalars(
                select(EmailDelivery.user_id).where(EmailDelivery.event_id == source.id)
            )
        )
        assert set(recipients) == {funded[0][1], funded[0][2]}
    assert balances(funded) == before


def test_authoritative_payout_success_notifies_only_merchant(eligible_scope):
    from verification.test_payouts import balances, claim, observation, observe, reserve

    scope = eligible_scope
    payout = reserve(scope)
    claim(scope, payout["id"])
    observe(scope, observation(scope, payout))
    before = balances(scope)
    with scope.ctx[0].begin() as db:
        source = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.payout_outcome",
                OutboxEvent.refs["payout_id"].astext == payout["id"],
            )
        )
        assert source
        events.accept_event(db, source, now=scope.now + timedelta(minutes=2))
        assert list(
            db.scalars(
                select(EmailDelivery.user_id).where(EmailDelivery.event_id == source.id)
            )
        ) == [scope.ctx[1]]
        notice = db.scalar(
            select(Notification).where(Notification.user_id == scope.ctx[1])
        )
        assert notice.href == "/seller/payouts"
    assert balances(scope) == before


def test_booked_release_receipt_notifies_without_duplicate_ledger_effect(received):
    from verification.test_guarded_item_release import Source, apply, balances, fact
    from verification.test_receipt_confirmation import confirm, selection

    scope = received
    confirm(scope, selection(scope.item_id, "1"))
    authority = Source(scope, "1")
    apply(scope, fact(scope, authority), authority)
    before = balances(scope)
    with scope.ctx[0].begin() as db:
        source = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.release_recorded",
                OutboxEvent.refs["order_id"].astext == str(scope.ident),
            )
        )
        assert source
        events.accept_event(db, source, now=scope.handed_at + timedelta(seconds=20))
        events.accept_event(db, source, now=scope.handed_at + timedelta(seconds=20))
    assert balances(scope) == before


def test_refund_credit_mismatch_never_becomes_a_success_alert(refund_scope):
    from api.modules.commerce import refund_execution as core
    from verification.test_refund_contracts import fact, prepare

    funded, *_ = refund_scope
    ident, _ = prepare(refund_scope)
    with funded[0][0].begin() as db:
        assert core.claim(db, ident)
    observation = fact(refund_scope, ident, net=1)
    with funded[0][0].begin() as db:
        result = core.observe(db, ident, observation)
        assert not result["refund_completed"]
        source = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "notifications.refund_outcome",
                OutboxEvent.refs["order_id"].astext == funded[1]["id"],
            )
        )
        assert result["state"] == "needs_review"
        assert source is None
