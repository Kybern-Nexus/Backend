"""Read-only financial health uses actual state, finite labels and bounded queries."""

# Shared fixture dependencies are registered for the marked isolated DB cases.
# ruff: noqa: F401
import asyncio
from contextlib import contextmanager
from datetime import timedelta
from time import perf_counter
from types import SimpleNamespace
from uuid import UUID

import pytest
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import event, select

from api.infrastructure import finance_monitoring as monitoring
from api.infrastructure import telemetry
from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline
from api.modules.commerce import (
    finance_cases,
    payout_dispatch,
    receipt_reminders,
    receipts,
)
from api.modules.commerce.execution_models import PayoutDispatch
from api.modules.commerce.orchestration_models import ReleaseIntent
from verification.test_commerce_ledger import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    prepared,
    scenario,
    work,
)
from verification.test_payouts import (
    available_scope,
    eligible_scope,
    payout_scope,
    reserve,
)
from verification.test_receipt_confirmation import received
from verification.test_release_orchestration import (
    FakeAdapter,
    consume,
    process,
    release_work,
)
from verification.test_telemetry import config, signals


def finance_points(reader):
    data = reader.get_metrics_data()
    return {
        metric.name: list(metric.data.data_points)
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
        if metric.name.startswith("martsplaza.finance.")
    }


@pytest.mark.parametrize("interval", [15, 300])
def test_configured_collection_interval_is_an_unlabeled_exported_value(interval):
    reader = InMemoryMetricReader()
    runtime = telemetry.Runtime(
        config(OTEL_METRIC_INTERVAL_SECONDS=interval),
        span_exporter=InMemorySpanExporter(),
        log_exporter=InMemoryLogRecordExporter(),
        metric_reader=reader,
    )
    try:
        points = finance_points(reader)["martsplaza.finance.collection_interval"]
        assert len(points) == 1 and points[0].value == interval
        assert not points[0].attributes
    finally:
        runtime.shutdown()


def test_exporter_uses_only_closed_buckets_and_no_private_dimensions(request):
    runtime, _, _, reader = request.getfixturevalue("signals")
    private = "PRIVATE_ACCOUNT_PROVIDER_REFERENCE_CANARY"
    runtime.finance_work = {key: (2, 30.0) for key in monitoring.BUCKETS}
    runtime.finance_work[(private, private)] = (999, 999.0)
    runtime.finance_collection_ok = True
    runtime.finance_updated_at = perf_counter()
    points = finance_points(reader)
    for name in ["martsplaza.finance.work.records", "martsplaza.finance.oldest"]:
        assert len(points[name]) == len(monitoring.BUCKETS)
        assert {
            (point.attributes["operation"], point.attributes["outcome"])
            for point in points[name]
        } == set(monitoring.BUCKETS)
        assert all(
            set(point.attributes) == {"operation", "outcome"} for point in points[name]
        )
    assert points["martsplaza.finance.collection_up"][0].value == 1
    assert points["martsplaza.finance.collection_age"][0].value >= 0
    assert private not in str(points)


def test_database_failure_clears_stale_work_without_exporting_exception_payload(
    request,
):
    runtime, spans, _, reader = request.getfixturevalue("signals")
    private = "PRIVATE_SQL_BODY_BENEFICIARY_CANARY"
    runtime.finance_work = {key: (7, 60.0) for key in monitoring.BUCKETS}
    prior = perf_counter() - 100
    runtime.finance_updated_at = prior
    runtime.finance_collection_ok = True

    class Broken:
        def begin(self):
            raise RuntimeError(private)

    assert monitoring.refresh(Broken(), runtime, timeout_ms=500) is False
    assert runtime.finance_work == {} and runtime.finance_collection_ok is False
    assert runtime.finance_updated_at == prior
    runtime.traces.force_flush()
    points = finance_points(reader)
    assert points["martsplaza.finance.collection_up"][0].value == 0
    assert points["martsplaza.finance.collection_age"][0].value >= 100
    assert not points.get("martsplaza.finance.work.records")
    assert private not in str(points) + str(
        [span.to_json() for span in spans.get_finished_spans()]
    )


def test_collection_uses_an_isolated_read_only_transaction_and_bounded_timeout(
    request, monkeypatch
):
    runtime, _, _, _ = request.getfixturevalue("signals")
    commands = []

    class Database:
        def execute(self, statement, params=None):
            commands.append((str(statement), params))

    class Factory:
        @contextmanager
        def begin(self):
            yield Database()

    expected = {key: (0, 0.0) for key in monitoring.BUCKETS}
    monkeypatch.setattr(monitoring, "snapshot", lambda db, *, now=None: expected)
    assert monitoring.refresh(Factory(), runtime, timeout_ms=750)
    assert commands == [
        ("SET TRANSACTION READ ONLY", None),
        ("SELECT set_config('statement_timeout', :timeout, true)", {"timeout": "750"}),
    ]
    assert runtime.finance_work == expected and runtime.finance_collection_ok is True
    assert runtime.finance_updated_at is not None
    for invalid in [True, 0, 49, 10001]:
        with pytest.raises(ValueError):
            monitoring.refresh(Factory(), runtime, timeout_ms=invalid)
    assert len(commands) == 2


@pytest.mark.integration
def test_real_payout_waiting_and_held_review_are_aggregated_without_reading_identities(
    request,
):
    scope = request.getfixturevalue("eligible_scope")
    at = scope.now + timedelta(seconds=10)
    result = reserve(scope)
    with scope.ctx[0]() as db:
        engine = db.bind
    statements = []

    def record_sql(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", record_sql)
    try:
        with scope.ctx[0]() as db:
            snapshot = monitoring.snapshot(db, now=at)
    finally:
        event.remove(engine, "before_cursor_execute", record_sql)
    assert len(statements) == 5 and set(snapshot) == set(monitoring.BUCKETS)
    assert snapshot[("payout", "queued")][0] == 1
    assert snapshot[("payout", "queued")][1] >= 10
    with scope.ctx[0]() as db:
        ident = db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "commerce.payout.execute",
                OutboxEvent.refs["payout_id"].astext == result["id"],
            )
        )
    assert (
        jobs.consume(
            scope.ctx[0],
            ident,
            {kind: payout_dispatch.accept_event for kind in payout_dispatch.EVENTS},
            now=at,
        )
        == "completed"
    )
    assert (
        asyncio.run(
            payout_dispatch.process_event(scope.ctx[0], ident, adapters={}, now=at)
        )
        == "waiting_provider"
    )
    with scope.ctx[0].begin() as db:
        finance_cases.open_case(
            db,
            "payout",
            UUID(result["id"]),
            "synthetic_monitoring",
            financial_hold=True,
            now=at,
        )
    with scope.ctx[0]() as db:
        snapshot = monitoring.snapshot(db, now=at + timedelta(seconds=20))
    assert snapshot[("payout", "queued")][0] == 0
    assert snapshot[("payout", "waiting_provider")][0] == 1
    assert snapshot[("payout", "uncertain")][0] == 0
    assert snapshot[("review", "financial_hold")] == (1, 20.0)
    assert snapshot[("review", "needs_review")] == (1, 20.0)


@pytest.mark.integration
def test_real_release_worker_loss_exposes_uncertainty_and_expired_lease_age(request):
    context = request.getfixturevalue("release_work")
    consume(context.scope, context.event)

    class Crash(FakeAdapter):
        async def submit(self, submission):
            self.submits += 1
            raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        process(context, Crash(context))
    with context.scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, context.ident)
        at = row.lease_until + timedelta(seconds=7)
        snapshot = monitoring.snapshot(db, now=at)
    assert snapshot[("release", "uncertain")][0] == 1
    assert snapshot[("release", "expired_lease")] == (1, 7.0)
    assert snapshot[("release", "queued")][0] == 0


@pytest.mark.integration
def test_due_review_excludes_completed_work_and_reports_deferred_reminders_separately(
    request,
):
    scope = request.getfixturevalue("received")
    with scope.ctx[0].begin() as db:
        receipt_reminders.record(
            db,
            SimpleNamespace(
                event_type="commerce.receipt.remind_first",
                refs={"order_id": str(scope.ident), "handover_id": str(scope.proof_id)},
            ),
            now=scope.handed_at + timedelta(hours=25),
        )
    at = scope.handed_at + timedelta(days=3, seconds=1)
    with scope.ctx[0]() as db:
        snapshot = monitoring.snapshot(db, now=at)
        deadline = db.scalar(
            select(PersistedDeadline).where(
                PersistedDeadline.event_type == "commerce.release.review",
                PersistedDeadline.refs["order_id"].astext == str(scope.ident),
            )
        )
        ident = deadline.event_id
    assert snapshot[("receipt", "due_review")] == (1, 1.0)
    assert snapshot[("receipt", "awaiting_notifications")][0] == 1
    jobs.promote_deadlines(scope.ctx[0], now=at)
    assert (
        jobs.consume(
            scope.ctx[0],
            ident,
            {
                "commerce.release.review": lambda db, event: receipts.review_deadline(
                    db, event, now=at
                )
            },
            now=at,
        )
        == "completed"
    )
    with scope.ctx[0]() as db:
        snapshot = monitoring.snapshot(db, now=at)
    assert snapshot[("receipt", "due_review")] == (0, 0.0)
    assert snapshot[("receipt", "awaiting_notifications")][0] == 1
