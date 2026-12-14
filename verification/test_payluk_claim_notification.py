"""Verify signed claims through canonical reconciliation and buyer delivery."""
# ruff: noqa: F401,F811

import asyncio
from datetime import timedelta
from uuid import uuid5

import pytest
from sqlalchemy import delete, select

from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline, utcnow
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_application import apply_capture
from api.infrastructure.payluk_execution_models import PaylukVerification
from api.infrastructure.payluk_models import PaylukWebhookIntake
from api.infrastructure.payluk_reconciliation import process_event
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.notifications import events, payluk_claims
from api.v1.app.notifications.notification_model import Notification
from verification.notification_cleanup import cleanup_sources
from verification.test_payluk_application import verified
from verification.test_payluk_capture_workflow import (  # noqa: F401
    buyer_cart,
    capture,
    case,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)
from verification.test_payluk_persistence import payload, receive

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "outcome",
    ["active", "closed_before_verification", "disputed_before_delivery", "wrong_token"],
)
def test_claim_notice_requires_current_bound_provider_evidence(
    capture,
    outcome,
    monkeypatch,
):
    ctx, attempt_id, record, _, _ = capture
    factory, seller, buyer, *_ = ctx
    config, at = verified(capture)
    config = config.model_copy(update={"PAYLUK_STAGING_WEBHOOK_ENABLED": True})
    monkeypatch.setattr(events, "settings", config)
    notice_id = uuid5(attempt_id, payluk_claims.EVENT)
    verification_ids, intake_ids, job_ids = [], [], []
    with factory.begin() as db:
        apply_capture(db, buyer, attempt_id, config=config, now=at)
        order_id = db.get(PaymentAttempt, attempt_id).order_id

    def callback(event_name, state, status, now):
        data = {
            **record.data,
            "state": state,
            "status": status,
        }
        if outcome == "wrong_token":
            data["paymentToken"] = "PY_unbound_synthetic"
        incoming = (
            {**data, "state": "OPENED", "status": "CLAIMED"}
            if event_name == "escrow.claimed"
            else data
        )
        raw = payload(config, event=event_name, **incoming)
        assert receive((factory, buyer, config), raw) == {"status": "recorded"}
        assert receive((factory, buyer, config), raw) == {"status": "recorded"}
        with factory() as db:
            row, intake = db.execute(
                select(PaylukVerification, PaylukWebhookIntake)
                .join(PaylukWebhookIntake)
                .where(PaylukWebhookIntake.event == event_name)
            ).one()
            assert intake.duplicates == 1
            intake_ids.append(intake.id)
            verification_ids.append(row.id)
            job = db.scalar(
                select(OutboxEvent).where(
                    OutboxEvent.event_type == "payluk.verify",
                    OutboxEvent.refs["verification_id"].astext == str(row.id),
                )
            )
            job_ids.append(job.id)

        class Provider:
            async def escrow(self, token):
                assert token == data["paymentToken"]
                return CanonicalRecord(data)

        for _ in range(2):
            assert (
                asyncio.run(
                    process_event(
                        factory,
                        job_ids[-1],
                        config=config,
                        adapter=Provider(),
                        now=now,
                    )
                )
                == "verified"
            )

    try:
        now = max(at, utcnow()) + timedelta(minutes=3)
        if outcome == "closed_before_verification":
            callback("escrow.claimed", "CLOSED", "COMPLETED", now)
        else:
            callback("escrow.claimed", "OPENED", "CLAIMED", now)
        if outcome == "disputed_before_delivery":
            callback(
                "escrow.disputed", "OPENED", "DISPUTED", now + timedelta(minutes=3)
            )
        with factory.begin() as db:
            notice = db.get(OutboxEvent, notice_id)
            if outcome in {"active", "disputed_before_delivery"}:
                assert set(notice.refs) == {"verification_id", "attempt_id", "order_id"}
                delivered_at = now + timedelta(minutes=4)
                assert (events.context(db, notice, delivered_at) is not None) == (
                    outcome == "active"
                )
                events.accept_event(db, notice)
                events.accept_event(db, notice)
            else:
                assert notice is None
            rows = db.scalars(
                select(Notification).where(
                    Notification.title == "The seller has requested payment release",
                    Notification.user_id.in_([buyer, seller]),
                )
            ).all()
            if outcome == "active":
                assert [(row.user_id, row.type, row.href) for row in rows] == [
                    (buyer, "order", f"/orders/{order_id}")
                ]
                assert "report a problem" in rows[0].body and "24" not in rows[0].body
            else:
                assert not rows
    finally:
        with factory.begin() as db:
            cleanup_sources(db, [notice_id])
            db.execute(
                delete(PaylukVerification).where(
                    PaylukVerification.id.in_(verification_ids)
                )
            )
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.refs["verification_id"].astext.in_(
                        [str(i) for i in verification_ids]
                    )
                )
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(job_ids)))
            db.execute(
                delete(PaylukWebhookIntake).where(
                    PaylukWebhookIntake.id.in_(intake_ids)
                )
            )
