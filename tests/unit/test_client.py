from __future__ import annotations

import anthropic
import httpx2 as httpx
import pytest

from stockagent.config import Settings
from stockagent.llm import ClaudeClient, ClaudeError
from stockagent.llm.client import FALLBACK_BETA
from tests.fakes import FakeMessages, fake_response


def _status_error(cls: type[anthropic.APIStatusError], status: int) -> anthropic.APIStatusError:
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status, request=request)
    return cls("boom", response=response, body=None)


def test_ask_returns_text_usage_and_cost() -> None:
    fake = FakeMessages()
    reply = ClaudeClient(Settings(), messages=fake).ask("hello", system="sys")
    assert reply.text == "Hello from Claude"
    assert reply.input_tokens == 1000
    assert reply.cost_usd is not None and reply.cost_usd > 0
    assert reply.request_id == "req_test"


def test_request_uses_settings_and_caches_system_prompt() -> None:
    fake = FakeMessages()
    ClaudeClient(Settings(), messages=fake).ask("hello", system="sys")
    call = fake.calls[0]
    assert call["model"] == "claude-haiku-5-5"
    assert call["output_config"] == {"effort": "low"}
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "fallbacks" not in call  # Haiku has no server-side fallback


def test_effort_override() -> None:
    fake = FakeMessages()
    ClaudeClient(Settings(), messages=fake).ask("hello", effort="high")
    assert fake.calls[0]["output_config"] == {"effort": "high"}
    assert "system" not in fake.calls[0]


def test_opus_enables_refusal_fallbacks() -> None:
    fake = FakeMessages(fake_response(model="claude-opus-5-5"))
    ClaudeClient(Settings(), messages=fake).ask("hello", model="claude-opus-5-5")
    assert fake.calls[0]["fallbacks"] == "default"
    assert fake.calls[0]["betas"] == [FALLBACK_BETA]


def test_refusal_raises() -> None:
    fake = FakeMessages(fake_response(stop_reason="refusal"))
    with pytest.raises(ClaudeError, match="declined"):
        ClaudeClient(Settings(), messages=fake).ask("hello")


@pytest.mark.parametrize(
    ("cls", "status", "message"),
    [
        (anthropic.AuthenticationError, 401, "ant auth login"),
        (anthropic.NotFoundError, 404, "not found"),
        (anthropic.RateLimitError, 429, "Rate limited"),
        (anthropic.BadRequestError, 400, "rejected the request"),
        (anthropic.InternalServerError, 500, "API error 500"),
    ],
)
def test_api_errors_become_friendly(
    cls: type[anthropic.APIStatusError], status: int, message: str
) -> None:
    fake = FakeMessages(error=_status_error(cls, status))
    with pytest.raises(ClaudeError, match=message):
        ClaudeClient(Settings(), messages=fake).ask("hello")


def test_connection_error_becomes_friendly() -> None:
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    fake = FakeMessages(error=anthropic.APIConnectionError(request=request))
    with pytest.raises(ClaudeError, match="Could not reach"):
        ClaudeClient(Settings(), messages=fake).ask("hello")
