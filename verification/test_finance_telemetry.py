"""Finance workflow diagnostics preserve async behavior without exporting private facts."""

import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from api.infrastructure import telemetry
from api.modules.commerce import (
    finance_cases,
    payout_statement,
    receipt_reminders,
    release_orchestration,
)
from verification.test_telemetry import signals  # noqa: F401 - requested fixture

OPERATIONS = {
    "release.prepare",
    "release.observe",
    "release.dispatch",
    "finance.case.open",
    "finance.case.decide",
    "payout.statement",
    "receipt.remind",
}


def exported(runtime, spans, reader):
    runtime.traces.force_flush()
    finished = spans.get_finished_spans()
    metrics = reader.get_metrics_data()
    return finished, metrics


def test_actual_unavailable_finance_boundaries_emit_finite_private_attempt_metadata(
    request,
):
    runtime, spans, _, reader = request.getfixturevalue("signals")
    marker = "PRIVATE_FINANCE_BENEFICIARY_ACCOUNT_EVIDENCE_CANARY"
    now = datetime.now(UTC)

    class Missing:
        def get(self, *args, **kwargs):
            return None

        def scalar(self, *args, **kwargs):
            return None

    class Factory:
        @contextmanager
        def begin(self):
            yield Missing()

    # Exercise the actual decorated boundaries, not a synthetic financial action.
    # These paths cannot open a database connection or install a provider adapter.
    assert release_orchestration.prepare(Missing(), uuid4()) is None
    assert (
        receipt_reminders.record(
            Missing(),
            SimpleNamespace(
                event_type="commerce.receipt.remind_first",
                refs={"order_id": str(uuid4()), "handover_id": str(uuid4())},
            ),
            now=now,
        )
        is None
    )
    result = release_orchestration.Result(
        provider="synthetic",
        reference=marker,
        event_id=marker,
        outcome="pending",
        observed_at=now,
    )
    with pytest.raises(HTTPException):
        release_orchestration.observe(Missing(), uuid4(), result)
    assert (
        asyncio.run(release_orchestration.process_event(Factory(), uuid4()))
        == "irrelevant"
    )
    with pytest.raises(ValueError):
        finance_cases.open_case(Missing(), marker, uuid4(), marker)
    with pytest.raises(HTTPException):
        finance_cases.decide(
            Missing(),
            SimpleNamespace(id=uuid4()),
            uuid4(),
            finance_cases.Decision(
                client_id=uuid4(), expected_revision=0, action="acknowledge"
            ),
        )
    future = payout_statement.TrustedStatement(
        provider="synthetic",
        statement_id=marker,
        window_start=now,
        window_end=now + timedelta(hours=1),
        complete=True,
        operations=[],
    )
    with pytest.raises(ValueError):
        payout_statement.reconcile(Missing(), future, now=now)
    finished, metrics = exported(runtime, spans, reader)
    assert {span.name for span in finished} == OPERATIONS
    assert marker not in str([span.to_json() for span in finished]) + str(metrics)
    for resource in metrics.resource_metrics:
        for scope in resource.scope_metrics:
            for metric in scope.metrics:
                if metric.name not in {
                    "martsplaza.operations",
                    "martsplaza.operation.duration",
                }:
                    continue
                for point in metric.data.data_points:
                    assert set(point.attributes) <= {"operation", "outcome"}
                    assert point.attributes["operation"] in OPERATIONS
                    assert point.attributes["outcome"] in {"completed", "failed"}


def test_async_finance_span_measures_the_awaited_work_and_preserves_return_value(
    request,
):
    runtime, spans, _, reader = request.getfixturevalue("signals")
    private = {"beneficiary": "PRIVATE_ASYNC_RETURN_CANARY", "item": str(uuid4())}

    async def exercise():
        entered, finish = asyncio.Event(), asyncio.Event()

        @telemetry.observed_async("release.dispatch")
        async def attempt(payload):
            entered.set()
            await finish.wait()
            return payload

        task = asyncio.create_task(attempt(private))
        await entered.wait()
        runtime.traces.force_flush()
        assert not spans.get_finished_spans()
        finish.set()
        assert await task is private

    asyncio.run(exercise())
    finished, metrics = exported(runtime, spans, reader)
    assert len(finished) == 1 and finished[0].name == "release.dispatch"
    serialized = str([span.to_json() for span in finished]) + str(metrics)
    assert (
        private["beneficiary"] not in serialized and private["item"] not in serialized
    )
    assert "completed" in str(metrics)


def test_async_finance_failure_and_cancellation_propagate_without_payload_diagnostics(
    request,
):
    runtime, spans, _, reader = request.getfixturevalue("signals")
    marker = "PRIVATE_SDK_ERROR_RESPONSE_AND_TOKEN_CANARY"
    original = RuntimeError(marker)

    @telemetry.observed_async("release.dispatch")
    async def failed():
        await asyncio.sleep(0)
        raise original

    @telemetry.observed_async("release.dispatch")
    async def cancelled():
        await asyncio.sleep(0)
        raise asyncio.CancelledError(marker)

    with pytest.raises(RuntimeError) as raised:
        asyncio.run(failed())
    assert raised.value is original
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cancelled())
    finished, metrics = exported(runtime, spans, reader)
    assert len(finished) == 2 and all(
        span.name == "release.dispatch" for span in finished
    )
    assert all(not span.events for span in finished)
    assert marker not in str([span.to_json() for span in finished]) + str(metrics)
    for resource in metrics.resource_metrics:
        for scope in resource.scope_metrics:
            for metric in scope.metrics:
                if metric.name == "martsplaza.operations":
                    points = list(metric.data.data_points)
                    assert len(points) == 1
                    assert points[0].attributes == {
                        "operation": "release.dispatch",
                        "outcome": "failed",
                    }
                    assert points[0].value == 2
