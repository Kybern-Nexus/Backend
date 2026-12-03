"""Bounded Gemini interpretation and writing transport. No tools or retries."""

import json
import re
from urllib.parse import urlsplit

import httpx

from .adapter import SYSTEM, Completion, ModelUnavailable, Usage, parse_output
from .contracts import Context, Interpretation


class Gemini:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        api_key: str,
        base_url: str,
        model: str,
        max_output_tokens: int = 512,
        timeout_seconds: float = 8,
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
            raise ValueError("Model endpoint must be an HTTPS origin/path")
        if not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", model):
            raise ValueError("Invalid model name")
        if not api_key or not 128 <= max_output_tokens <= 1024:
            raise ValueError("Missing key or invalid output budget")
        if not 0 < timeout_seconds <= 30:
            raise ValueError("Invalid model timeout")
        self.client = client
        self._key = api_key
        self.url = f"{base_url.rstrip('/')}/models/{model}:generateContent"
        self.max_output_tokens = max_output_tokens
        self.model_name = model
        self.timeout_seconds = timeout_seconds

    async def interpret(self, context: Context) -> Completion:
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
            lambda raw: Draft.model_validate_json(raw),
        )
        return Writing(result.text, usage)

    async def _generate(self, system, content, schema, parse):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": content}]}],
            "generationConfig": {
                "candidateCount": 1,
                "maxOutputTokens": self.max_output_tokens,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
                "thinkingConfig": {"thinkingLevel": "minimal"},
            },
        }
        try:
            # The caller additionally imposes a total wall-clock deadline.
            async with self.client.stream(
                "POST",
                self.url,
                headers={"x-goog-api-key": self._key},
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
                        raise ModelUnavailable("invalid_output")
            data = json.loads(raw)
            candidates = data.get("candidates", [])
            if len(candidates) != 1:
                raise ModelUnavailable("invalid_output")
            finish = candidates[0].get("finishReason")
            if finish == "MAX_TOKENS":
                raise ModelUnavailable("provider_output_truncated")
            if finish in {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT"}:
                raise ModelUnavailable("provider_content_blocked")
            if finish != "STOP":
                raise ModelUnavailable("invalid_output")
            parts = candidates[0]["content"]["parts"]
            if (
                len(parts) != 1
                or not isinstance(parts[0], dict)
                or "text" not in parts[0]
                or not set(parts[0]) <= {"text", "thoughtSignature"}
            ):
                raise ModelUnavailable("invalid_output")
            # Gemini may attach an opaque reasoning signature to the text part.
            # This stateless extraction call never returns/stores/replays it.
            interpretation = parse(parts[0]["text"])
            raw_usage = data.get("usageMetadata")
            usage = None
            if raw_usage is not None:
                usage = Usage(
                    input_tokens=raw_usage["promptTokenCount"],
                    output_tokens=raw_usage["candidatesTokenCount"],
                    thinking_tokens=raw_usage.get("thoughtsTokenCount", 0),
                )
            return interpretation, usage
        except httpx.TimeoutException:
            raise ModelUnavailable("provider_timeout") from None
        except httpx.HTTPError:
            raise ModelUnavailable("provider_network_error") from None
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
        ):
            raise ModelUnavailable("invalid_output") from None
