"""Router agent: reads a question and picks which specialist agents should answer it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from stockagent.llm import ClaudeClient, ClaudeReply
from stockagent.prompts import Prompt

AgentName = Literal["research", "market"]


class RoutePlan(BaseModel):
    """What the router returns. The API enforces this shape, then we validate it again."""

    agents: list[AgentName] = Field(description="Specialists to run. Empty if out of scope.")
    tickers: list[str] = Field(description="Upper-case tickers in the question.")
    reason: str = Field(description="One short sentence on why.")


class RouterAgent:
    def __init__(self, claude: ClaudeClient, prompt: Prompt) -> None:
        self._claude = claude
        self._prompt = prompt

    def route(self, question: str) -> tuple[RoutePlan, ClaudeReply]:
        plan, reply = self._claude.ask_structured(
            question, RoutePlan, system=self._prompt.text, effort="low"
        )
        # Keep order, drop duplicates, so the plan is safe to run as given.
        plan.agents = list(dict.fromkeys(plan.agents))
        plan.tickers = [t.upper() for t in plan.tickers]
        return plan, reply
