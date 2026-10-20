"""Canary checks for the diagnostic export boundary."""

import asyncio
import json
import logging

from api.infrastructure.diagnostics import (
    DiagnosticMiddleware,
    SafeJSONFormatter,
    request_id,
)


def test_formatter_drops_private_messages_exceptions_and_extra_fields():
    marker = "PRIVATE_CANARY_987"
    record = logging.LogRecord("provider", logging.ERROR, __file__, 1, marker, (), None)
    record.exc_info = (ValueError, ValueError(marker), None)
    record.authorization = marker
    record.bank_account = marker
    record.minimum_price = marker
    record.event = marker
    output = SafeJSONFormatter().format(record)
    assert marker not in output
    assert json.loads(output)["event"] == "diagnostic.unclassified"


def test_request_diagnostics_only_use_route_template_and_generated_correlation(caplog):
    marker = "PRIVATE_CANARY_987"
    sent = []

    async def endpoint(scope, receive, send):
        scope["route"] = type("Route", (), {"path": "/products/{product_id}"})()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def send(message):
        sent.append(message)

    with caplog.at_level(logging.INFO, logger="martsplaza.diagnostics"):
        asyncio.run(
            DiagnosticMiddleware(endpoint)(
                {
                    "type": "http",
                    "method": "GET",
                    "path": "/products/" + marker,
                    "query_string": ("token=" + marker).encode(),
                    "headers": [
                        (b"cookie", marker.encode()),
                        (b"x-request-id", marker.encode()),
                    ],
                },
                None,
                send,
            )
        )
    record = caplog.records[-1]
    output = json.loads(SafeJSONFormatter().format(record))
    assert marker not in json.dumps(output)
    assert output["route"] == "/products/{product_id}"
    correlation = dict(sent[0]["headers"])[b"x-request-id"].decode()
    assert len(correlation) == 32 and correlation != marker
    assert output["request_id"] == correlation
    assert request_id.get() is None


def test_failed_stream_resets_context_and_does_not_log_exception_text(caplog):
    async def endpoint(scope, receive, send):
        raise ValueError("PRIVATE_CANARY_987")

    with caplog.at_level(logging.INFO, logger="martsplaza.diagnostics"):
        try:
            asyncio.run(
                DiagnosticMiddleware(endpoint)(
                    {"type": "http", "method": "UNKNOWN"}, None, None
                )
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Middleware swallowed application error")
    result = json.loads(SafeJSONFormatter().format(caplog.records[-1]))
    assert result["event"] == "http.failed"
    assert result["route"] == "unmatched"
    assert result["method"] == "OTHER"
    assert "PRIVATE_CANARY_987" not in json.dumps(result)
    assert request_id.get() is None


def test_broken_stdout_never_prints_original_private_message(capsys):
    from api.infrastructure.diagnostics import SafeStreamHandler

    class BrokenStream:
        def write(self, value):
            raise OSError("synthetic sink unavailable")

    handler = SafeStreamHandler(BrokenStream())
    handler.setFormatter(SafeJSONFormatter())
    record = logging.LogRecord(
        "provider", logging.ERROR, __file__, 1, "PRIVATE_CANARY_987", (), None
    )
    handler.handle(record)
    captured = capsys.readouterr()
    assert "PRIVATE_CANARY_987" not in captured.err + captured.out
