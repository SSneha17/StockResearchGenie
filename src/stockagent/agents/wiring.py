"""Builds the orchestrator from settings. The only place that knows every agent."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import partial

from stockagent.agents.market import MarketAgent
from stockagent.agents.orchestrator import AgentFn, AgentOutput, GenieEngine, Orchestrator
from stockagent.agents.research import ResearchAgent
from stockagent.agents.router import RouterAgent
from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from stockagent.mcp_client import Toolbox
from stockagent.prompts import load_prompt
from stockagent.rag.retrieve import HybridRetriever
from stockagent.trading.approval import ApprovalGate, AuditLog
from stockagent.trading.factory import make_broker
from stockagent.trading.service import TradeService, quote_price


def build_orchestrator(settings: Settings, toolbox: Toolbox) -> GenieEngine:
    claude = ClaudeClient(settings)

    retriever_cache: list[HybridRetriever] = []

    async def research(question: str) -> AgentOutput:
        # Opened lazily and once: market-only questions never load the embedding models,
        # and a long-running API does not reload them per request.
        from stockagent.rag.pipeline import open_retriever

        def run() -> AgentOutput:
            if not retriever_cache:
                retriever_cache.append(open_retriever(settings))
            agent = ResearchAgent(
                retriever_cache[0],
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

    router = RouterAgent(claude, load_prompt("router", "v1"))
    agents: dict[str, AgentFn] = {"research": research, "market": market}
    synthesis = load_prompt("synthesis", "v1")
    if settings.engine == "graph":
        # Imported here so the plain engine works without the optional langgraph install.
        from stockagent.agents.graph_orchestrator import GraphOrchestrator

        return GraphOrchestrator(router, agents, claude, synthesis)
    return Orchestrator(router, agents, claude, synthesis)


def build_trade_service(
    settings: Settings, toolbox: Toolbox, ask: Callable[[str], bool], audit: AuditLog
) -> TradeService:
    """The trade flow. ``ask`` is how a person is asked at the terminal (unused by the API,
    which asks through its approve endpoint)."""
    return TradeService(
        settings,
        ClaudeClient(settings),
        load_prompt("trader", "v1"),
        make_broker(settings),
        partial(quote_price, toolbox.call),
        ApprovalGate(ask, audit),
        audit,
    )
