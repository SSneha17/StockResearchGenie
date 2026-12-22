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


@pytest.mark.parametrize("engine", ["plain", "graph"])
def test_genie_routes_to_market_and_calls_the_real_mcp_server(
    monkeypatch: pytest.MonkeyPatch, engine: str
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
    result = CliRunner().invoke(app, ["genie", "--demo", "--engine", engine, "NVDA vs 52w high?"])
    assert result.exit_code == 0, result.output
    assert "route: market" in result.output
    assert "20.0% below" in result.output


def test_trade_cli_declined_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from stockagent.trading.approval import Approval
    from stockagent.trading.broker import OrderReceipt

    class Broker:
        def __init__(self, settings: Any) -> None: ...
        def account(self) -> dict[str, Any]:
            return {"buying_power": "100000"}

        def positions(self) -> dict[str, int]:
            return {}

        def submit(self, order: Any, approval: Approval, price: float) -> OrderReceipt:
            raise AssertionError("must not be called when declined")

    intent = fake_response(
        json.dumps({"is_order": True, "ticker": "NVDA", "side": "buy", "qty": 1, "rationale": "r"})
    )
    script = Script(intent)
    monkeypatch.setattr(
        "stockagent.agents.wiring.ClaudeClient", lambda settings: ClaudeClient(settings, script)
    )
    monkeypatch.setattr("stockagent.agents.wiring.make_broker", lambda settings: Broker(settings))
    result = CliRunner().invoke(app, ["trade", "--demo", "buy 1 NVDA"], input="n\n")
    assert result.exit_code == 0, result.output
    assert "Approval needed" in result.output and "Not approved" in result.output


def test_genie_rejects_unknown_engine() -> None:
    result = CliRunner().invoke(app, ["genie", "--engine", "magic", "q"])
    assert result.exit_code == 2 and "plain or graph" in result.output
