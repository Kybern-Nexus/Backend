"""Classify operational failures without exposing provider bodies or buyer text."""

# ruff: noqa: F811

import asyncio
import json
import logging

import httpx
import pytest

from api.infrastructure.diagnostics import SafeJSONFormatter
from api.modules.dialogue.adapter import ModelUnavailable, interpret
from api.modules.dialogue.gemini import Gemini
from api.modules.dialogue.observability import failure
from verification.test_dialogue import context
from verification.test_dialogue_runner import assistant, catalog, chat, identity, work  # noqa: F401


@pytest.mark.parametrize(
    "status,reason",
    [
        (429, "provider_rate_limited"),
        (401, "provider_authentication"),
        (403, "provider_authentication"),
        (404, "provider_model_unavailable"),
        (400, "provider_request_rejected"),
        (503, "provider_unavailable"),
    ],
)
def test_http_status_is_classified_without_reading_raw_error(status, reason):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    status, json={"error": "PRIVATE_CANARY_KEY_AND_TEXT"}
                )
            )
        ) as client:
            model = Gemini(
                client=client,
                api_key="PRIVATE_CANARY_KEY_AND_TEXT",
                base_url="https://model.example",
                model="test",
            )
            with pytest.raises(ModelUnavailable) as error:
                await interpret(model, context())
            assert str(error.value) == reason
            assert error.value.http_status == status

    asyncio.run(run())


@pytest.mark.parametrize(
    "exception,reason",
    [
        (httpx.ReadTimeout("PRIVATE_CANARY"), "provider_timeout"),
        (httpx.ConnectError("PRIVATE_CANARY"), "provider_network_error"),
    ],
)
def test_network_errors_are_separate_from_limits(exception, reason):
    async def run():
        def handle(request):
            raise exception

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            model = Gemini(
                client=client,
                api_key="synthetic",
                base_url="https://model.example",
                model="test",
            )
            with pytest.raises(ModelUnavailable) as error:
                await interpret(model, context())
            assert str(error.value) == reason

    asyncio.run(run())


@pytest.mark.parametrize(
    "finish,reason",
    [
        ("MAX_TOKENS", "provider_output_truncated"),
        ("SAFETY", "provider_content_blocked"),
    ],
)
def test_truncation_and_content_blocks_are_not_reported_as_network_failures(
    finish, reason
):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"candidates": [{"finishReason": finish}]}
                )
            )
        ) as client:
            model = Gemini(
                client=client,
                api_key="synthetic",
                base_url="https://model.example",
                model="test",
            )
            with pytest.raises(ModelUnavailable) as error:
                await interpret(model, context())
            assert str(error.value) == reason

    asyncio.run(run())


def test_safe_diagnostic_preserves_known_reason_but_no_arbitrary_exception(caplog):
    with caplog.at_level(logging.INFO, logger="martsplaza.diagnostics"):
        assert (
            failure("interpretation", ModelUnavailable("provider_rate_limited"))
            == "provider_rate_limited"
        )
        assert failure("writing", ModelUnavailable("PRIVATE_CANARY")) == "unknown"
    outputs = [
        json.loads(SafeJSONFormatter().format(record)) for record in caplog.records
    ]
    assert outputs[0]["event"] == "dialogue.failure"
    assert outputs[0]["stage"] == "interpretation"
    assert outputs[0]["reason"] == "provider_rate_limited"
    assert outputs[1]["reason"] == "unknown"
    assert "PRIVATE_CANARY" not in json.dumps(outputs)


def test_formatter_filters_forged_failure_fields_and_private_body():
    record = logging.LogRecord(
        "provider", logging.ERROR, __file__, 1, "PRIVATE_CANARY", (), None
    )
    record.event = "dialogue.failure"
    record.stage = record.reason = record.provider_body = "PRIVATE_CANARY"
    result = json.loads(SafeJSONFormatter().format(record))
    assert result["stage"] == result["reason"] == "unknown"
    assert "PRIVATE_CANARY" not in json.dumps(result)


@pytest.mark.integration
def test_worker_failure_reason_is_persisted_and_reported_without_raw_details(assistant):
    from api.modules.dialogue.budget import Limits
    from api.modules.dialogue.models import Invocation
    from api.modules.dialogue.usage import snapshot
    from verification.test_dialogue_runner import message, process
    from verification.test_dialogue_service import Synthetic

    class Failure(Synthetic):
        async def interpret(self, context):
            raise ModelUnavailable("provider_rate_limited")

    mid = message(assistant)
    assert process(assistant, mid, Failure()) == "unavailable"
    with assistant[0].begin() as db:
        row = db.get(Invocation, mid)
        assert row.result["failure_reason"] == "provider_rate_limited"
        report = snapshot(db, Limits())
        assert report["failure_reasons"]["provider_rate_limited"] >= 1
        assert report["limits"]["buyer_calls_per_minute"] == 6
        assert report["calls_last_minute"] >= 1
        row.result = {**row.result, "failure_reason": "PRIVATE_CANARY"}
    with assistant[0].begin() as db:
        report = snapshot(db, Limits())
        assert report["failure_reasons"]["unknown"] >= 1
        assert "PRIVATE_CANARY" not in json.dumps(report)


@pytest.mark.integration
def test_local_admission_limit_is_logged_without_provider_request(
    assistant, monkeypatch, caplog
):
    from api.modules.dialogue import budget
    from verification.test_dialogue_runner import message, process
    from verification.test_dialogue_service import Synthetic

    def reject(*args, **kwargs):
        raise ModelUnavailable("buyer_rate_limit")

    monkeypatch.setattr(budget, "reserve", reject)
    mid, model = message(assistant), Synthetic()
    with caplog.at_level(logging.INFO, logger="martsplaza.diagnostics"):
        assert process(assistant, mid, model) == "unavailable"
    assert model.calls == 0
    events = [
        json.loads(SafeJSONFormatter().format(record)) for record in caplog.records
    ]
    assert any(
        event.get("stage") == "admission" and event.get("reason") == "buyer_rate_limit"
        for event in events
    )


def test_provider_status_is_logged_without_error_body(caplog):
    with caplog.at_level(logging.INFO, logger="martsplaza.diagnostics"):
        failure(
            "interpretation", ModelUnavailable("provider_unavailable", http_status=503)
        )
    event = json.loads(SafeJSONFormatter().format(caplog.records[-1]))
    assert event["status_code"] == 503
    assert event["reason"] == "provider_unavailable"


@pytest.mark.parametrize("status", ["PRIVATE_CANARY", True, 99, 600, None])
def test_invalid_provider_status_cannot_escape_through_diagnostics(status, caplog):
    with caplog.at_level(logging.INFO, logger="martsplaza.diagnostics"):
        failure(
            "interpretation",
            ModelUnavailable("provider_unavailable", http_status=status),
        )
    event = json.loads(SafeJSONFormatter().format(caplog.records[-1]))
    assert "status_code" not in event
    assert "PRIVATE_CANARY" not in json.dumps(event)
