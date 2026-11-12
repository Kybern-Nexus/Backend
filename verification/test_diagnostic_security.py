"""Reserved-log-field injection and private response cache acceptance."""

# ruff: noqa: F811 - imported shared exporter fixture
import asyncio
import json
import logging

import pytest
from starlette.requests import Request

from api.infrastructure.diagnostics import (
    SafeJSONFormatter,
    SafeOTLPHandler,
    request_id,
)
from api.infrastructure.identity.boundary import BrowserBoundary
from verification.test_telemetry import signals  # noqa: F401

MARKER = "private-bank-and-chat-canary"


@pytest.mark.parametrize("logger", ["provider", "martsplaza.diagnostics"])
def test_arbitrary_log_records_cannot_promote_http_or_correlation_fields(logger):
    record = logging.LogRecord(logger, logging.ERROR, __file__, 1, MARKER, (), None)
    record.event = "http.completed"
    record.request_id = MARKER
    record.route_template = "/orders/" + MARKER + "?account_number=" + MARKER
    output = json.loads(SafeJSONFormatter().format(record))
    assert MARKER not in json.dumps(output)
    assert output["event"] == "diagnostic.unclassified"
    assert "route" not in output and "request_id" not in output


def test_valid_looking_provider_correlation_does_not_override_server_context():
    record = logging.LogRecord("provider", logging.INFO, __file__, 1, MARKER, (), None)
    record.request_id = "f" * 32
    assert "request_id" not in json.loads(SafeJSONFormatter().format(record))
    token = request_id.set("a" * 32)
    try:
        assert json.loads(SafeJSONFormatter().format(record))["request_id"] == "a" * 32
    finally:
        request_id.reset(token)


def test_reserved_metadata_canary_never_reaches_real_otlp_log_exporter(signals):
    runtime, _, logs, _ = signals
    record = logging.LogRecord("provider", logging.ERROR, __file__, 1, MARKER, (), None)
    record.event = "http.failed"
    record.request_id = MARKER
    record.route_template = "/callback?code=" + MARKER
    SafeOTLPHandler().emit(record)
    runtime.logs.force_flush()
    exported = logs.get_finished_logs()
    assert exported
    for item in exported:
        payload = {
            "body": item.log_record.body,
            "attributes": dict(item.log_record.attributes),
        }
        assert MARKER not in json.dumps(payload)


def response(request_headers, response_headers):
    sent = []

    async def endpoint(scope, receive, send):
        await send(
            {"type": "http.response.start", "status": 200, "headers": response_headers}
        )
        await send({"type": "http.response.body", "body": b"private response"})

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    asyncio.run(
        BrowserBoundary(endpoint)(
            {
                "type": "http",
                "method": "GET",
                "path": "/api/v1/example",
                "query_string": b"",
                "headers": request_headers,
                "server": ("testserver", 80),
                "scheme": "http",
            },
            receive,
            send,
        )
    )
    return Request({"type": "http", "headers": sent[0]["headers"]}).headers


@pytest.mark.parametrize(
    "credentials",
    [
        [(b"cookie", b"mp_dev_access=synthetic")],
        [(b"authorization", b"Bearer synthetic")],
    ],
)
def test_credential_responses_override_public_cache_and_preserve_all_variants(
    credentials,
):
    headers = response(
        credentials,
        [
            (b"cache-control", b"public, max-age=999"),
            (b"vary", b"Accept-Encoding, Origin"),
            (b"vary", b"Accept-Language, COOKIE"),
        ],
    )
    assert headers["cache-control"] == "no-store, private"
    assert {v.strip().lower() for v in headers["vary"].split(",")} == {
        "accept-encoding",
        "origin",
        "accept-language",
        "cookie",
    }


def test_private_boundary_preserves_wildcard_variation():
    headers = response([(b"cookie", b"mp_dev_access=synthetic")], [(b"vary", b"*")])
    assert headers["vary"] == "*"
    assert headers["cache-control"] == "no-store, private"


def test_new_cookie_response_is_private_even_without_incoming_credentials():
    headers = response(
        [],
        [
            (b"cache-control", b"public, max-age=999"),
            (b"set-cookie", b"mp_dev_access=synthetic; HttpOnly"),
        ],
    )
    assert headers["cache-control"] == "no-store, private"
    assert headers["set-cookie"].startswith("mp_dev_access=")


def test_cookie_free_public_response_keeps_its_cache_policy():
    headers = response(
        [], [(b"cache-control", b"public, max-age=300"), (b"vary", b"Accept-Encoding")]
    )
    assert headers["cache-control"] == "public, max-age=300"
    assert headers["vary"] == "Accept-Encoding"


def test_unhashable_third_party_event_cannot_break_logging_or_export_private_data(
    signals,
):
    runtime, _, logs, _ = signals
    record = logging.LogRecord("provider", logging.ERROR, __file__, 1, MARKER, (), None)
    record.event = {"private_payload": MARKER}
    assert MARKER not in SafeJSONFormatter().format(record)
    SafeOTLPHandler().emit(record)
    runtime.logs.force_flush()
    assert not logs.get_finished_logs()
