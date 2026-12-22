from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from pydantic import SecretStr

from stockagent import observability
from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from tests.fakes import FakeMessages, fake_response


class FakeLangfuse:
    def __init__(self) -> None:
        self.observations: list[dict[str, Any]] = []
        self.flushed = False

    @contextmanager
    def start_as_current_observation(self, **kwargs: Any) -> Iterator[None]:
        self.observations.append(kwargs)
        yield

    def flush(self) -> None:
        self.flushed = True


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    yield
    observability.set_client(None)


def test_off_without_keys() -> None:
    assert observability.init_tracing(Settings()) is False
    with observability.span("x"):  # no-op, must not fail
        ClaudeClient(Settings(), messages=FakeMessages()).ask("hi")


def test_off_when_disabled_even_with_keys() -> None:
    s = Settings(
        langfuse_public_key=SecretStr("pk"),
        langfuse_secret_key=SecretStr("sk"),
        STOCKAGENT_TRACING=False,
    )
    assert observability.init_tracing(s) is False


def test_generation_has_usage_and_cost_but_no_text_by_default() -> None:
    fake = FakeLangfuse()
    observability.set_client(fake)
    ClaudeClient(Settings(), messages=FakeMessages()).ask("secret question", effort="low")
    gen = fake.observations[0]
    assert gen["as_type"] == "generation" and gen["model"] == "claude-haiku-5-5"
    assert gen["usage_details"]["input"] == 1000 and gen["usage_details"]["output"] == 200
    assert gen["cost_details"]["total"] > 0
    assert gen["model_parameters"] == {"effort": "low"}
    assert gen["input"] is None and gen["output"] is None


def test_content_sent_only_when_opted_in() -> None:
    fake = FakeLangfuse()
    observability.set_client(fake, send_content=True)
    ClaudeClient(Settings(), messages=FakeMessages(fake_response("the answer"))).ask("q")
    assert fake.observations[0]["output"] == "the answer"
    assert fake.observations[0]["input"][0]["content"] == "q"


def test_span_wraps_and_flush_calls_client() -> None:
    fake = FakeLangfuse()
    observability.set_client(fake)
    with observability.span("genie"):
        pass
    assert fake.observations[0]["name"] == "genie" and fake.observations[0]["as_type"] == "span"
    observability.flush()
    assert fake.flushed


def test_tracing_failure_never_breaks_the_call() -> None:
    class Broken:
        def start_as_current_observation(self, **kwargs: Any) -> Any:
            raise RuntimeError("langfuse down")

    observability.set_client(Broken())
    with observability.span("x"):
        reply = ClaudeClient(Settings(), messages=FakeMessages()).ask("hi")
    assert reply.text == "Hello from Claude"
