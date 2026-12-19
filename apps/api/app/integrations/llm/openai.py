"""OpenAI Chat Completions, asked for JSON that matches a schema."""

import json
import time
from typing import Any

import httpx

from app.core.config import settings
from app.integrations.llm.base import Completion, LLMError

# Tests replace this.
default_transport: httpx.BaseTransport | None = None

TIMEOUT = httpx.Timeout(20.0, connect=5.0)


def _count(usage: Any, key: str) -> int:
    value = usage.get(key) if isinstance(usage, dict) else None
    return value if isinstance(value, int) else 0


def _failure(response: httpx.Response) -> LLMError:
    try:
        error = response.json()["error"]
        named = f"{error.get('code')} {error.get('type')}"
    except (ValueError, KeyError, TypeError, AttributeError):
        named = ""
    status = response.status_code
    if status == 429:
        out_of_money = any(word in named for word in ("quota", "spend_limit", "usage_limit", "balance"))
        return LLMError("quota") if out_of_money else LLMError("rate_limited", retryable=True)
    if status >= 500:
        return LLMError("unavailable", retryable=True)
    return LLMError("unauthorized" if status in (401, 403) else "rejected")


class OpenAIProvider:
    def generate_structured_output(
        self,
        messages: list[dict[str, str]],
        schema: dict,
        name: str,
        *,
        max_tokens: int,
        model: str,
        temperature: float | None,
    ) -> Completion:
        if not settings.openai_api_key or not model:
            raise LLMError("not_configured")
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_completion_tokens": max_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
            "store": False,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if settings.llm_reasoning_effort:
            body["reasoning_effort"] = settings.llm_reasoning_effort

        started = time.monotonic()
        try:
            with httpx.Client(timeout=TIMEOUT, transport=default_transport) as client:
                response = client.post(
                    f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                )
        except httpx.TimeoutException:
            raise LLMError("timeout", retryable=True) from None
        except httpx.HTTPError:
            raise LLMError("unavailable", retryable=True) from None
        latency = int((time.monotonic() - started) * 1000)
        if response.status_code >= 400:
            raise _failure(response)

        try:
            data = response.json()
        except ValueError:
            raise LLMError("invalid_output", latency_ms=latency) from None
        usage = data.get("usage") if isinstance(data, dict) else None
        tokens = (_count(usage, "prompt_tokens"), _count(usage, "completion_tokens"))

        def unusable(code: str) -> LLMError:
            return LLMError(code, input_tokens=tokens[0], output_tokens=tokens[1], latency_ms=latency)

        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError):
            raise unusable("invalid_output") from None
        if message.get("refusal"):
            raise unusable("refused")
        if choice.get("finish_reason") == "content_filter":
            raise unusable("filtered")
        if choice.get("finish_reason") == "length":
            raise unusable("truncated")
        try:
            parsed = json.loads(message["content"])
        except (KeyError, TypeError, ValueError):
            raise unusable("invalid_output") from None
        if not isinstance(parsed, dict):
            raise unusable("invalid_output")
        return Completion(parsed, str(data.get("model") or model)[:100], *tokens, latency)
