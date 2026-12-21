from __future__ import annotations

from typing import Any

import pytest
from typer.testing import CliRunner

from stockagent import cli
from stockagent.llm import ClaudeClient
from tests.fakes import FakeMessages

runner = CliRunner()


def test_ask_prints_answer_and_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_init(self: ClaudeClient, settings: Any, messages: Any = None) -> None:
        self._settings = settings
        self._messages = FakeMessages()

    monkeypatch.setattr(ClaudeClient, "__init__", fake_init)
    result = runner.invoke(cli.app, ["ask", "hello"])
    assert result.exit_code == 0, result.output
    assert "Hello from Claude" in result.output
    assert "cost $" in result.output


def test_bad_config_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPACA_BASE_URL", "https://api.alpaca.markets")
    result = runner.invoke(cli.app, ["ask", "hello"])
    assert result.exit_code == 2
    assert "Configuration error" in result.output


def test_version() -> None:
    result = runner.invoke(cli.app, ["version"])
    assert result.exit_code == 0
    assert "0.5.1" in result.output
