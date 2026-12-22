from __future__ import annotations

import json
from typing import Any

import pytest

from stockagent.agents.orchestrator import DISCLAIMER, OUT_OF_SCOPE, AgentOutput, Orchestrator
from stockagent.agents.router import RoutePlan, RouterAgent
from stockagent.config import Settings
from stockagent.llm import ClaudeClient, ClaudeError
from stockagent.prompts import Prompt, load_prompt
from tests.fakes import fake_response

pytestmark = pytest.mark.anyio


class Script:
    """Fake messages: answers in order, records requests."""

    def __init__(self, *texts: str) -> None:
        self.texts = list(texts)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return fake_response(self.texts.pop(0))


def plan_json(agents: list[str], tickers: list[str] | None = None) -> str:
    return json.dumps({"agents": agents, "tickers": tickers or [], "reason": "test"})


ENGINE = ["plain"]


@pytest.fixture(params=["plain", "graph"], autouse=True)
def _engine(request: pytest.FixtureRequest) -> None:
    """Every scenario below runs on both engines: they must behave identically."""
    if request.param == "graph":
        pytest.importorskip("langgraph")
    ENGINE[0] = request.param


def build(script: Script, agents: dict[str, Any]) -> Any:
    claude = ClaudeClient(Settings(), messages=script)
    router = RouterAgent(claude, Prompt("router", "v1", "route it"))
    synthesis = Prompt("synthesis", "v1", "merge")
    if ENGINE[0] == "graph":
        from stockagent.agents.graph_orchestrator import GraphOrchestrator

        return GraphOrchestrator(router, agents, claude, synthesis)
    return Orchestrator(router, agents, claude, synthesis)


def ok(text: str) -> Any:
    async def agent(question: str) -> AgentOutput:
        return AgentOutput(text, 0.001)

    return agent


def failing(exc: Exception) -> Any:
    async def agent(question: str) -> AgentOutput:
        raise exc

    return agent


def test_router_sends_schema_and_normalizes() -> None:
    script = Script(plan_json(["market", "market", "research"], ["nvda"]))
    router = RouterAgent(ClaudeClient(Settings(), messages=script), Prompt("router", "v1", "s"))
    plan, _ = router.route("NVDA?")
    assert plan.agents == ["market", "research"] and plan.tickers == ["NVDA"]
    fmt = script.calls[0]["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["schema"]["additionalProperties"] is False
    assert script.calls[0]["output_config"]["effort"] == "low"


def test_router_rejects_invalid_output() -> None:
    script = Script('{"agents": ["trader"], "tickers": [], "reason": "x"}')
    router = RouterAgent(ClaudeClient(Settings(), messages=script), Prompt("router", "v1", "s"))
    with pytest.raises(ClaudeError, match="RoutePlan"):
        router.route("buy NVDA")


async def test_out_of_scope_runs_no_agents() -> None:
    orch = build(Script(plan_json([])), {"research": ok("r"), "market": ok("m")})
    result = await orch.answer("buy 10 NVDA")
    assert result.text == OUT_OF_SCOPE and not result.parts


async def test_single_agent_returned_as_is() -> None:
    script = Script(plan_json(["market"]))
    result = await build(script, {"market": ok("NVDA 180 USD.")}).answer("price?")
    assert result.text == "NVDA 180 USD." and len(script.calls) == 1


async def test_two_agents_are_merged_with_one_disclaimer() -> None:
    script = Script(plan_json(["research", "market"]), "Merged answer [1].")
    result = await build(script, {"research": ok("news [1]"), "market": ok("180")}).answer("q")
    assert result.text == f"Merged answer [1].\n\n{DISCLAIMER}"
    merge_request = script.calls[1]["messages"][0]["content"]
    assert "## research agent" in merge_request and "## market agent" in merge_request
    assert result.cost_usd is not None and result.cost_usd > 0.002


async def test_one_failure_degrades_gracefully() -> None:
    script = Script(plan_json(["research", "market"]))
    agents = {"research": failing(LookupError("index missing")), "market": ok("NVDA 180.")}
    result = await build(script, agents).answer("q")
    assert result.text.startswith("NVDA 180.") and "research agent could not answer" in result.text
    assert result.errors == {"research": "index missing"}


async def test_all_failures_raise() -> None:
    script = Script(plan_json(["market"]))
    with pytest.raises(ClaudeError, match="No agent could answer"):
        await build(script, {"market": failing(ClaudeError("boom"))}).answer("q")


async def test_unexpected_bug_is_not_swallowed() -> None:
    script = Script(plan_json(["market"]))
    with pytest.raises(ZeroDivisionError):
        await build(script, {"market": failing(ZeroDivisionError())}).answer("q")


def test_prompts_load_and_plan_model() -> None:
    assert "Router" in load_prompt("router", "v1").text
    assert "merge" in load_prompt("synthesis", "v1").text.lower()
    assert RoutePlan(agents=["market"], tickers=[], reason="r").agents == ["market"]
