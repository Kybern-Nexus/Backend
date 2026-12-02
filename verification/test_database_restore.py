"""Actual PostgreSQL backup/restore, retained jobs and uncertain-operation fences."""

# ruff: noqa: F401, F811
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import InboxReceipt, PersistedDeadline, utcnow
from api.modules.shipping import booking, cancellation
from api.modules.shipping.models import ShippingBooking, ShippingCancellation
from verification import database_restore as restore
from verification.test_courier_cancellation import (
    CancelAPI,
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
    run,
    setup,
    shipping,
    work,
)

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "url,container",
    [
        ("postgresql://test:synthetic@127.0.0.1/martsplaza_db", "backend-postgres"),
        (
            "postgresql://test:synthetic@db.example.test/backend_verify",
            "backend-postgres",
        ),
        ("postgresql://test:synthetic@127.0.0.1/backend_verify", "postgres; exit 1"),
    ],
)
def test_restore_refuses_nonisolated_source_before_any_command(url, container):
    with pytest.raises(restore.RestoreError):
        restore.require_source(SimpleNamespace(url=make_url(url)), container)


def test_restored_snapshot_preserves_data_jobs_crypto_and_submission_fence(
    courier, work
):
    c = courier
    api = setup(c)
    ident, _ = bookings(c)[0]
    api.timeout = True
    assert run(c, api, ident) == "unknown"
    calls = []

    def handler(db, event):
        calls.append(event.id)

    with c[0].begin() as db:
        done = jobs.enqueue(db, "system.restore_probe", {"order_id": c[1]})
        pending = jobs.enqueue(db, "system.restore_probe", {"order_id": c[1]})
        deadline = jobs.schedule(
            db,
            "system.restore_probe",
            {"order_id": c[1]},
            utcnow() + timedelta(hours=1),
        )
        db.flush()
        done_id, pending_id, deadline_id = done.id, pending.id, deadline.id
        work[2].update([done_id, pending_id])
        work[3].add(deadline_id)
    jobs.consume(c[0], done_id, {"system.restore_probe": handler})
    calls.clear()
    with c[0]() as db:
        original = booking.payload(db.get(ShippingBooking, ident), c[2])
    with restore.restored_database(c[0].kw["bind"]) as (destination, report):
        factory = sessionmaker(bind=destination, expire_on_commit=False)
        assert report["snapshot_matches"] and report["schema_matches"]
        assert report["tables_verified"] > 100
        with factory() as db:
            assert db.get(InboxReceipt, done_id)
            assert db.get(PersistedDeadline, deadline_id).status == "pending"
            assert booking.payload(db.get(ShippingBooking, ident), c[2]) == original
            assert db.get(ShippingCancellation, ident).state == "unknown"
        assert (
            jobs.consume(factory, done_id, {"system.restore_probe": handler})
            == "completed"
        )
        assert calls == []
        for _ in range(2):
            assert (
                jobs.consume(factory, pending_id, {"system.restore_probe": handler})
                == "completed"
            )
        assert calls == [pending_id]
        recovered_api = CancelAPI(factory, c[2])
        assert (
            asyncio.run(
                cancellation.process(factory, ident, c[2], adapter=recovered_api)
            )
            == "unknown"
        )
        assert recovered_api.cancels == []
        with pytest.raises(DBAPIError):
            with factory.begin() as db:
                db.execute(
                    text(
                        "UPDATE shipping_cancellations SET submitted_at=NULL WHERE booking_id=:id"
                    ),
                    {"id": ident},
                )
        with factory.begin() as db:
            baseline = restore.fingerprint(db.connection())
            db.execute(
                text(
                    "ALTER TABLE shipping_cancellations DROP CONSTRAINT ck_shipping_cancellation_state"
                )
            )
            db.execute(
                text(
                    "ALTER TABLE shipping_cancellations ADD CONSTRAINT ck_shipping_cancellation_state CHECK(state IN ('submitting','waiting','unknown','confirmed','review','forged'))"
                )
            )
            changed = restore.fingerprint(db.connection())
            assert changed["tables"] == baseline["tables"]
            assert (
                changed["schema_sections"]["constraints"]
                != baseline["schema_sections"]["constraints"]
            )
            assert (
                changed["schema_sections"]["indexes"]
                == baseline["schema_sections"]["indexes"]
            )
            db.execute(text("DROP INDEX ix_outbox_lane_search"))
            db.execute(
                text(
                    "CREATE INDEX ix_outbox_lane_search ON outbox_events(available_at,id) WHERE status IN ('pending','published') AND event_type='system.restore_probe'"
                )
            )
            altered_index = restore.fingerprint(db.connection())
            assert (
                altered_index["schema_sections"]["indexes"]
                != changed["schema_sections"]["indexes"]
            )
            assert (
                altered_index["schema_sections"]["constraints"]
                == changed["schema_sections"]["constraints"]
            )
    assert report["temporary_database_removed"]
    assert report["application_workers_started"] is False
    assert report["production_recovery_verified"] is False


def test_failed_restore_removes_only_its_target_and_preserves_source(work, monkeypatch):
    engine = work[0].kw["bind"]
    with engine.connect() as db:
        before = restore.fingerprint(db)
        databases = set(
            db.scalars(
                text(
                    "SELECT datname FROM pg_database WHERE datname LIKE 'martsplaza_restore_%'"
                )
            )
        )
    actual_command = restore.command

    def failing(engine, container, program, *args, **kwargs):
        if program == "pg_restore":
            raise restore.RestoreError("Injected interrupted restore")
        return actual_command(engine, container, program, *args, **kwargs)

    monkeypatch.setattr(restore, "command", failing)
    with pytest.raises(restore.RestoreError, match="Injected interrupted restore"):
        with restore.restored_database(engine):
            pytest.fail("An interrupted restore must not yield a usable database")
    with engine.connect() as db:
        assert restore.fingerprint(db) == before
        assert (
            set(
                db.scalars(
                    text(
                        "SELECT datname FROM pg_database WHERE datname LIKE 'martsplaza_restore_%'"
                    )
                )
            )
            == databases
        )
