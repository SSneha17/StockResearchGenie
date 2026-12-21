"""Builds the orchestrator from settings. The only place that knows every agent."""

from __future__ import annotations

import asyncio

from stockagent.agents.market import MarketAgent
from stockagent.agents.orchestrator import AgentOutput, Orchestrator
from stockagent.agents.research import ResearchAgent
from stockagent.agents.router import RouterAgent
from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from stockagent.mcp_client import Toolbox
from stockagent.prompts import load_prompt


def build_orchestrator(settings: Settings, toolbox: Toolbox) -> Orchestrator:
    claude = ClaudeClient(settings)

    async def research(question: str) -> AgentOutput:
        # Opened lazily: market-only questions never load the embedding models.
        from stockagent.rag.pipeline import open_retriever

        def run() -> AgentOutput:
            agent = ResearchAgent(
                open_retriever(settings),
                claude,
                load_prompt("research", settings.research_prompt_version),
                settings.watchlist,
            )
            answer = agent.answer(question)
            return AgentOutput(answer.text, answer.reply.cost_usd)

        return await asyncio.to_thread(run)

    market_agent = MarketAgent(claude, toolbox, load_prompt("market", "v1"))

    async def market(question: str) -> AgentOutput:
        result = await market_agent.answer(question)
        return AgentOutput(result.text, result.cost_usd)

    return Orchestrator(
        RouterAgent(claude, load_prompt("router", "v1")),
        {"research": research, "market": market},
        claude,
        load_prompt("synthesis", "v1"),
    )
