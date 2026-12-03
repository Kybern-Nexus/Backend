import asyncio
import json

import httpx
import pytest

from api.modules.dialogue.adapter import ModelUnavailable
from api.modules.dialogue.contracts import Interpretation
from api.modules.dialogue.groq import Groq, strict_schema
from verification.test_dialogue import context


def payload(content=None, finish="stop"):
    return {
        "choices": [
            {
                "finish_reason": finish,
                "message": {
                    "content": content
                    or json.dumps(
                        {
                            "intent": "ask_price",
                            "certainty": "clear",
                            "price_text": None,
                            "evidence_text": None,
                            "price_basis": "uncertain",
                        }
                    )
                },
            }
        ]
    }


def invoke(data, status=200):
    requests = []

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: (
                    requests.append(request),
                    httpx.Response(status, json=data),
                )[1]
            )
        ) as client:
            model = Groq(
                client=client,
                api_key="synthetic-secret",
                base_url="https://groq.example/openai/v1",
                model="openai/gpt-oss-20b",
            )
            return await model.interpret(context())

    return asyncio.run(run()), requests


def test_schema_is_strict_without_mutating_local_contract():
    original = Interpretation.model_json_schema()
    result = strict_schema(original)
    assert set(result["required"]) == set(result["properties"])
    assert result["additionalProperties"] is False
    assert "default" not in result["properties"]["price_basis"]
    assert "default" in original["properties"]["price_basis"]


def test_groq_request_uses_exact_schema_no_tools_no_reasoning_replay():
    result, requests = invoke(payload())
    assert result.interpretation.intent == "ask_price"
    assert len(requests) == 1 and "synthetic-secret" not in str(requests[0].url)
    body = json.loads(requests[0].content)
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["include_reasoning"] is False and body["reasoning_effort"] == "low"
    assert "tools" not in body and "reasoning_format" not in body
    assert requests[0].url.path == "/openai/v1/chat/completions"


def test_groq_reasoning_usage_is_not_counted_twice_and_missing_usage_stays_unknown():
    data = payload()
    data["usage"] = {
        "prompt_tokens": 100,
        "completion_tokens": 80,
        "completion_tokens_details": {"reasoning_tokens": 30},
    }
    data["choices"][0]["message"]["reasoning"] = "private-opaque-reasoning"
    result, _ = invoke(data)
    assert result.usage.input_tokens == 100
    assert result.usage.output_tokens == 50 and result.usage.thinking_tokens == 30
    assert "private-opaque-reasoning" not in repr(result)
    assert invoke(payload())[0].usage is None


@pytest.mark.parametrize(
    "data,status,reason",
    [
        ({"error": "private-provider-body"}, 503, "provider_unavailable"),
        ({"error": "private-provider-body"}, 429, "provider_rate_limited"),
        ({"error": "private-provider-body"}, 401, "provider_authentication"),
        ({}, 302, "provider_unavailable"),
        (payload(finish="length"), 200, "provider_output_truncated"),
        (payload(content="not-json"), 200, "invalid_output"),
        ({"choices": []}, 200, "invalid_output"),
    ],
)
def test_provider_error_or_unusable_output_is_bounded(data, status, reason):
    with pytest.raises(ModelUnavailable) as error:
        invoke(data, status)
    assert str(error.value) == reason
    assert "private-provider-body" not in str(error.value)


def test_tool_invocations_and_forged_token_usage_are_rejected():
    data = payload()
    data["choices"][0]["message"]["tool_calls"] = [{"name": "accept"}]
    with pytest.raises(ModelUnavailable):
        invoke(data)
    data = payload()
    data["usage"] = {
        "prompt_tokens": 100,
        "completion_tokens": 30,
        "completion_tokens_details": {"reasoning_tokens": 80},
    }
    with pytest.raises(ModelUnavailable):
        invoke(data)


@pytest.mark.parametrize(
    "url",
    ["http://groq.example", "https://key@host.example", "https://host.example?key=bad"],
)
def test_invalid_endpoint_is_rejected(url):
    with pytest.raises(ValueError):
        Groq(client=None, api_key="synthetic", base_url=url, model="openai/gpt-oss-20b")


def test_provider_configuration_never_uses_other_providers_key():
    from pydantic import SecretStr

    from api.modules.dialogue.adapter import Disabled
    from api.modules.dialogue.provider import configured_adapter, configured_available
    from api.modules.dialogue.routing import Routing
    from api.v1.utils.config import settings

    configured = settings.model_copy(
        update={
            "PRICEPAL_MODEL_PROVIDER": "gemini",
            "PRICEPAL_MODEL_API_KEY": SecretStr("synthetic-gemini"),
            "PRICEPAL_MODEL_GROQ_API_KEY": SecretStr("synthetic-groq"),
        }
    )
    route = configured_adapter(configured, None)
    assert isinstance(route, Routing)
    assert [c.limits.provider for c in route.candidates] == ["gemini", "groq"]
    assert route.candidates[1].model._key == "synthetic-groq"
    assert route.candidates[1].limits.max_output_tokens == 1024
    missing_primary = configured.model_copy(
        update={"PRICEPAL_MODEL_API_KEY": SecretStr("")}
    )
    assert configured_available(missing_primary)
    assert [
        c.limits.provider for c in configured_adapter(missing_primary, None).candidates
    ] == ["groq"]
    disabled = configured.model_copy(update={"PRICEPAL_MODEL_PROVIDER": "disabled"})
    assert not configured_available(disabled)
    assert isinstance(configured_adapter(disabled, None), Disabled)
    primary = configured.model_copy(
        update={
            "PRICEPAL_MODEL_PROVIDER": "groq",
            "PRICEPAL_MODEL_FALLBACK_PROVIDER": "disabled",
        }
    )
    assert isinstance(configured_adapter(primary, None), Groq)


def test_groq_writing_uses_same_strict_transport():
    from api.modules.dialogue.expression import Request

    async def run():
        requests = []
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: (
                    requests.append(request),
                    httpx.Response(
                        200,
                        json=payload(
                            content='{"text":"Would {{amount_0}} work for you?"}'
                        ),
                    ),
                )[1]
            )
        ) as client:
            model = Groq(
                client=client,
                api_key="synthetic",
                base_url="https://groq.example/openai/v1",
                model="openai/gpt-oss-20b",
            )
            result = await model.compose(
                Request(
                    conversation=context(),
                    authorized_response="Would {{amount_0}} work?",
                    action="counter",
                )
            )
        assert result.text == "Would {{amount_0}} work for you?"
        body = json.loads(requests[0].content)
        assert (
            body["response_format"]["json_schema"]["schema"]["properties"]["text"][
                "maxLength"
            ]
            == 2400
        )

    asyncio.run(run())


def test_failover_diagnostics_allow_only_known_provider_names():
    import logging

    from api.infrastructure.diagnostics import SafeJSONFormatter

    record = logging.LogRecord(
        "synthetic", logging.INFO, "", 0, "PRIVATE_CANARY", (), None
    )
    record.event = "dialogue.failover"
    record.source_provider = "gemini"
    record.target_provider = "PRIVATE_CANARY"
    record.stage = "interpretation"
    record.reason = "provider_unavailable"
    record.prompt = "PRIVATE_CANARY"
    rendered = SafeJSONFormatter().format(record)
    assert "PRIVATE_CANARY" not in rendered
    assert json.loads(rendered)["source_provider"] == "gemini"


@pytest.mark.parametrize(
    "content,issue",
    [
        ('{"intent":"other","price_text":{}}', "field_price_text"),
        ('{"intent":"invented-intent"}', "field_intent"),
        ("not-json", "json"),
        ("[]", "shape"),
        ('{"intent":"other","intent":"ask_price"}', "duplicate_key"),
    ],
)
def test_invalid_output_reports_only_finite_validation_issue(content, issue):
    with pytest.raises(ModelUnavailable) as error:
        invoke(payload(content=content))
    assert error.value.output_issue == issue
    assert "intent" not in str(error.value)


def test_invalid_provider_usage_is_distinguished_from_interpretation_contract():
    data = payload()
    data["usage"] = {"prompt_tokens": "not-a-number", "completion_tokens": 10}
    with pytest.raises(ModelUnavailable) as error:
        invoke(data)
    assert error.value.output_issue == "usage"


def test_output_issue_diagnostics_drop_untrusted_values():
    import logging

    from api.infrastructure.diagnostics import SafeJSONFormatter

    record = logging.LogRecord(
        "synthetic", logging.INFO, "", 0, "PRIVATE_CANARY", (), None
    )
    record.event = "dialogue.failure"
    record.reason = "invalid_output"
    record.stage = "interpretation"
    record.output_issue = "PRIVATE_CANARY"
    assert "PRIVATE_CANARY" not in SafeJSONFormatter().format(record)
    record.output_issue = "field_price_text"
    assert (
        json.loads(SafeJSONFormatter().format(record))["output_issue"]
        == "field_price_text"
    )
