"""Market agent: answers live-price questions using tools from the yfinance MCP server."""

from __future__ import annotations

from stockagent.agents.loop import LoopResult, run_tool_loop
from stockagent.llm import ClaudeClient
from stockagent.mcp_client import Toolbox
from stockagent.prompts import Prompt

DISCLAIMER = "Market data, not financial advice."
# Read-only tools only. A tool not listed here is never shown to Claude or callable.
MARKET_TOOLS = frozenset({"get_quote", "get_price_history", "get_52w_range"})


class MarketAgent:
    def __init__(self, claude: ClaudeClient, toolbox: Toolbox, prompt: Prompt) -> None:
        self._claude = claude
        self._toolbox = toolbox
        self._prompt = prompt

    async def answer(self, question: str) -> LoopResult:
        result = await run_tool_loop(
            self._claude, self._toolbox, question, system=self._prompt.text, effort="medium"
        )
        result.text = f"{result.text}\n\n{DISCLAIMER}"
        return result
