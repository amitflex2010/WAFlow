import httpx
import pytest

from app.core.config import settings
from app.integrations.llm.base import LLMError
from app.integrations.llm.openai import OpenAIProvider

SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
MESSAGES = [{"role": "developer", "content": "Be brief."}, {"role": "user", "content": "Hi"}]


def call(**changes):
    options: dict = {"max_tokens": 500, "model": "test-model", "temperature": None} | changes
    return OpenAIProvider().generate_structured_output(MESSAGES, SCHEMA, "decision", **options)


def test_the_request_is_strict_unstored_and_sends_only_what_is_set(llm, monkeypatch):
    result = call()

    body = llm.requests[0]
    assert body["response_format"]["json_schema"] == {"name": "decision", "strict": True, "schema": SCHEMA}
    assert (body["store"], body["max_completion_tokens"], body["messages"]) == (False, 500, MESSAGES)
    assert not {"temperature", "reasoning_effort", "max_tokens"} & body.keys()
    assert (result.input_tokens, result.output_tokens, result.model) == (100, 20, "test-model-1")
    assert result.data["reply_text"] == "We open at 10."

    monkeypatch.setattr(settings, "llm_reasoning_effort", "low")
    call(temperature=0.2)
    assert (llm.requests[1]["temperature"], llm.requests[1]["reasoning_effort"]) == (0.2, "low")


@pytest.mark.parametrize(
    "error, code, retryable",
    [
        ((429, "rate_limit_exceeded"), "rate_limited", True),
        ((429, "insufficient_quota"), "quota", False),
        ((429, "project_spend_limit_exceeded"), "quota", False),
        ((500, "server_error"), "unavailable", True),
        ((401, "invalid_api_key"), "unauthorized", False),
        ((400, "bad"), "rejected", False),
        (httpx.ReadTimeout("slow"), "timeout", True),
        (httpx.ConnectError("down"), "unavailable", True),
    ],
)
def test_failures_carry_a_code_and_nothing_else(llm, error, code, retryable):
    llm.error = error

    with pytest.raises(LLMError) as caught:
        call()

    assert (caught.value.code, caught.value.retryable) == (code, retryable)
    assert "secret" not in str(caught.value) and caught.value.__cause__ is None


@pytest.mark.parametrize(
    "choice, code",
    [
        ({"finish_reason": "length", "message": {"content": ""}}, "truncated"),
        ({"finish_reason": "content_filter", "message": {"content": None}}, "filtered"),
        ({"finish_reason": "stop", "message": {"content": None, "refusal": "no"}}, "refused"),
        ({"finish_reason": "stop", "message": {"content": "not json"}}, "invalid_output"),
        ({}, "invalid_output"),
    ],
)
def test_unusable_replies_are_failures_that_still_report_usage(monkeypatch, choice, code):
    from app.integrations.llm import openai

    reply = {"choices": [choice], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}
    monkeypatch.setattr(openai, "default_transport", httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))

    with pytest.raises(LLMError) as caught:
        call()

    assert (caught.value.code, caught.value.input_tokens, caught.value.output_tokens) == (code, 9, 3)


def test_without_a_key_or_model_nothing_is_called(llm, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")

    with pytest.raises(LLMError, match="not_configured"):
        call()

    assert llm.requests == []
