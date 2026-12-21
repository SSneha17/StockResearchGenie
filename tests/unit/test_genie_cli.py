from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from stockagent.cli import app
from stockagent.llm import ClaudeClient
from tests.fakes import fake_response


class Script:
    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)

    def create(self, **kwargs: Any) -> Any:
        return self.responses.pop(0)


def test_genie_routes_to_market_and_calls_the_real_mcp_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    route = fake_response(
        json.dumps({"agents": ["market"], "tickers": ["NVDA"], "reason": "price"})
    )
    tool = fake_response()
    tool.content = [
        SimpleNamespace(type="tool_use", id="t1", name="get_52w_range", input={"ticker": "NVDA"})
    ]
    tool.stop_reason = "tool_use"
    script = Script(route, tool, fake_response("NVDA is 20.0% below its high."))
    monkeypatch.setattr(
        "stockagent.agents.wiring.ClaudeClient", lambda settings: ClaudeClient(settings, script)
    )
    result = CliRunner().invoke(app, ["genie", "--demo", "NVDA vs 52w high?"])
    assert result.exit_code == 0, result.output
    assert "route: market" in result.output
    assert "20.0% below" in result.output
