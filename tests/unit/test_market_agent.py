from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from stockagent.agents.loop import run_tool_loop
from stockagent.agents.market import DISCLAIMER, MARKET_TOOLS, MarketAgent
from stockagent.config import Settings
from stockagent.llm import ClaudeClient, ClaudeError
from stockagent.mcp_client import Toolbox
from stockagent.prompts import Prompt, load_prompt
from tests.fakes import fake_response
from yfinance_mcp.server import build_server
from yfinance_mcp.service import DemoBackend, MarketService

pytestmark = pytest.mark.anyio


class ScriptedMessages:
    """Returns pre-written responses in order and records each request."""

    def __init__(self, *responses: Any) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        return self._responses.pop(0)


def tool_use(*calls: tuple[str, str, dict[str, Any]], stop: str = "tool_use") -> Any:
    response = fake_response()
    response.content = [
        SimpleNamespace(type="tool_use", id=cid, name=name, input=args) for cid, name, args in calls
    ]
    response.stop_reason = stop
    return response


def box() -> Toolbox:
    return Toolbox(build_server(MarketService(DemoBackend())), MARKET_TOOLS)


def client(messages: ScriptedMessages) -> ClaudeClient:
    return ClaudeClient(Settings(), messages=messages)


async def test_loop_runs_tools_then_answers() -> None:
    script = ScriptedMessages(
        tool_use(("t1", "get_52w_range", {"ticker": "NVDA"})),
        fake_response("NVDA is 20.0% below its 52-week high."),
    )
    async with box() as toolbox:
        result = await run_tool_loop(
            client(script), toolbox, "NVDA vs 52w high?", system="s", effort="medium"
        )
    assert result.turns == 2
    assert "20.0%" in result.text
    assert [c.name for c in result.tool_calls] == ["get_52w_range"]
    # The second request carries Claude's tool_use turn and our tool_result.
    second = script.calls[1]["messages"]
    assert second[1]["role"] == "assistant" and second[1]["content"][0]["type"] == "tool_use"
    block = second[2]["content"][0]
    assert block["type"] == "tool_result" and block["tool_use_id"] == "t1"
    assert "pct_below_high" in block["content"] and block["is_error"] is False
    assert {t["name"] for t in script.calls[0]["tools"]} == set(MARKET_TOOLS)
    assert result.cost_usd is not None and result.cost_usd > 0


async def test_parallel_tool_calls_all_answered() -> None:
    script = ScriptedMessages(
        tool_use(("a", "get_quote", {"ticker": "NVDA"}), ("b", "get_quote", {"ticker": "AAPL"})),
        fake_response("done"),
    )
    async with box() as toolbox:
        result = await run_tool_loop(client(script), toolbox, "q", system="s", effort="low")
    assert len(result.tool_calls) == 2
    ids = [b["tool_use_id"] for b in script.calls[1]["messages"][2]["content"]]
    assert ids == ["a", "b"]


async def test_bad_tool_input_is_reported_to_model_not_raised() -> None:
    script = ScriptedMessages(
        tool_use(("t1", "get_quote", {"ticker": "bad!!"})), fake_response("Could not fetch.")
    )
    async with box() as toolbox:
        result = await run_tool_loop(client(script), toolbox, "q", system="s", effort="low")
    assert result.tool_calls[0].is_error
    assert script.calls[1]["messages"][2]["content"][0]["is_error"] is True


async def test_unlisted_tool_is_refused() -> None:
    script = ScriptedMessages(
        tool_use(("t1", "place_order", {"ticker": "NVDA"})), fake_response("Cannot do that.")
    )
    async with box() as toolbox:
        result = await run_tool_loop(client(script), toolbox, "buy", system="s", effort="low")
    assert result.tool_calls[0].is_error and "not available" in result.tool_calls[0].result


async def test_loop_stops_after_max_turns() -> None:
    script = ScriptedMessages(
        *[tool_use((f"t{i}", "get_quote", {"ticker": "NVDA"})) for i in range(3)]
    )
    async with box() as toolbox:
        with pytest.raises(ClaudeError, match="2 tool turns"):
            await run_tool_loop(client(script), toolbox, "q", system="s", effort="low", max_turns=2)


async def test_max_tokens_cutoff_raises() -> None:
    script = ScriptedMessages(tool_use(("t1", "get_quote", {"ticker": "NVDA"}), stop="max_tokens"))
    async with box() as toolbox:
        with pytest.raises(ClaudeError, match="cut off"):
            await run_tool_loop(client(script), toolbox, "q", system="s", effort="low")


async def test_market_agent_appends_disclaimer_and_uses_medium_effort() -> None:
    script = ScriptedMessages(fake_response("NVDA trades at 180.0 USD."))
    async with box() as toolbox:
        agent = MarketAgent(client(script), toolbox, Prompt("market", "v1", "sys"))
        result = await agent.answer("NVDA price?")
    assert result.text.endswith(DISCLAIMER)
    assert script.calls[0]["output_config"] == {"effort": "medium"}


def test_market_prompt_loads() -> None:
    assert "Never state a price" in load_prompt("market", "v1").text
