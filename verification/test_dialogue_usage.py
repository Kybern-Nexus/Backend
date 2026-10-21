"""Cross-worker limits, immutable price accounting and safe retention on real PostgreSQL."""

# ruff: noqa: F811
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete

from verification.test_conversations import chat, catalog, identity, work  # noqa: F401
from verification.test_dialogue_service import message
from api.modules.dialogue import budget, context, usage
from api.modules.dialogue.adapter import ModelUnavailable, Usage
from api.modules.dialogue.models import Invocation
from api.infrastructure.jobs.models import utcnow
from api.v1.app.user.models.user_model import User

pytestmark = pytest.mark.integration


@pytest.fixture
def prepared(chat):
    mid = message(chat)
    with chat[0].begin() as db:
        result = context.prepare(db, db.get(User, chat[2]), chat[5], mid)
    yield result
    with chat[0].begin() as db:
        db.execute(delete(Invocation).where(Invocation.buyer_id == chat[2]))


def test_concurrency_admission_and_expired_slot_recovery(chat, prepared):
    now = utcnow()
    limits = budget.Limits(max_concurrent=1)
    with chat[0].begin() as db:
        budget.reserve(db, prepared, limits, timeout_seconds=8, now=now)
    with pytest.raises(ModelUnavailable, match="concurrency_limit"):
        with chat[0].begin() as db:
            budget.reserve(
                db,
                replace(prepared, message_id=uuid4()),
                limits,
                timeout_seconds=8,
                now=now,
            )
    with chat[0].begin() as db:
        _, admitted = budget.reserve(
            db,
            replace(prepared, message_id=uuid4()),
            limits,
            timeout_seconds=8,
            now=now + timedelta(seconds=14),
        )
        assert admitted


def test_provider_failure_window_stops_new_calls_but_preserves_replay(chat, prepared):
    now = utcnow()
    limits = budget.Limits(failure_limit=1)
    with chat[0].begin() as db:
        budget.reserve(db, prepared, limits, timeout_seconds=8, now=now)
        budget.finish(db, prepared.message_id, "unavailable")
    with chat[0].begin() as db:
        _, admitted = budget.reserve(db, prepared, limits, timeout_seconds=8, now=now)
        assert not admitted
    with pytest.raises(ModelUnavailable, match="provider_circuit_open"):
        with chat[0].begin() as db:
            budget.reserve(
                db,
                replace(prepared, message_id=uuid4()),
                limits,
                timeout_seconds=8,
                now=now,
            )
    with chat[0].begin() as db:
        _, admitted = budget.reserve(
            db,
            replace(prepared, message_id=uuid4()),
            limits,
            timeout_seconds=8,
            now=now + timedelta(seconds=61),
        )
        assert admitted


def test_usage_estimate_keeps_call_time_rates_thinking_and_unknowns(chat, prepared):
    limits = budget.Limits()
    now = utcnow()
    with chat[0].begin() as db:
        budget.reserve(db, prepared, limits, timeout_seconds=8, now=now)
        budget.finish(
            db,
            prepared.message_id,
            "interpreted",
            {"status": "interpreted"},
            Usage(1000, 100, 20),
        )
        budget.reserve(
            db,
            replace(prepared, message_id=uuid4()),
            limits,
            timeout_seconds=8,
            now=now,
        )
        report = usage.snapshot(
            db, replace(limits, input_microusd_per_million=999_999), now=now
        )
    assert report["calls"] == 2 and report["usage_unknown_calls"] == 1
    assert report["usage_known_calls"] == 1
    assert (
        report["estimated_reported_microusd"] == 430
    )  # 250 input + 180 output/thinking
    assert report["reserved_microusd"] > 430
    assert str(prepared.buyer_id) not in str(report)


def test_result_retention_preserves_budget_dedupe_and_accounting(chat, prepared):
    now = utcnow()
    old = now - timedelta(days=91)
    limits = budget.Limits()
    with chat[0].begin() as db:
        budget.reserve(db, prepared, limits, timeout_seconds=8, now=old)
        budget.finish(
            db,
            prepared.message_id,
            "interpreted",
            {"proposal": {"public_excerpt": "synthetic listing text"}},
            Usage(1000, 100, 0),
        )
    with chat[0].begin() as db:
        assert usage.prune_results(db, now=now) == 1
    with chat[0].begin() as db:
        assert usage.prune_results(db, now=now) == 0
        row, admitted = budget.reserve(db, prepared, limits, timeout_seconds=8, now=now)
        assert not admitted and row.result is None and row.input_tokens == 1000
        assert budget.replay(row)["status"] == "unavailable"


def test_retention_skips_pending_turn_and_inflight_invocation(chat, prepared):
    from api.modules.dialogue.models import Turn

    now = utcnow()
    old = now - timedelta(days=91)
    with chat[0].begin() as db:
        budget.reserve(db, prepared, budget.Limits(), timeout_seconds=8, now=old)
        budget.finish(db, prepared.message_id, "interpreted", {"status": "interpreted"})
        db.add(
            Turn(
                message_id=prepared.message_id,
                negotiation_id=prepared.negotiation_id,
                buyer_id=prepared.buyer_id,
                queued_epoch=prepared.epoch,
                queued_activity=prepared.message_version,
                state="queued",
                created_at=old,
            )
        )
    with chat[0].begin() as db:
        assert usage.prune_results(db, now=now) == 0
        db.get(Turn, prepared.message_id).state = "replied"
    with chat[0].begin() as db:
        assert usage.prune_results(db, now=now) == 1


def test_parallel_workers_compete_for_one_concurrent_slot(chat, prepared):
    from concurrent.futures import ThreadPoolExecutor

    now = utcnow()

    def admit(_):
        try:
            with chat[0].begin() as db:
                budget.reserve(
                    db,
                    replace(prepared, message_id=uuid4()),
                    budget.Limits(max_concurrent=1),
                    timeout_seconds=8,
                    now=now,
                )
            return True
        except ModelUnavailable:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(admit, range(2))) == [False, True]


def test_global_minute_allowance_is_shared_across_buyers_and_stores(chat, prepared):
    now = utcnow()
    limits = budget.Limits(global_per_minute=1)
    with chat[0].begin() as db:
        budget.reserve(db, prepared, limits, timeout_seconds=8, now=now)
        budget.finish(db, prepared.message_id, "interpreted")
    other = replace(prepared, message_id=uuid4(), buyer_id=uuid4(), store_id=uuid4())
    with pytest.raises(ModelUnavailable, match="global_rate_limit"):
        with chat[0].begin() as db:
            budget.reserve(db, other, limits, timeout_seconds=8, now=now)
    with chat[0].begin() as db:
        _, admitted = budget.reserve(
            db, other, limits, timeout_seconds=8, now=now + timedelta(seconds=61)
        )
        assert admitted
        db.execute(delete(Invocation).where(Invocation.message_id == other.message_id))
