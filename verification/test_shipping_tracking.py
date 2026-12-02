"""Authenticated notifications, durable refresh and missed-event recovery."""

# ruff: noqa: F401
import asyncio
import hashlib
import hmac
import json
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select, delete
from api.infrastructure.jobs.models import utcnow, OutboxEvent, InboxReceipt
from api.modules.shipping import tracking, booking, service
from api.modules.shipping.models import (
    ShippingBooking as Booking,
    ShippingTrackingCursor as Cursor,
    ShippingWebhookIntake as Intake,
)
from verification.test_shipping_booking import (
    ready,
    submit,
    shipping,
    catalog,
    identity,
    work,
)
from verification.test_shipping_preparation import reset

pytestmark = pytest.mark.integration


@pytest.fixture
def tracked(ready):
    case, api, quote, command = ready
    cfg = case[2].model_copy(
        update={"SHIPPING_TRACKING_ENABLED": True, "SHIPPING_WEBHOOK_ENABLED": True}
    )
    ready = ((case[0], case[1], cfg), api, quote, command)
    created = submit(ready)
    try:
        yield ready, UUID(created["id"])
    finally:
        with case[0].begin() as db:
            db.execute(delete(Intake).where(Intake.scope == service.scope(cfg)))
            db.execute(delete(Cursor).where(Cursor.booking_id == UUID(created["id"])))
            events = select(OutboxEvent.id).where(
                OutboxEvent.event_type == tracking.EVENT,
                OutboxEvent.refs["booking_id"].astext == created["id"],
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))


def raw(event="shipment.status.changed", reference="SB-synthetic", status="delivered"):
    return json.dumps(
        {
            "event": event,
            "order_id": reference,
            "status": status,
            "ship_to": {"email": "private@example.invalid"},
        }
    ).encode()


def signature(body, cfg):
    return hmac.new(
        cfg.SHIPBUBBLE_API_KEY.get_secret_value().encode(), body, hashlib.sha512
    ).hexdigest()


def receive(tracked, body=None):
    (case, api, _, _), ident = tracked
    body = body or raw()
    return tracking.record(case[0], body, signature(body, case[2]), case[2])


def run(tracked):
    (case, api, _, _), ident = tracked
    reset(case)
    with case[0]() as db:
        event = db.get(Cursor, ident).event_id
    return asyncio.run(
        tracking.process_event(case[0], event, config=case[2], adapter=api)
    )


def test_signed_delivery_notification_never_sets_status_until_canonical_read(tracked):
    (case, api, _, _), ident = tracked
    receive(tracked)
    with case[0]() as db:
        assert db.get(Booking, ident).state == "submitted"
        intake = db.scalar(select(Intake).where(Intake.booking_id == ident))
        assert (
            intake.state == "matched"
            and "private@example.invalid" not in intake.encrypted_payload
        )
        assert "private@example.invalid" not in str(
            db.get(OutboxEvent, db.get(Cursor, ident).event_id).refs
        )
    assert run(tracked) == "verified"
    with case[0]() as db:
        value = booking.view(db.get(Booking, ident), case[2])
        assert (
            value["courier_status"] == "Awaiting courier confirmation"
        )  # Canonical still pending.
        assert tracking.view(db, db.get(Booking, ident), case[2])["state"] == "current"
    assert api.creates == 1 and api.reads == 1


def test_duplicate_callback_coalesces_without_duplicate_jobs(tracked):
    (case, _, _, _), ident = tracked
    receive(tracked)
    with case[0]() as db:
        event = db.get(Cursor, ident).event_id
    receive(tracked)
    with case[0]() as db:
        assert db.get(Cursor, ident).event_id == event
        assert (
            db.scalar(select(Intake).where(Intake.booking_id == ident)).duplicates == 1
        )


@pytest.mark.parametrize(
    "body,header",
    [(raw(), "0" * 128), (b'{"event":"x","event":"y"}', None), (b"NaN", None)],
)
def test_forged_or_ambiguous_messages_are_rejected(tracked, body, header):
    (case, _, _, _), _ = tracked
    with pytest.raises(tracking.InvalidNotification):
        tracking.record(case[0], body, header or signature(body, case[2]), case[2])
    with case[0]() as db:
        assert (
            db.scalar(select(Intake.id).where(Intake.scope == service.scope(case[2])))
            is None
        )


def test_unknown_reference_is_retained_without_adopting_a_shipment(tracked):
    (case, api, _, _), ident = tracked
    receive(tracked, raw(reference="SB-unrelated"))
    with case[0]() as db:
        assert db.get(Cursor, ident) is None
        assert (
            db.scalar(select(Intake).where(Intake.provider_id == "SB-unrelated")).state
            == "unmatched"
        )
    assert api.reads == 0


def test_catchup_creates_work_without_any_webhook_and_recovers_expired_lease(tracked):
    (case, _, _, _), ident = tracked
    tracking.sweep(case[0], case[2])
    with case[0].begin() as db:
        cursor = db.get(Cursor, ident)
        original = cursor.event_id
        db.get(OutboxEvent, original).status = "completed"
        cursor.state, cursor.lease_id = "reading", uuid4()
        cursor.lease_until = utcnow() - timedelta(seconds=1)
    tracking.sweep(case[0], case[2])
    with case[0]() as db:
        assert db.get(Cursor, ident).event_id != original
    assert run(tracked) == "verified"


def test_changed_fee_stays_under_review_and_stale_callback_does_not_roll_back_canonical_status(
    tracked,
):
    (case, api, _, _), ident = tracked
    api.result.update(status="delivered", wallet_debit_minor=1)
    receive(tracked, raw(status="pending"))
    assert run(tracked) == "review"
    with case[0]() as db:
        value = booking.view(db.get(Booking, ident), case[2])
        assert value["courier_status"] == "Carrier reports delivery"
        assert value["state"] == "review"
    assert api.creates == 1


def test_changed_credentials_cannot_process_old_tracking(tracked):
    (case, api, _, _), ident = tracked
    receive(tracked)
    with case[0]() as db:
        event = db.get(Cursor, ident).event_id
    cfg = case[2].model_copy(
        update={"SHIPBUBBLE_API_KEY": SecretStr("sb_prod_different")}
    )
    assert (
        asyncio.run(tracking.process_event(case[0], event, config=cfg, adapter=api))
        == "unavailable"
    )
    assert api.reads == 0


def test_http_callback_requires_signature_and_commits_before_success(
    tracked, monkeypatch, caplog
):
    import logging

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.infrastructure.diagnostics import SafeJSONFormatter
    from api.modules.shipping import webhook

    (case, api, _, _), ident = tracked
    monkeypatch.setattr(webhook, "settings", case[2])
    monkeypatch.setattr(webhook, "SessionLocal", case[0])
    app = FastAPI()
    app.include_router(webhook.router)
    body = raw()
    with TestClient(app) as client:
        path = "/api/v1/integrations/shipbubble/webhook"
        caplog.set_level(logging.WARNING, logger="martsplaza.diagnostics")
        assert (
            client.post(
                path, content=body, headers={"Content-Type": "application/json"}
            ).status_code
            == 401
        )
        assert caplog.records[-1].event == "shipping.webhook.signature_missing"
        for payload, sig, reason in [
            (body, "PRIVATE_SIGNATURE_CANARY", "signature_format"),
            (body, "0" * 128, "signature_mismatch"),
            (
                b'{"private":"PRIVATE_PAYLOAD_CANARY"}',
                signature(b'{"private":"PRIVATE_PAYLOAD_CANARY"}', case[2]),
                "payload_invalid",
            ),
            (b"", signature(b"", case[2]), "body_invalid"),
        ]:
            rejected = client.post(
                path,
                content=payload,
                headers={
                    "Content-Type": "application/json",
                    "x-ship-signature": sig,
                },
            )
            assert rejected.status_code == 401
            assert rejected.json() == {"detail": "Invalid notification"}
            record = caplog.records[-1]
            formatted = SafeJSONFormatter().format(record)
            assert json.loads(formatted)["event"] == f"shipping.webhook.{reason}"
            assert "PRIVATE_" not in formatted
            assert sig not in formatted
        with case[0]() as db:
            assert db.scalar(select(Intake).where(Intake.booking_id == ident)) is None
        response = client.post(
            path,
            content=body,
            headers={
                "Content-Type": "application/json",
                "x-ship-signature": signature(body, case[2]),
            },
        )
        assert response.status_code == 200 and response.json() == {"received": True}
        with case[0]() as db:
            assert db.get(Cursor, ident).event_id
        assert api.reads == 0  # Acknowledgement performs no provider network call.


def test_read_failures_retry_with_backoff_without_rebooking(tracked):
    (case, api, _, _), ident = tracked
    receive(tracked)
    from api.modules.shipping.provider import ShippingUnavailable

    async def unavailable(reference):
        raise ShippingUnavailable(503)

    api.shipment = unavailable
    assert run(tracked) == "unavailable"
    with case[0]() as db:
        cursor = db.get(Cursor, ident)
        assert cursor.failures == 1 and cursor.due_at > utcnow()
        assert cursor.event_id is None
        assert tracking.view(db, db.get(Booking, ident), case[2])["state"] == "delayed"
    assert api.creates == 1


def test_worker_acknowledgement_and_post_commit_processing(tracked):
    from api.infrastructure.jobs.service import consume

    (case, api, _, _), ident = tracked
    receive(tracked)
    with case[0]() as db:
        event = db.get(Cursor, ident).event_id
    assert (
        consume(case[0], event, {tracking.EVENT: lambda db, row: None}) == "completed"
    )
    assert run(tracked) == "verified"
    assert (
        asyncio.run(tracking.process_event(case[0], event, config=case[2], adapter=api))
        == "superseded"
    )
    assert api.reads == 1


def test_notification_during_lookup_schedules_another_read(tracked):
    (case, api, _, _), ident = tracked
    receive(tracked)
    original = api.shipment

    async def newer(reference):
        receive(tracked, raw(status="in_transit"))
        return await original(reference)

    api.shipment = newer
    assert run(tracked) == "verified"
    with case[0]() as db:
        assert db.get(Cursor, ident).due_at <= utcnow()
    tracking.sweep(case[0], case[2])
    with case[0]() as db:
        assert db.get(Cursor, ident).event_id is not None


def test_documented_signed_snapshot_without_event_only_requests_refresh(tracked):
    (case, api, _, _), ident = tracked
    body = json.dumps({"order_id": "SB-synthetic", "status": "completed"}).encode()
    receive(tracked, body)
    with case[0]() as db:
        inbox = db.scalar(select(Intake).where(Intake.booking_id == ident))
        assert inbox.event == "shipment.snapshot"
    assert api.reads == 0
    assert run(tracked) == "verified"
    with case[0]() as db:
        assert (
            booking.view(db.get(Booking, ident), case[2])["courier_status"]
            == "Awaiting courier confirmation"
        )


def test_tracking_continues_when_new_bookings_are_disabled(tracked):
    (case, api, _, _), ident = tracked
    receive(tracked)
    with case[0]() as db:
        event = db.get(Cursor, ident).event_id
    cfg = case[2].model_copy(update={"SHIPPING_BOOKING_ENABLED": False})
    reset(case)
    assert (
        asyncio.run(tracking.process_event(case[0], event, config=cfg, adapter=api))
        == "verified"
    )


def test_populated_tracking_evidence_blocks_schema_downgrade(tracked, monkeypatch):
    from importlib import import_module
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    migration = import_module(
        "api.v1.database.migrations.versions.t02e20261119d_shipping_tracking"
    )
    (case, _, _, _), ident = tracked
    receive(tracked)
    with pytest.raises(DBAPIError):
        with case[0].begin() as db:
            monkeypatch.setattr(
                migration, "op", Operations(MigrationContext.configure(db.connection()))
            )
            migration.downgrade()
    with case[0]() as db:
        assert db.get(Cursor, ident) is not None


def test_callback_arriving_before_booking_reference_is_linked_only_after_create_evidence(
    tracked,
):
    (case, _, _, _), ident = tracked
    with case[0].begin() as db:
        db.get(Booking, ident).provider_id = None
    receive(tracked)
    with case[0]() as db:
        assert (
            db.scalar(
                select(Intake).where(Intake.scope == service.scope(case[2]))
            ).state
            == "unmatched"
        )
        assert db.get(Cursor, ident) is None
    with case[0].begin() as db:
        db.get(Booking, ident).provider_id = "SB-synthetic"
    tracking.sweep(case[0], case[2])
    with case[0]() as db:
        assert (
            db.scalar(select(Intake).where(Intake.booking_id == ident)).state
            == "matched"
        )
        assert db.get(Cursor, ident).event_id is not None


def test_courier_page_does_not_present_old_test_bookings_as_current_live_records(
    tracked, monkeypatch
):
    from types import SimpleNamespace
    from fastapi import Response
    from api.modules.shipping import http

    (case, _, _, _), ident = tracked
    cfg = case[2].model_copy(
        update={"SHIPBUBBLE_API_KEY": SecretStr("sb_prod_other_account")}
    )
    monkeypatch.setattr(http, "settings", cfg)
    with case[0]() as db:
        data = http.overview(Response(), user=SimpleNamespace(id=case[1]), db=db)
    assert data["environment"] == "live"
    assert data["operations"] == [] and data["bookings"] == []


def test_operator_report_keeps_empty_intake_distinct_from_an_expired_filter(tracked):
    from datetime import datetime
    from api.modules.shipping.report import report

    (case, api, _, _), _ = tracked
    value = report(case[0], case[2])
    assert value["notification_states"] == []
    assert value["unmatched_notifications"] == 0
    assert datetime.fromisoformat(value["server_utc"]).utcoffset() == timedelta(0)
    assert api.creates == 1 and api.reads == 0


def test_operator_report_includes_old_intakes_and_recent_duplicate_delivery(tracked, monkeypatch):
    from api.modules.shipping.report import report

    (case, api, _, _), _ = tracked
    cfg = case[2]
    now = utcnow()
    old = now - timedelta(days=2)
    body = raw(reference="SB-private-unmatched")
    with monkeypatch.context() as time:
        time.setattr(tracking, "utcnow", lambda: old)
        receive(tracked, body)
    receive(tracked, body)
    receive(tracked)
    value = report(case[0], cfg)
    states = {row["state"]:row for row in value["notification_states"]}
    assert value["unmatched_notifications"] == 1
    assert states["unmatched"]["records"] == 1
    assert states["unmatched"]["duplicate_deliveries"] == 1
    assert states["unmatched"]["latest_received_at"] == old.isoformat()
    from datetime import datetime
    assert datetime.fromisoformat(states["unmatched"]["latest_seen_at"]) >= now
    assert states["matched"]["records"] == 1
    assert states["matched"]["duplicate_deliveries"] == 0
    encoded = json.dumps(value)
    assert "SB-private-unmatched" not in encoded
    assert "private@example.invalid" not in encoded
    assert cfg.SHIPBUBBLE_API_KEY.get_secret_value() not in encoded
    assert api.creates == 1 and api.reads == 0


def test_operator_report_never_includes_another_provider_accounts_intake(tracked):
    from api.modules.shipping.report import report

    (case, _, _, _), _ = tracked
    cfg = case[2]
    other = cfg.model_copy(update={"SHIPBUBBLE_API_KEY":SecretStr("sb_sandbox_other_report")})
    body = raw(reference="SB-other-private")
    try:
        tracking.record(case[0], body, signature(body, other), other)
        assert report(case[0], cfg)["notification_states"] == []
        assert report(case[0], other)["unmatched_notifications"] == 1
    finally:
        with case[0].begin() as db:
            db.execute(delete(Intake).where(Intake.scope == service.scope(other)))


def test_disabled_operator_report_does_not_open_a_database_connection():
    from types import SimpleNamespace
    from api.modules.shipping.report import report

    def forbidden():
        raise AssertionError("Disabled report must not open a database connection")

    assert report(forbidden, SimpleNamespace(SHIPPING_ENABLED=False)) == {"enabled":False}
