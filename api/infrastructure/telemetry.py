"""Portable diagnostics. No business record or audit depends on successful export."""

import logging
import re
import threading
import time
from contextlib import contextmanager
from functools import wraps
from time import perf_counter
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

_runtime = None
_lock = threading.Lock()
_TRACEPARENT = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")
_OUTCOMES = frozenset(
    {
        "completed",
        "published",
        "pending",
        "dead",
        "missing",
        "not_due",
        "failed",
        "accepted",
        "queued",
        "uncertain",
        "suppressed",
        "busy",
        "scheduled",
        "superseded",
        "irrelevant",
        "error",
    }
)


def valid_parent(value):
    if not isinstance(value, str) or not _TRACEPARENT.fullmatch(value):
        return None
    context = TraceContextTextMapPropagator().extract({"traceparent": value})
    return (
        value if trace.get_current_span(context).get_span_context().is_valid else None
    )


def current_parent():
    headers = {}
    TraceContextTextMapPropagator().inject(headers)
    return valid_parent(headers.get("traceparent"))


def correlation():
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return {}
    return {
        "trace_id": format(context.trace_id, "032x"),
        "span_id": format(context.span_id, "016x"),
    }


class Runtime:
    def __init__(
        self, settings, *, span_exporter=None, log_exporter=None, metric_reader=None
    ):
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
            OTLPMetricExporter,
        )
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.sdk._logs import LoggerProvider
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.metrics.view import View
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import SpanLimits, TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

        resource = Resource(
            {
                "service.name": settings.OTEL_SERVICE_NAME,
                "service.instance.id": uuid4().hex,
                "service.version": settings.SERVICE_VERSION,
                "deployment.environment.name": settings.ENVIRONMENT,
            }
        )
        self.service = settings.OTEL_SERVICE_NAME
        self.environment = settings.ENVIRONMENT
        self.version = settings.SERVICE_VERSION
        # Headers are server-only. Never pass unrestricted environment resource attributes.
        headers = {}
        for item in settings.OTEL_EXPORTER_OTLP_HEADERS.get_secret_value().split(","):
            if item.strip():
                key, separator, value = item.partition("=")
                if not separator or not key.strip():
                    raise RuntimeError("Invalid telemetry header configuration")
                headers[key.strip()] = value.strip()
        options = dict(
            headers=headers,
            timeout=settings.OTEL_EXPORT_TIMEOUT_SECONDS,
            certificate_file=settings.OTEL_EXPORTER_OTLP_CERTIFICATE
            or settings.SERVICE_CA_FILE,
        )
        endpoint = settings.OTEL_EXPORTER_OTLP_ENDPOINT
        reader = metric_reader or PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=endpoint + "/v1/metrics", **options),
            export_interval_millis=settings.OTEL_METRIC_INTERVAL_SECONDS * 1000,
            export_timeout_millis=int(settings.OTEL_EXPORT_TIMEOUT_SECONDS * 1000),
        )
        self.metrics = MeterProvider(
            resource=resource,
            metric_readers=[reader],
            shutdown_on_exit=False,
            views=[
                View(
                    instrument_name="martsplaza.*",
                    attribute_keys={
                        "operation",
                        "lane",
                        "outcome",
                        "route",
                        "method",
                        "status_class",
                    },
                )
            ],
        )
        meter = self.metrics.get_meter("martsplaza.foundation", "1.0")
        self.count = meter.create_counter("martsplaza.operations", unit="{attempt}")
        self.duration = meter.create_histogram(
            "martsplaza.operation.duration", unit="s"
        )
        import os

        os.environ["OTEL_PYTHON_SDK_INTERNAL_METRICS_ENABLED"] = "true"
        self.traces = TracerProvider(
            resource=resource,
            sampler=ParentBased(TraceIdRatioBased(settings.OTEL_TRACE_SAMPLE_RATIO)),
            span_limits=SpanLimits(
                max_attributes=16, max_events=0, max_links=1, max_attribute_length=128
            ),
            shutdown_on_exit=False,
        )
        self.traces.add_span_processor(
            BatchSpanProcessor(
                span_exporter
                or OTLPSpanExporter(
                    endpoint=endpoint + "/v1/traces",
                    meter_provider=self.metrics,
                    **options,
                ),
                meter_provider=self.metrics,
                max_queue_size=settings.OTEL_EXPORT_QUEUE_SIZE,
                max_export_batch_size=min(64, settings.OTEL_EXPORT_QUEUE_SIZE),
                schedule_delay_millis=1000,
                export_timeout_millis=int(settings.OTEL_EXPORT_TIMEOUT_SECONDS * 1000),
            )
        )
        self.logs = LoggerProvider(resource=resource, shutdown_on_exit=False)
        self.logs.add_log_record_processor(
            BatchLogRecordProcessor(
                log_exporter
                or OTLPLogExporter(
                    endpoint=endpoint + "/v1/logs",
                    meter_provider=self.metrics,
                    **options,
                ),
                meter_provider=self.metrics,
                max_queue_size=settings.OTEL_EXPORT_QUEUE_SIZE,
                max_export_batch_size=min(64, settings.OTEL_EXPORT_QUEUE_SIZE),
                schedule_delay_millis=1000,
                export_timeout_millis=int(settings.OTEL_EXPORT_TIMEOUT_SECONDS * 1000),
            )
        )
        self.backlog = {}
        self.outbox_work = {}
        self.search_backlog = {}
        self.dialogue_usage = {}
        self.notification_work = {}
        self.notification_collection_ok = None
        self.notification_updated_at = None
        self.finance_work = {}
        self.finance_collection_ok = None
        self.finance_updated_at = None
        self.payluk_work = {}
        self.payluk_collection_ok = None
        self.payluk_updated_at = None

        from opentelemetry.metrics import Observation

        meter.create_observable_gauge(
            "martsplaza.outbox.records",
            unit="{record}",
            callbacks=[
                lambda options: [
                    Observation(value, {"outcome": key})
                    for key, value in self.backlog.items()
                    if key != "oldest_due_seconds"
                ]
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.outbox.oldest_due",
            unit="s",
            callbacks=[
                lambda options: (
                    [Observation(self.backlog["oldest_due_seconds"])]
                    if "oldest_due_seconds" in self.backlog
                    else []
                )
            ],
        )
        from api.infrastructure.jobs.routing import LANES

        meter.create_observable_gauge(
            "martsplaza.outbox.lane.records",
            unit="{record}",
            callbacks=[
                lambda options: [
                    Observation(data[state], {"lane": lane, "outcome": state})
                    for lane, data in self.outbox_work.get("lanes", {}).items()
                    if lane in LANES
                    for state in ("pending", "published", "dead")
                ]
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.outbox.lane.oldest_due",
            unit="s",
            callbacks=[
                lambda options: [
                    Observation(data["oldest_due_seconds"], {"lane": lane})
                    for lane, data in self.outbox_work.get("lanes", {}).items()
                    if lane in LANES
                ]
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.outbox.collection_ok",
            unit="1",
            callbacks=[
                lambda options: (
                    [Observation(int(self.outbox_work["collection_ok"]))]
                    if "collection_ok" in self.outbox_work
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.outbox.collection_interval",
            unit="s",
            callbacks=[
                lambda options: (
                    [Observation(settings.OTEL_METRIC_INTERVAL_SECONDS)]
                    if "collection_ok" in self.outbox_work
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.outbox.last_success",
            unit="s",
            callbacks=[
                lambda options: (
                    [Observation(self.outbox_work["updated_at"])]
                    if "updated_at" in self.outbox_work
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.outbox.collection_age",
            unit="s",
            callbacks=[
                lambda options: (
                    [Observation(max(0, time.time() - self.outbox_work["updated_at"]))]
                    if "updated_at" in self.outbox_work
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.search.pending",
            unit="{record}",
            callbacks=[
                lambda options: [Observation(self.search_backlog.get("pending", 0))]
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.search.oldest_pending",
            unit="s",
            callbacks=[
                lambda options: [Observation(self.search_backlog.get("oldest", 0))]
            ],
        )
        for key, unit in (
            ("daily_budget_ratio", "1"),
            ("daily_calls_ratio", "1"),
            ("reserved_microusd", "{microusd}"),
            ("estimated_reported_microusd", "{microusd}"),
            ("usage_unknown_calls", "{call}"),
            ("active_calls", "{call}"),
            ("expired_calls", "{call}"),
            ("queued_turns", "{turn}"),
            ("oldest_queued_seconds", "s"),
            ("circuit_open", "1"),
        ):
            meter.create_observable_gauge(
                "martsplaza.pricepal." + key,
                unit=unit,
                callbacks=[
                    lambda options, field=key: (
                        [Observation(self.dialogue_usage[field])]
                        if field in self.dialogue_usage
                        else []
                    )
                ],
            )
        from api.infrastructure.finance_monitoring import BUCKETS

        for metric, unit, offset in (
            ("martsplaza.finance.work.records", "{record}", 0),
            ("martsplaza.finance.oldest", "s", 1),
        ):
            meter.create_observable_gauge(
                metric,
                unit=unit,
                callbacks=[
                    lambda options, value_index=offset: [
                        Observation(
                            self.finance_work[key][value_index],
                            {"operation": key[0], "outcome": key[1]},
                        )
                        for key in BUCKETS
                        if key in self.finance_work
                    ]
                ],
            )
        meter.create_observable_gauge(
            "martsplaza.finance.collection_up",
            unit="",
            callbacks=[
                lambda options: (
                    [Observation(int(self.finance_collection_ok))]
                    if self.finance_collection_ok is not None
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.finance.collection_age",
            unit="s",
            callbacks=[
                lambda options: (
                    [Observation(max(0, perf_counter() - self.finance_updated_at))]
                    if self.finance_updated_at is not None
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.finance.collection_interval",
            unit="s",
            callbacks=[
                lambda options, interval=settings.OTEL_METRIC_INTERVAL_SECONDS: [
                    Observation(interval)
                ]
            ],
        )
        from api.infrastructure.notification_monitoring import (
            BUCKETS as NOTIFICATION_BUCKETS,
        )

        for name, unit, index in [
            ("martsplaza.notifications.work.records", "{record}", 0),
            ("martsplaza.notifications.oldest", "s", 1),
        ]:
            meter.create_observable_gauge(
                name,
                unit=unit,
                callbacks=[
                    lambda options, index=index: [
                        Observation(
                            self.notification_work[key][index],
                            {"operation": key[0], "outcome": key[1]},
                        )
                        for key in NOTIFICATION_BUCKETS
                        if key in self.notification_work
                    ]
                ],
            )
        meter.create_observable_gauge(
            "martsplaza.notifications.collection_up",
            callbacks=[
                lambda options: (
                    [Observation(int(self.notification_collection_ok))]
                    if self.notification_collection_ok is not None
                    else []
                )
            ],
        )
        meter.create_observable_gauge(
            "martsplaza.notifications.collection_age",
            unit="s",
            callbacks=[
                lambda options: (
                    [Observation(max(0, perf_counter() - self.notification_updated_at))]
                    if self.notification_updated_at is not None
                    else []
                )
            ],
        )
        from api.infrastructure.payluk_monitoring import BUCKETS as PAYLUK_BUCKETS
        for name, unit, index in [("records", "{record}", 0), ("oldest", "s", 1)]:
            meter.create_observable_gauge(
                "martsplaza.payluk." + name, unit=unit,
                callbacks=[lambda options, offset=index: [
                    Observation(self.payluk_work[key][offset], {"operation": key[0], "outcome": key[1]})
                    for key in PAYLUK_BUCKETS if key in self.payluk_work
                ]],
            )
        meter.create_observable_gauge("martsplaza.payluk.collection_up", callbacks=[
            lambda options: [Observation(int(self.payluk_collection_ok))] if self.payluk_collection_ok is not None else []
        ])
        meter.create_observable_gauge("martsplaza.payluk.collection_age", unit="s", callbacks=[
            lambda options: [Observation(max(0, perf_counter() - self.payluk_updated_at))] if self.payluk_updated_at is not None else []
        ])
        meter.create_observable_gauge("martsplaza.payluk.collection_interval", unit="s", callbacks=[
            lambda options: [Observation(settings.OTEL_METRIC_INTERVAL_SECONDS)]
        ])
        self.tracer = self.traces.get_tracer("martsplaza.foundation", "1.0")
        self.logger = self.logs.get_logger("martsplaza.diagnostics", "1.0")

    def shutdown(self):
        self.logs.shutdown()
        self.traces.shutdown()
        self.metrics.shutdown(timeout_millis=3000)


def configure(settings):
    global _runtime
    if not settings.TELEMETRY_ENABLED:
        return None
    with _lock:
        if _runtime is None:
            _runtime = Runtime(settings)
    return _runtime


def shutdown():
    global _runtime
    runtime, _runtime = _runtime, None
    if runtime:
        runtime.shutdown()


@contextmanager
def span(operation, *, parent=None, kind=SpanKind.INTERNAL):
    runtime = _runtime
    if runtime is None:
        yield None
        return
    # Only our finite vocabulary is permitted, never user text / handler names.
    if operation not in {
        "http.request",
        "outbox.publish",
        "work.consume",
        "catalog.write",
        "catalog.stock",
        "catalog.quote",
        "shipping.categories",
        "shipping.prepare",
        "shipping.checkout_rates",
        "shipping.order_booking",
        "shipping.book",
        "shipping.refresh",
        "shipping.track",
        "merchant.workspace.catalog",
        "merchant.workspace.operations",
        "conversation.write",
        "conversation.control",
        "negotiation.evaluate",
        "offer.issue",
        "offer.summary",
        "offer.accept",
        "cart.write",
        "checkout.review",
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
        "cancellation.request",
        "cancellation.end_wait",
        "cancellation.expire",
        "dispute.open",
        "dispute.statement",
        "dispute.evidence.upload",
        "dispute.evidence.read",
        "dispute.resolution.propose",
        "dispute.resolution.accept",
        "dispute.human.decide",
        "dispute.human.request_review",
        "dispute.human.review",
        "dispute.human.deadline",
        "return.action",
        "return.delivery",
        "return.deadline",
        "dispute.escalate",
        "dispute.expire",
        "retention.propose",
        "retention.accept",
        "receipt.review",
        "receipt.remind",
        "notifications.collect",
        "notifications.email",
        "notifications.push",
        "payout.eligibility",
        "buyer_wallet.funding",
        "payout.reserve",
        "payout.claim",
        "payout.observe",
        "payout.dispatch",
        "release.assess",
        "release.book",
        "release.prepare",
        "release.observe",
        "release.dispatch",
        "finance.case.open",
        "finance.case.decide",
        "payout.statement",
        "finance.collect",
        "payluk.verify",
        "payluk.session",
        "payluk.escrow",
        "payluk.capture",
        "payluk.collect",
        "commerce.promotion.write",
        "fulfilment.write",
        "dialogue.model",
        "dialogue.write",
        "dialogue.interpret",
        "dialogue.turn",
        "search.project",
        "media.transform",
    }:
        raise ValueError("Unknown telemetry operation")
    context = None
    if valid_parent(parent):
        context = TraceContextTextMapPropagator().extract({"traceparent": parent})
    with runtime.tracer.start_as_current_span(
        operation,
        context=context,
        kind=kind,
        record_exception=False,
        set_status_on_exception=False,
    ) as active:
        try:
            yield active
        except Exception:
            active.set_status(Status(StatusCode.ERROR))
            raise


def observe(operation, outcome, seconds, **labels):
    runtime = _runtime
    if runtime is None:
        return
    # Call sites supply route templates, not paths. Other arbitrary labels are dropped.
    if operation not in {
        "http.request",
        "outbox.publish",
        "work.consume",
        "catalog.write",
        "catalog.stock",
        "catalog.quote",
        "shipping.categories",
        "shipping.prepare",
        "shipping.checkout_rates",
        "shipping.order_booking",
        "shipping.book",
        "shipping.refresh",
        "shipping.track",
        "merchant.workspace.catalog",
        "merchant.workspace.operations",
        "conversation.write",
        "conversation.control",
        "negotiation.evaluate",
        "offer.issue",
        "offer.summary",
        "offer.accept",
        "cart.write",
        "checkout.review",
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
        "cancellation.request",
        "cancellation.end_wait",
        "cancellation.expire",
        "dispute.open",
        "dispute.statement",
        "dispute.evidence.upload",
        "dispute.evidence.read",
        "dispute.resolution.propose",
        "dispute.resolution.accept",
        "dispute.human.decide",
        "dispute.human.request_review",
        "dispute.human.review",
        "dispute.human.deadline",
        "return.action",
        "return.delivery",
        "return.deadline",
        "dispute.escalate",
        "dispute.expire",
        "retention.propose",
        "retention.accept",
        "receipt.review",
        "receipt.remind",
        "notifications.collect",
        "notifications.email",
        "notifications.push",
        "payout.eligibility",
        "buyer_wallet.funding",
        "payout.reserve",
        "payout.claim",
        "payout.observe",
        "payout.dispatch",
        "release.assess",
        "release.book",
        "release.prepare",
        "release.observe",
        "release.dispatch",
        "finance.case.open",
        "finance.case.decide",
        "payout.statement",
        "finance.collect",
        "payluk.verify",
        "payluk.session",
        "payluk.escrow",
        "payluk.capture",
        "payluk.collect",
        "commerce.promotion.write",
        "fulfilment.write",
        "dialogue.model",
        "dialogue.write",
        "dialogue.interpret",
        "dialogue.turn",
        "search.project",
        "media.transform",
    }:
        return
    attrs = {
        "operation": operation,
        "outcome": outcome if outcome in _OUTCOMES else "failed",
    }
    attrs.update(
        {k: v for k, v in labels.items() if k in {"route", "method", "status_class"}}
    )
    runtime.count.add(1, attrs)
    runtime.duration.record(max(0, seconds), attrs)


def observed_async(operation):
    """Measure an awaited workflow without exporting arguments or return values."""

    def decorate(function):
        @wraps(function)
        async def run(*args, **kwargs):
            started = perf_counter()
            outcome = "failed"
            try:
                with span(operation):
                    result = await function(*args, **kwargs)
                outcome = "completed"
                return result
            finally:
                observe(operation, outcome, perf_counter() - started)

        return run

    return decorate


def diagnostic(event, **fields):
    logging.getLogger("martsplaza.diagnostics").info(
        event, extra={"event": event, **fields}
    )


def traced_publish(function):
    @wraps(function)
    def wrapped(self, event):
        started = perf_counter()
        outcome = "failed"
        with span(
            "outbox.publish",
            parent=getattr(event, "traceparent", None),
            kind=SpanKind.PRODUCER,
        ):
            try:
                result = function(self, event)
                outcome = "published"
                return result
            finally:
                observe("outbox.publish", outcome, perf_counter() - started)
                diagnostic("outbox.attempt", outcome=outcome, event_id=str(event.id))

    return wrapped
