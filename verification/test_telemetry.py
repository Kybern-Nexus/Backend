"""Real SDK collection with in-memory exporters; no external destination."""

import asyncio
import logging
from threading import Event
from time import monotonic

import pytest
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from api.infrastructure import telemetry
from api.infrastructure.diagnostics import DiagnosticMiddleware, SafeOTLPHandler
from api.infrastructure.settings import Settings


def config(**kwargs):
    return Settings(
        _env_file=None,
        DB_HOST="localhost",
        DB_USER="test",
        DB_PASSWORD="synthetic",
        DB_NAME="backend_verify",
        SECRET_KEY="synthetic-test-signing-key-only-12345",
        OTEL_TRACE_SAMPLE_RATIO=1,
        OTEL_EXPORT_QUEUE_SIZE=16,
        **kwargs,
    )


@pytest.fixture
def signals(monkeypatch):
    spans = InMemorySpanExporter()
    logs = InMemoryLogRecordExporter()
    metrics = InMemoryMetricReader()
    runtime = telemetry.Runtime(
        config(), span_exporter=spans, log_exporter=logs, metric_reader=metrics
    )
    monkeypatch.setattr(telemetry, "_runtime", runtime)
    handler = SafeOTLPHandler()
    logger = logging.getLogger("martsplaza.diagnostics")
    previous_propagate = logger.propagate
    logger.propagate = False
    previous_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        yield runtime, spans, logs, metrics
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate
        runtime.shutdown()


def test_private_canaries_absent_from_all_three_signals(signals):
    runtime, spans, logs, metrics = signals
    marker = "PRIVATE_CANARY_987"

    async def endpoint(scope, receive, send):
        scope["route"] = type("Route", (), {"path": "/items/{item_id}"})()
        raise ValueError(marker)

    with pytest.raises(ValueError):
        asyncio.run(
            DiagnosticMiddleware(endpoint)(
                {
                    "type": "http",
                    "method": "GET",
                    "path": marker,
                    "query_string": marker.encode(),
                    "headers": [(b"cookie", marker.encode())],
                },
                None,
                None,
            )
        )
    runtime.traces.force_flush()
    runtime.logs.force_flush()
    assert len(spans.get_finished_spans()) == 1
    span = spans.get_finished_spans()[0]
    assert span.name == "http.request"
    assert span.events == ()
    assert marker not in str(span.to_json())
    exported = logs.get_finished_logs()
    assert len(exported) == 1
    record = exported[0].log_record
    assert record.trace_id == span.context.trace_id
    assert record.body == "http.failed"
    assert marker not in str(record.attributes)
    assert marker not in str(metrics.get_metrics_data())


def test_metric_dimensions_remain_bounded_for_many_unique_ids(signals):
    _, _, _, reader = signals
    for number in range(200):
        telemetry.observe(
            "work.consume", "completed", 0.01, user_id=str(number), order_id=str(number)
        )
    metrics = [
        m
        for scope in reader.get_metrics_data().resource_metrics[0].scope_metrics
        for m in scope.metrics
        if m.name in {"martsplaza.operations", "martsplaza.operation.duration"}
    ]
    assert {m.name for m in metrics} == {
        "martsplaza.operations",
        "martsplaza.operation.duration",
    }
    for metric in metrics:
        assert len(metric.data.data_points) == 1
        assert dict(metric.data.data_points[0].attributes) == {
            "operation": "work.consume",
            "outcome": "completed",
        }


def test_only_valid_traceparent_is_retained(signals):
    with telemetry.span("http.request"):
        parent = telemetry.current_parent()
    assert telemetry.valid_parent(parent) == parent
    for value in [
        None,
        "secret",
        "00-" + "0" * 32 + "-" + "0" * 16 + "-01",
        parent + ",baggage=secret",
    ]:
        assert telemetry.valid_parent(value) is None
    with telemetry.span("work.consume", parent=parent):
        assert telemetry.current_parent().split("-")[1] == parent.split("-")[1]


def test_export_outage_is_bounded_and_does_not_block_commands(monkeypatch):
    entered, release = Event(), Event()

    class Unavailable(SpanExporter):
        def export(self, spans):
            entered.set()
            release.wait(3)
            return SpanExportResult.FAILURE

    exporter = Unavailable()
    runtime = telemetry.Runtime(
        config(),
        span_exporter=exporter,
        log_exporter=InMemoryLogRecordExporter(),
        metric_reader=InMemoryMetricReader(),
    )
    monkeypatch.setattr(telemetry, "_runtime", runtime)
    started = monotonic()
    try:
        for _ in range(1000):
            with telemetry.span("http.request"):
                pass
        assert monotonic() - started < 1
        assert entered.wait(2)
        # SDK queue is intentionally bounded; overflow drops diagnostics.
        processor = runtime.traces._active_span_processor._span_processors[0]
        assert len(processor._batch_processor._queue) <= 16
    finally:
        release.set()
        runtime.shutdown()


def test_production_requires_secure_export_endpoint():
    with pytest.raises(ValueError):
        config(
            TELEMETRY_ENABLED=True,
            ENVIRONMENT="production",
            DB_SSLMODE="verify-full",
            REDIS_TLS=True,
            FRONTEND_URL="https://example.test",
            CORS_ORIGINS=["https://example.test"],
        )
    assert config().public_browser_config().keys() == {
        "frontend_url",
        "google_client_id",
    }


def test_replica_metrics_have_distinct_infrastructure_identity(signals, monkeypatch):
    first, _, _, first_reader = signals
    second_reader = InMemoryMetricReader()
    second = telemetry.Runtime(
        config(),
        span_exporter=InMemorySpanExporter(),
        log_exporter=InMemoryLogRecordExporter(),
        metric_reader=second_reader,
    )
    try:
        telemetry.observe("work.consume", "completed", 0.01)
        monkeypatch.setattr(telemetry, "_runtime", second)
        telemetry.observe("work.consume", "completed", 0.01)
        one = first_reader.get_metrics_data().resource_metrics[0].resource.attributes
        two = second_reader.get_metrics_data().resource_metrics[0].resource.attributes
        assert one["service.name"] == two["service.name"]
        assert one["service.instance.id"] != two["service.instance.id"]
        assert (
            first.traces.resource.attributes["service.instance.id"]
            == one["service.instance.id"]
        )
    finally:
        second.shutdown()


def test_catalog_operations_have_bounded_private_signals(signals):
    from api.modules.catalog.observability import observed

    runtime, spans, _, reader = signals
    marker = "PRIVATE_CATALOG_CANARY"

    @observed("catalog.stock")
    def attempt(fail=False):
        if fail:
            raise ValueError(marker)
        return marker

    assert attempt() == marker
    with pytest.raises(ValueError):
        attempt(True)
    runtime.traces.force_flush()
    exported = spans.get_finished_spans()
    assert len(exported) == 2 and all(s.name == "catalog.stock" for s in exported)
    assert marker not in str([s.to_json() for s in exported])
    metrics = str(reader.get_metrics_data())
    assert marker not in metrics and "completed" in metrics and "failed" in metrics


def test_offer_operations_are_allowed_with_telemetry_enabled(signals):
    runtime, spans, _, reader = signals
    for operation in ("offer.issue", "offer.summary", "offer.accept"):
        with telemetry.span(operation):
            pass
        telemetry.observe(operation, "completed", 0.001)
    runtime.traces.force_flush()
    assert {s.name for s in spans.get_finished_spans()} == {
        "offer.issue",
        "offer.summary",
        "offer.accept",
    }
    metrics = str(reader.get_metrics_data())
    assert all(
        name in metrics for name in ("offer.issue", "offer.summary", "offer.accept")
    )


def test_dialogue_operations_use_finite_signals_without_model_context(signals):
    import asyncio

    from api.modules.dialogue.adapter import interpret
    from api.modules.dialogue.contracts import Context, Interpretation

    runtime, spans, _, reader = signals
    marker = "synthetic-private-chat-do-not-export"

    class Synthetic:
        async def interpret(self, context):
            return Interpretation(intent="other")

    context = Context(
        store_name="Synthetic",
        product_name="Rice",
        variant_name="Standard",
        quantity="1",
        unit_name="kg",
        latest_buyer_text=marker,
    )
    asyncio.run(interpret(Synthetic(), context))
    with telemetry.span("dialogue.interpret"):
        pass
    with telemetry.span("dialogue.turn"):
        pass
    telemetry.observe("dialogue.interpret", "pending", 0.001)
    runtime.traces.force_flush()
    finished = spans.get_finished_spans()
    assert {s.name for s in finished} == {
        "dialogue.model",
        "dialogue.interpret",
        "dialogue.turn",
    }
    assert marker not in str([(s.attributes, s.events) for s in finished])
    metrics = str(reader.get_metrics_data())
    assert "dialogue.model" in metrics and "dialogue.interpret" in metrics
    assert marker not in metrics


def test_pricepal_usage_metrics_are_aggregate_and_have_no_identity_dimensions(signals):
    runtime, _, _, reader = signals
    runtime.dialogue_usage = {
        "daily_budget_ratio": 0.8,
        "daily_calls_ratio": 0.5,
        "reserved_microusd": 800000,
        "estimated_reported_microusd": 123,
        "usage_unknown_calls": 1,
        "active_calls": 2,
        "expired_calls": 0,
        "queued_turns": 3,
        "oldest_queued_seconds": 70,
        "circuit_open": 1,
        "buyer_id": "PRIVATE_CANARY",
    }
    metrics = [
        metric
        for resource in reader.get_metrics_data().resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
        if metric.name.startswith("martsplaza.pricepal.")
    ]
    assert len(metrics) == 10
    for metric in metrics:
        assert all(not point.attributes for point in metric.data.data_points)
    assert "PRIVATE_CANARY" not in str(metrics)


def test_checkout_and_promotion_operations_work_with_real_sdk_and_do_not_export_payloads(
    signals,
):
    from api.modules.catalog.observability import observed

    runtime, spans, _, reader = signals
    operations = [
        "commerce.promotion.write",
        "checkout.submit",
        "checkout.cancel_unpaid",
        "checkout.order_validate",
        "checkout.retention",
        "stock.reservation",
        "payment.coordinate",
        "ledger.record",
        "ledger.transfer",
        "ledger.reconcile",
        "fulfilment.record",
        "fulfilment.advance",
        "fulfilment.lifecycle",
        "receipt.confirm",
        "receipt.review",
        "payout.eligibility",
        "payout.reserve",
        "payout.claim",
        "payout.observe",
        "payout.dispatch",
        "release.assess",
        "release.book",
    ]
    marker = "PRIVATE_UNPAID_ORDER_ADDRESS_CANARY"
    for operation in operations:

        @observed(operation)
        def attempt():
            return {"address": marker, "financial_terms": marker}

        assert attempt()["address"] == marker
        # Exercise each allowed name without overflowing the intentionally tiny
        # exporter queue; queue saturation has its own bounded-recovery tests.
        runtime.traces.force_flush()
    runtime.traces.force_flush()
    assert {span.name for span in spans.get_finished_spans()} == set(operations)
    exported = str([span.to_json() for span in spans.get_finished_spans()])
    metrics = str(reader.get_metrics_data())
    assert marker not in exported + metrics
    assert all(operation in metrics for operation in operations)


@pytest.mark.parametrize(
    "operation", ["merchant.workspace.catalog", "merchant.workspace.operations"]
)
def test_merchant_workspace_signals_are_allowed_and_private(signals, operation):
    runtime, spans, _, reader = signals
    from api.modules.catalog.observability import observed

    @observed(operation)
    def read():
        return {"name": "PRIVATE_WORKSPACE_CANARY", "amount": "991234"}

    assert read()["amount"] == "991234"
    runtime.traces.force_flush()
    assert spans.get_finished_spans()[-1].name == operation
    assert "PRIVATE_WORKSPACE_CANARY" not in str(reader.get_metrics_data())
    assert "991234" not in str([s.to_json() for s in spans.get_finished_spans()])


def test_notification_metrics_keep_truthful_outcomes_and_drop_recipient_data(signals):
    _, _, _, reader = signals
    for outcome in ("accepted", "uncertain", "suppressed", "queued"):
        telemetry.observe(
            "notifications.email",
            outcome,
            0.01,
            recipient="private@example.test",
            endpoint="https://private.test/token",
        )
    points = [
        point
        for scope in reader.get_metrics_data().resource_metrics[0].scope_metrics
        for metric in scope.metrics
        if metric.name == "martsplaza.operations"
        for point in metric.data.data_points
    ]
    assert {point.attributes["outcome"] for point in points} == {
        "accepted",
        "uncertain",
        "suppressed",
        "queued",
    }
    assert all(set(point.attributes) == {"operation", "outcome"} for point in points)


def test_lane_outbox_metrics_have_bounded_labels_and_report_stale_collection(signals):
    import time

    runtime, _, _, reader = signals
    initial = reader.get_metrics_data()
    initial_metrics = [
        m for r in initial.resource_metrics for s in r.scope_metrics for m in s.metrics
    ]
    assert not any(
        m.name.startswith("martsplaza.outbox.lane.") for m in initial_metrics
    )
    data = {"pending": 7, "published": 2, "dead": 1, "oldest_due_seconds": 30}
    runtime.outbox_work = {
        "lanes": {"critical": data, "PRIVATE_CANARY": data},
        "collection_ok": False,
        "updated_at": time.time() - 60,
    }
    metrics = {
        m.name: m
        for r in reader.get_metrics_data().resource_metrics
        for s in r.scope_metrics
        for m in s.metrics
        if m.name.startswith("martsplaza.outbox.")
    }
    records = metrics["martsplaza.outbox.lane.records"].data.data_points
    assert {tuple(sorted(point.attributes.items())) for point in records} == {
        (("lane", "critical"), ("outcome", state))
        for state in ["pending", "published", "dead"]
    }
    assert sorted(point.value for point in records) == [1, 2, 7]
    assert metrics["martsplaza.outbox.collection_ok"].data.data_points[0].value == 0
    assert metrics["martsplaza.outbox.collection_age"].data.data_points[0].value >= 60
    assert (
        metrics["martsplaza.outbox.last_success"].data.data_points[0].value
        <= time.time() - 59
    )
    assert "PRIVATE_CANARY" not in str(metrics)


@pytest.mark.parametrize(
    "operation",
    [
        "shipping.categories",
        "shipping.prepare",
        "shipping.checkout_rates",
        "shipping.order_booking",
        "shipping.book",
        "shipping.refresh",
        "shipping.track",
    ],
)
def test_shipping_workflows_export_bounded_signals_without_arguments(
    signals, operation
):
    runtime, spans, _, reader = signals
    marker = "PRIVATE_SHIPPING_CONTACT_AND_KEY"

    @telemetry.observed_async(operation)
    async def workflow(private_argument):
        return private_argument

    assert asyncio.run(workflow(marker)) == marker
    runtime.traces.force_flush()
    exported = spans.get_finished_spans()
    assert len(exported) == 1 and exported[0].name == operation
    assert marker not in exported[0].to_json()
    metrics = [
        m
        for scope in reader.get_metrics_data().resource_metrics[0].scope_metrics
        for m in scope.metrics
        if m.name == "martsplaza.operations"
    ]
    assert len(metrics) == 1
    assert dict(metrics[0].data.data_points[0].attributes) == {
        "operation": operation,
        "outcome": "completed",
    }
