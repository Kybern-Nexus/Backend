"""Allowlisted diagnostics: never serialize arbitrary messages or exception values."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from opentelemetry.trace import SpanKind, Status, StatusCode

from api.infrastructure import telemetry

request_id = ContextVar("diagnostic_request_id", default=None)
_HTTP_SOURCE = object()
_HTTP_EVENTS = frozenset({"http.completed", "http.failed"})
_ALLOWED_EVENTS = frozenset(
    {
        "http.completed",
        "http.failed",
        "service.starting",
        "service.ready",
        "service.stopping",
        "diagnostic.unclassified",
        "dialogue.failure",
        "dialogue.failover",
        "outbox.attempt",
        "work.attempt",
        "auth.email_failed",
        "auth.login_password_rejected",
        "auth.login_account_ineligible",
        "auth.google_exchange_failed",
        "auth.google_tls_failed",
        "auth.google_timeout",
        "auth.google_client_configuration",
        "auth.google_code_rejected",
        "auth.google_scope_mismatch",
        "auth.google_link_completed",
        "shipping.webhook.signature_missing",
        "shipping.webhook.signature_multiple",
        "shipping.webhook.signature_format",
        "shipping.webhook.signature_mismatch",
        "shipping.webhook.body_invalid",
        "shipping.webhook.payload_invalid",
    }
)
DIALOGUE_OUTPUT_ISSUES = frozenset(
    {
        "bounds",
        "json",
        "shape",
        "duplicate_key",
        "contract",
        "envelope",
        "usage",
        "field_intent",
        "field_price_text",
        "field_evidence_text",
        "field_price_basis",
        "field_certainty",
    }
)
DIALOGUE_FAILURE_REASONS = frozenset(
    {
        "unknown",
        "disabled",
        "client_configuration",
        "concurrency_limit",
        "scope_mismatch",
        "provider_circuit_open",
        "daily_budget",
        "daily_call_limit",
        "global_rate_limit",
        "rate_limit",
        "buyer_rate_limit",
        "store_rate_limit",
        "provider_rate_limited",
        "provider_authentication",
        "provider_model_unavailable",
        "provider_request_rejected",
        "provider_unavailable",
        "provider_timeout",
        "provider_network_error",
        "provider_output_truncated",
        "provider_content_blocked",
        "invalid_output",
        "timeout",
        "timeout_or_invalid_output",
        "reservation_expired",
        "turn_timeout",
        "invalid_expression",
        "changed_expression_amounts",
        "unsafe_expression",
        "missing_overbid_explanation",
        "missing_listing_evidence",
    }
)
DIALOGUE_FAILURE_STAGES = frozenset(
    {"admission", "interpretation", "writing", "configuration", "recovery"}
)
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


class SafeJSONFormatter(logging.Formatter):
    """Third-party messages and exception text are deliberately not exported."""

    def format(self, record):
        event = getattr(record, "event", None)
        if not isinstance(event, str):
            event = None
        trusted_http = (
            event in _HTTP_EVENTS
            and getattr(record, "_http_source", None) is _HTTP_SOURCE
        )
        if event in _HTTP_EVENTS and not trusted_http:
            event = "diagnostic.unclassified"
        data = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": record.levelname,
            "service": "martsplaza-api",
            "event": event if event in _ALLOWED_EVENTS else "diagnostic.unclassified",
        }
        runtime = telemetry._runtime
        if runtime:
            data.update(
                service=runtime.service,
                environment=runtime.environment,
                release=runtime.version,
            )
        data.update(telemetry.correlation())
        if event in {"outbox.attempt", "work.attempt"}:
            from uuid import UUID

            try:
                data["event_id"] = str(UUID(str(record.event_id)))
            except (ValueError, AttributeError):
                pass
            outcome = getattr(record, "outcome", "failed")
            data["outcome"] = outcome if outcome in telemetry._OUTCOMES else "failed"
        if event in {"dialogue.failure", "dialogue.failover"}:
            for field, allowed in (
                ("reason", DIALOGUE_FAILURE_REASONS),
                ("stage", DIALOGUE_FAILURE_STAGES),
            ):
                value = getattr(record, field, None)
                data[field] = (
                    value if isinstance(value, str) and value in allowed else "unknown"
                )
        if event in {"dialogue.failure", "dialogue.failover"}:
            issue = getattr(record, "output_issue", None)
            if isinstance(issue, str) and issue in DIALOGUE_OUTPUT_ISSUES:
                data["output_issue"] = issue
            status = getattr(record, "status_code", None)
            if type(status) is int and 100 <= status <= 599:
                data["status_code"] = status
        if event in {"dialogue.failure", "dialogue.failover"}:
            for field in ("provider", "source_provider", "target_provider"):
                value = getattr(record, field, None)
                if isinstance(value, str) and value in {"gemini", "groq"}:
                    data[field] = value
        correlation = request_id.get()
        if correlation is None and trusted_http:
            correlation = getattr(record, "request_id", None)
        if isinstance(correlation, str) and re.fullmatch(r"[0-9a-f]{32}", correlation):
            data["request_id"] = correlation
        if trusted_http:
            method = getattr(record, "method", "OTHER")
            data["method"] = method if method in _METHODS else "OTHER"
            # Route is supplied only by the matched framework route, never URL/path.
            route = getattr(record, "route_template", None)
            data["route"] = route if isinstance(route, str) else "unmatched"
            status = getattr(record, "status_code", 500)
            data["status_code"] = (
                status if isinstance(status, int) and 100 <= status <= 599 else 500
            )
            duration = getattr(record, "duration_seconds", 0)
            data["duration_seconds"] = round(max(0, duration), 6)
        return json.dumps(data, ensure_ascii=True)


class SafeStreamHandler(logging.StreamHandler):
    def handleError(self, record):
        # Python's default fallback prints the ORIGINAL message/args to stderr.
        # A broken diagnostic sink must neither leak them nor fail the command.
        return


class SafeOTLPHandler(logging.Handler):
    def emit(self, record):
        runtime = telemetry._runtime
        event = getattr(record, "event", None)
        if (
            runtime is None
            or not isinstance(event, str)
            or event not in _ALLOWED_EVENTS
        ):
            return
        # Never hand a raw Python LogRecord (message, args, exc_info) to an exporter.
        try:
            payload = json.loads(SafeJSONFormatter().format(record))
            runtime.logger.emit(
                body=payload.pop("event"),
                attributes=payload,
                severity_text=record.levelname,
            )
        except Exception:  # noqa: BLE001 - telemetry must not fail business requests or expose raw records
            # Do not recursively log export failures or block business work.
            return


def configure_logging():
    """Idempotent process setup; replaces unsafe pre-existing root handlers."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    handler = SafeStreamHandler(sys.stdout)
    handler.setFormatter(SafeJSONFormatter())
    root.addHandler(handler)
    root.addHandler(SafeOTLPHandler())
    root.setLevel(logging.INFO)
    # Uvicorn's access formatter includes raw query-bearing targets.
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("uvicorn", "uvicorn.error"):
        server_logger = logging.getLogger(name)
        server_logger.disabled = False
        server_logger.handlers.clear()
        server_logger.propagate = True
    logger = logging.getLogger("martsplaza.diagnostics")
    logger.disabled = False
    return logger


class DiagnosticMiddleware:
    """Pure ASGI middleware: preserves streaming and context propagation."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Do not trust client-controlled request IDs or reflect them into logs.
        token = request_id.set(uuid4().hex)
        started = perf_counter()
        status = 500
        event = "http.completed"

        async def correlated_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != b"x-request-id"
                ]
                message = dict(
                    message,
                    headers=headers
                    + [(b"x-request-id", request_id.get().encode("ascii"))],
                )
            await send(message)

        with telemetry.span("http.request", kind=SpanKind.SERVER) as active:
            try:
                await self.app(scope, receive, correlated_send)
            except Exception:
                event = "http.failed"
                status = 500
                raise
            finally:
                route = scope.get("route")
                logging.getLogger("martsplaza.diagnostics").info(
                    event,
                    extra={
                        "event": event,
                        "_http_source": _HTTP_SOURCE,
                        "request_id": request_id.get(),
                        "method": scope.get("method"),
                        "route_template": getattr(route, "path", None),
                        "status_code": status,
                        "duration_seconds": perf_counter() - started,
                    },
                )
                if active:
                    if status >= 500:
                        active.set_status(Status(StatusCode.ERROR))
                    active.set_attribute(
                        "http.request.method",
                        scope.get("method")
                        if scope.get("method") in _METHODS
                        else "OTHER",
                    )
                    active.set_attribute(
                        "http.route", getattr(route, "path", "unmatched")
                    )
                    active.set_attribute("http.response.status_code", status)
                telemetry.observe(
                    "http.request",
                    "failed" if status >= 500 else "completed",
                    perf_counter() - started,
                    route=getattr(route, "path", "unmatched"),
                    method=scope.get("method")
                    if scope.get("method") in _METHODS
                    else "OTHER",
                    status_class=str(status // 100) + "xx",
                )
                request_id.reset(token)
