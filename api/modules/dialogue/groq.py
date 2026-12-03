"""Groq structured text transport: no tools, redirects, retries or reasoning replay."""

import copy
import json
import re
from urllib.parse import urlsplit

import httpx

from .adapter import SYSTEM, Completion, ModelUnavailable, Usage, parse_output
from .contracts import Context, Interpretation


def strict_schema(schema):
    """Require nullable fields explicitly without relaxing our local validators."""
    result = copy.deepcopy(schema)

    def visit(node):
        if isinstance(node, dict):
            node.pop("default", None)
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(result)
    return result


class Groq:
    def __init__(
        self,
        *,
        client,
        api_key,
        base_url,
        model,
        max_output_tokens=1024,
        timeout_seconds=8,
    ):
        url = urlsplit(base_url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Model endpoint must be HTTPS without credentials")
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", model):
            raise ValueError("Invalid model name")
        if (
            not api_key
            or not 128 <= max_output_tokens <= 1024
            or not 0 < timeout_seconds <= 30
        ):
            raise ValueError("Invalid model configuration")
        self.client, self._key = client, api_key
        self.model_name, self.max_output_tokens = model, max_output_tokens
        self.timeout_seconds = timeout_seconds
        self.url = base_url.rstrip("/") + "/chat/completions"

    async def interpret(self, context: Context):
        result, usage = await self._generate(
            SYSTEM,
            context.model_dump_json(),
            Interpretation.model_json_schema(),
            parse_output,
        )
        return Completion(result, usage)

    async def compose(self, request):
        from .expression import WRITING_SYSTEM, Draft, Writing

        result, usage = await self._generate(
            WRITING_SYSTEM,
            request.model_dump_json(),
            Draft.model_json_schema(),
            Draft.model_validate_json,
        )
        return Writing(result.text, usage)

    async def _generate(self, system, content, schema, parse):
        body = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "marts_reply",
                    "strict": True,
                    "schema": strict_schema(schema),
                },
            },
            "max_completion_tokens": self.max_output_tokens,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "stream": False,
        }
        phase = "envelope"
        try:
            async with self.client.stream(
                "POST",
                self.url,
                headers={"Authorization": "Bearer " + self._key},
                json=body,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    reason = {
                        429: "provider_rate_limited",
                        401: "provider_authentication",
                        403: "provider_authentication",
                        404: "provider_model_unavailable",
                        400: "provider_request_rejected",
                    }.get(response.status_code, "provider_unavailable")
                    raise ModelUnavailable(reason, http_status=response.status_code)
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 32768:
                        raise ModelUnavailable(
                            "invalid_output", output_issue="envelope"
                        )
            data = json.loads(raw)
            choices = data.get("choices", [])
            if len(choices) != 1:
                raise ModelUnavailable("invalid_output", output_issue="envelope")
            choice = choices[0]
            if choice.get("finish_reason") == "length":
                raise ModelUnavailable("provider_output_truncated")
            if choice.get("finish_reason") != "stop":
                raise ModelUnavailable("invalid_output", output_issue="envelope")
            message = choice["message"]
            if (
                message.get("tool_calls")
                or message.get("function_call")
                or message.get("refusal")
            ):
                raise ModelUnavailable("invalid_output", output_issue="envelope")
            phase = "contract"
            result = parse(message["content"])
            phase = "usage"
            reported = data.get("usage")
            usage = None
            if reported is not None:
                # Groq completion_tokens already includes reasoning; do not bill it twice.
                output = reported["completion_tokens"]
                thinking = (reported.get("completion_tokens_details") or {}).get(
                    "reasoning_tokens", 0
                )
                if (
                    type(output) is not int
                    or type(thinking) is not int
                    or not 0 <= thinking <= output
                ):
                    raise ValueError("Invalid token usage")
                usage = Usage(reported["prompt_tokens"], output - thinking, thinking)
            return result, usage
        except httpx.TimeoutException:
            raise ModelUnavailable("provider_timeout") from None
        except httpx.HTTPError:
            raise ModelUnavailable("provider_network_error") from None
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise ModelUnavailable("invalid_output", output_issue=phase) from None
