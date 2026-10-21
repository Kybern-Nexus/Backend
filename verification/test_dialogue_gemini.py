import asyncio
import json

import httpx
import pytest

from api.modules.dialogue.adapter import ModelUnavailable, interpret
from api.modules.dialogue.gemini import Gemini
from verification.test_dialogue import context


def response(parts=None, reason="STOP"):
    return {
        "candidates": [
            {
                "finishReason": reason,
                "content": {
                    "parts": parts
                    or [{"text": '{"intent":"ask_price","certainty":"clear"}'}]
                },
            }
        ]
    }


def run(payload, status=200):
    requests = []

    async def execute():
        def handler(request):
            requests.append(request)
            return httpx.Response(status, json=payload)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = Gemini(
                client=client,
                api_key="synthetic-test-key",
                base_url="https://model.example/v1beta",
                model="test-model",
            )
            result = await interpret(model, context())
            return result

    return asyncio.run(execute()), requests


def test_single_bounded_structured_call():
    result, requests = run(response())
    assert result.interpretation.intent == "ask_price"
    assert len(requests) == 1
    request = requests[0]
    assert "synthetic-test-key" not in str(request.url)
    body = json.loads(request.content)
    assert "tools" not in body
    assert body["generationConfig"]["maxOutputTokens"] == 512
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    assert "responseJsonSchema" in body["generationConfig"]


def test_usage_includes_thinking_and_does_not_treat_missing_usage_as_zero():
    payload = response()
    payload["usageMetadata"] = {
        "promptTokenCount": 1200,
        "candidatesTokenCount": 90,
        "thoughtsTokenCount": 25,
    }
    result, _ = run(payload)
    assert result.usage.input_tokens == 1200
    assert result.usage.output_tokens == 90 and result.usage.thinking_tokens == 25
    result, _ = run(response())
    assert result.usage is None


def test_provider_reasoning_signature_is_ignored_without_becoming_model_context():
    result, _ = run(
        response(
            [
                {
                    "text": '{"intent":"ask_price","certainty":"clear"}',
                    "thoughtSignature": "synthetic-opaque-signature",
                }
            ]
        )
    )
    assert result.interpretation.intent == "ask_price"
    assert "synthetic-opaque-signature" not in repr(result)


@pytest.mark.parametrize(
    "payload,status",
    [
        (response(reason="MAX_TOKENS"), 200),
        (response([{"functionCall": {"name": "approve"}}]), 200),
        (response([{"text": '{"intent":"ask_price","minimum":1}'}]), 200),
        (response([{"text": "x" * 40000}]), 200),
        ({"candidates": []}, 200),
        ({"error": "secret provider detail"}, 429),
        ({"error": "secret provider detail"}, 500),
        ({}, 302),
    ],
)
def test_provider_failures_are_closed_without_retry_or_raw_detail(payload, status):
    with pytest.raises(ModelUnavailable) as error:
        run(payload, status)
    assert "secret" not in str(error.value)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://model.example",
        "https://user:pass@model.example",
        "https://model.example?key=bad",
    ],
)
def test_rejects_insecure_or_credential_bearing_endpoint(endpoint):
    with pytest.raises(ValueError):
        Gemini(client=None, api_key="synthetic", base_url=endpoint, model="test")
