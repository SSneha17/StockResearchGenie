"""The same orchestrator built as a LangGraph state graph (v1.1), for comparison.

    START -> route -+-> run_agent (one per chosen agent, in parallel) -> merge -> END
                    +-> out_of_scope -> END

It returns the same ``GenieAnswer`` as the plain-Python ``Orchestrator`` and reuses the router,
the agents and ``combine``, so the only difference is how the steps are wired together.
Needs the optional extra: ``uv sync --extra graph``.
"""

from __future__ import annotations

import asyncio
import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from stockagent.agents.orchestrator import (
    AGENT_ERRORS,
    OUT_OF_SCOPE,
    AgentFn,
    AgentOutput,
    GenieAnswer,
    _add,
    combine,
)
from stockagent.agents.router import RoutePlan, RouterAgent
from stockagent.llm import ClaudeClient
from stockagent.prompts import Prompt


def _merge_dicts(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    return {**left, **right}


class State(TypedDict, total=False):
    question: str
    name: str  # set only on the per-agent payloads sent by fan_out
    plan: RoutePlan
    # Parallel branches write to these; the reducers say how the writes are combined.
    parts: Annotated[dict[str, str], _merge_dicts]
    errors: Annotated[dict[str, str], _merge_dicts]
    costs: Annotated[list[float | None], operator.add]
    text: str


class GraphOrchestrator:
    def __init__(
        self,
        router: RouterAgent,
        agents: dict[str, AgentFn],
        claude: ClaudeClient,
        synthesis_prompt: Prompt,
    ) -> None:
        self._router = router
        self._agents = agents
        self._claude = claude
        self._synthesis = synthesis_prompt
        self._graph = self._build()

    def _build(self) -> Any:
        async def route(state: State) -> State:
            plan, reply = await asyncio.to_thread(self._router.route, state["question"])
            return {"plan": plan, "costs": [reply.cost_usd]}

        def fan_out(state: State) -> list[Send] | str:
            plan = state["plan"]
            if not plan.agents:
                return "out_of_scope"
            return [
                Send("run_agent", {"question": state["question"], "name": n}) for n in plan.agents
            ]

        async def run_agent(payload: State) -> State:
            name = payload["name"]
            try:
                output: AgentOutput = await self._agents[name](payload["question"])
            except AGENT_ERRORS as exc:
                return {"errors": {name: str(exc)}}
            return {"parts": {name: output.text}, "costs": [output.cost_usd]}

        async def merge(state: State) -> State:
            # Branches finish in any order; restore the router's order so output is stable.
            order = state["plan"].agents
            parts: dict[str, str] = {
                n: state["parts"][n] for n in order if n in state.get("parts", {})
            }
            errors = state.get("errors", {})
            text, extra = await combine(
                self._claude, self._synthesis, state["question"], parts, errors
            )
            return {"text": text, "costs": [extra]}

        def out_of_scope(state: State) -> State:
            return {"text": OUT_OF_SCOPE}

        graph = StateGraph(State)
        graph.add_node("route", route)
        # run_agent receives a Send payload, which mypy cannot tie to the graph state type.
        graph.add_node("run_agent", run_agent)  # type: ignore[arg-type]
        graph.add_node("merge", merge)
        graph.add_node("out_of_scope", out_of_scope)
        graph.add_edge(START, "route")
        graph.add_conditional_edges("route", fan_out, ["run_agent", "out_of_scope"])
        graph.add_edge("run_agent", "merge")
        graph.add_edge("merge", END)
        graph.add_edge("out_of_scope", END)
        return graph.compile()

    async def answer(self, question: str) -> GenieAnswer:
        state: State = await self._graph.ainvoke({"question": question})
        total: float | None = 0.0
        for cost in state.get("costs", []):
            total = _add(total, cost)
        plan = state["plan"]
        return GenieAnswer(
            text=state["text"],
            plan=plan,
            parts={n: state["parts"][n] for n in plan.agents if n in state.get("parts", {})},
            errors=state.get("errors", {}),
            cost_usd=total,
        )
