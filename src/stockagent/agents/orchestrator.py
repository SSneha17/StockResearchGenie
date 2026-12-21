"""Orchestrator: route the question, run the chosen agents in parallel, merge the answers.

If one agent fails, the other's answer is still returned with a note, so a missing index or a
Yahoo outage does not take down the whole reply.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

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


# An agent, as the orchestrator sees it: a question in, an output out.
AgentFn = Callable[[str], Awaitable[AgentOutput]]


@dataclass
class GenieAnswer:
    text: str
    plan: RoutePlan
    parts: dict[str, str] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    cost_usd: float | None = 0.0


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
            elif isinstance(output, (ClaudeError, LookupError, RuntimeError, OSError)):
                result.errors[agent_name] = str(output)
            else:
                raise output  # a real bug: do not hide it

        if not result.parts:
            failed = "; ".join(f"{n}: {e}" for n, e in result.errors.items())
            raise ClaudeError(f"No agent could answer. {failed}")

        if len(result.parts) == 1:
            # A single agent's text already ends with its own disclaimer.
            result.text = next(iter(result.parts.values()))
            for failed, error in result.errors.items():
                result.text += f"\n\nNote: the {failed} agent could not answer ({error})."
            return result

        merged = "\n\n".join(f"## {n} agent\n{t}" for n, t in result.parts.items())
        reply = await asyncio.to_thread(
            self._claude.ask,
            f"Question: {question}\n\nAgent answers:\n{merged}",
            system=self._synthesis.text,
            effort="low",
        )
        result.text = reply.text
        result.cost_usd = _add(result.cost_usd, reply.cost_usd)
        result.text += f"\n\n{DISCLAIMER}"
        return result
