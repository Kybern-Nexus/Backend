"""Aggregate lane observations, future/dead exclusion, freshness and pool hygiene."""

# ruff: noqa: F811 - imported pytest fixture is named by test parameters
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from api.infrastructure.jobs.models import OutboxEvent
from api.infrastructure.jobs.monitoring import collect, refresh
from verification.test_durable_jobs import emit, work  # noqa: F401

pytestmark = pytest.mark.integration


def test_lane_counts_and_due_age_ignore_completed_future_and_dead_timestamps(
    work, controlled_clock
):
    now = controlled_clock.now()
    before = collect(work[0], now=now)
    cases = [
        ("system.health", "pending", -10, "critical"),
        ("commerce.receipt.remindx", "pending", -20, "critical"),
        ("dialogue.respond", "published", 30, "dialogue"),
        ("notifications.email", "pending", 40, "notifications"),
        ("catalog.project", "dead", -100, "search"),
        ("system.dead_letter", "pending", -15, "dead_letter"),
        ("system.health", "completed", -500, "critical"),
    ]
    for kind, state, offset, _ in cases:
        ident = emit(work, now + timedelta(seconds=offset), event_type=kind)
        with work[0].begin() as db:
            db.get(OutboxEvent, ident).status = state
    after = collect(work[0], now=now)
    for lane in after:
        for state in ["pending", "published", "dead"]:
            expected = sum(
                kind_lane == lane and status == state
                for _, status, _, kind_lane in cases
            )
            assert after[lane][state] == before[lane][state] + expected
        expected_age = max(
            [
                before[lane]["oldest_due_seconds"],
                *[
                    -offset
                    for _, state, offset, kind_lane in cases
                    if kind_lane == lane
                    and state in {"pending", "published"}
                    and offset <= 0
                ],
            ]
        )
        assert after[lane]["oldest_due_seconds"] == expected_age


def test_metrics_statement_timeout_does_not_leak_to_next_pool_user(work):
    isolated = create_engine(work[0].kw["bind"].url, pool_size=1, max_overflow=0)
    factory = sessionmaker(bind=isolated)
    try:
        with factory() as db:
            previous = db.scalar(text("SHOW statement_timeout"))
        collect(factory, timeout_ms=3210)
        with factory() as db:
            assert db.scalar(text("SHOW statement_timeout")) == previous
    finally:
        isolated.dispose()


def test_failed_collection_preserves_last_good_snapshot_and_marks_it_unhealthy(caplog):
    previous = {
        "lanes": {"critical": {"pending": 7}},
        "updated_at": 123,
        "collection_ok": True,
    }
    runtime = SimpleNamespace(outbox_work=previous, backlog={"pending": 7})

    def failed():
        raise SQLAlchemyError("PRIVATE_CANARY")

    assert refresh(failed, runtime) is False
    assert runtime.outbox_work["lanes"] == previous["lanes"]
    assert runtime.outbox_work["updated_at"] == 123
    assert runtime.outbox_work["collection_ok"] is False
    assert runtime.backlog == {"pending": 7}
    fresh = SimpleNamespace(outbox_work={}, backlog={})
    assert refresh(failed, fresh) is False
    assert fresh.outbox_work == {"collection_ok": False}
    assert "PRIVATE_CANARY" not in caplog.text
    assert "SQLAlchemyError" in caplog.text
