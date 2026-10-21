"""Allowlisted diagnostics: never serialize arbitrary messages or exception values."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4
from api.infrastructure import telemetry
from opentelemetry.trace import SpanKind, Status, StatusCode

request_id = ContextVar("diagnostic_request_id", default=None)
_ALLOWED_EVENTS = frozenset(
    {
        "http.completed",
        "http.failed",
        "service.starting",
        "service.ready",
        "service.stopping",
        "diagnostic.unclassified",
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
    }
)
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


class SafeJSONFormatter(logging.Formatter):
    """Third-party messages and exception text are deliberately not exported."""

    def format(self, record):
        event = getattr(record, "event", None)
        data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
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
        correlation = getattr(record, "request_id", None) or request_id.get()
        if correlation:
            data["request_id"] = correlation
        if event in {"http.completed", "http.failed"}:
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
        if runtime is None or getattr(record, "event", None) not in _ALLOWED_EVENTS:
            return
        # Never hand a raw Python LogRecord (message, args, exc_info) to an exporter.
        try:
            payload = json.loads(SafeJSONFormatter().format(record))
            runtime.logger.emit(
                body=payload.pop("event"),
                attributes=payload,
                severity_text=record.levelname,
            )
        except Exception:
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
        server_logger.handlers.clear()
        server_logger.propagate = True
    return logging.getLogger("martsplaza.diagnostics")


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
