"""Orchestrator: route the question, run the chosen agents in parallel, merge the answers.

If one agent fails, the other's answer is still returned with a note, so a missing index or a
Yahoo outage does not take down the whole reply.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from stockagent.agents.router import RoutePlan, RouterAgent
from stockagent.llm import ClaudeClient, ClaudeError
from stockagent.prompts import Prompt

DISCLAIMER = "Research and market data only, not financial advice."
OUT_OF_SCOPE = (
    "I can answer questions about your watchlist stocks: news, earnings, prices and 52-week "
    'ranges. To trade, use `stockagent trade "..."`: it asks for your approval first.'
)


@dataclass(frozen=True)
class AgentOutput:
    text: str
    cost_usd: float | None


class GenieEngine(Protocol):
    """What the CLI and API need from an orchestration engine (plain or LangGraph)."""

    async def answer(self, question: str) -> GenieAnswer: ...


# An agent, as the orchestrator sees it: a question in, an output out.
AgentFn = Callable[[str], Awaitable[AgentOutput]]


@dataclass
class GenieAnswer:
    text: str
    plan: RoutePlan
    parts: dict[str, str] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    cost_usd: float | None = 0.0


# Failures an agent may report without taking the whole answer down. Anything else is a bug.
AGENT_ERRORS = (ClaudeError, LookupError, RuntimeError, OSError)


async def combine(
    claude: ClaudeClient,
    synthesis_prompt: Prompt,
    question: str,
    parts: dict[str, str],
    errors: dict[str, str],
) -> tuple[str, float | None]:
    """Turn the agents' answers into the final text. Shared by every orchestration engine.

    Returns the text and the extra cost of the merge call (0 when nothing was merged).
    """
    if not parts:
        failed = "; ".join(f"{n}: {e}" for n, e in errors.items())
        raise ClaudeError(f"No agent could answer. {failed}")

    if len(parts) == 1:
        # A single agent's text already ends with its own disclaimer.
        text = next(iter(parts.values()))
        for failed_name, error in errors.items():
            text += f"\n\nNote: the {failed_name} agent could not answer ({error})."
        return text, 0.0

    merged = "\n\n".join(f"## {n} agent\n{t}" for n, t in parts.items())
    reply = await asyncio.to_thread(
        claude.ask,
        f"Question: {question}\n\nAgent answers:\n{merged}",
        system=synthesis_prompt.text,
        effort="low",
    )
    return f"{reply.text}\n\n{DISCLAIMER}", reply.cost_usd


def _add(total: float | None, extra: float | None) -> float | None:
    return None if total is None or extra is None else total + extra


class Orchestrator:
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

    async def answer(self, question: str) -> GenieAnswer:
        plan, route_reply = await asyncio.to_thread(self._router.route, question)
        result = GenieAnswer(text="", plan=plan, cost_usd=route_reply.cost_usd)
        if not plan.agents:
            result.text = OUT_OF_SCOPE
            return result

        outputs = await asyncio.gather(
            *(self._agents[name](question) for name in plan.agents), return_exceptions=True
        )
        for agent_name, output in zip(plan.agents, outputs, strict=True):
            if isinstance(output, AgentOutput):
                result.parts[agent_name] = output.text
                result.cost_usd = _add(result.cost_usd, output.cost_usd)
            elif isinstance(output, AGENT_ERRORS):
                result.errors[agent_name] = str(output)
            else:
                raise output  # a real bug: do not hide it

        text, extra = await combine(
            self._claude, self._synthesis, question, result.parts, result.errors
        )
        result.text = text
        result.cost_usd = _add(result.cost_usd, extra)
        return result
