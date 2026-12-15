"""MCP server: exposes read-only market-data tools over stdio.

Run it with ``python -m yfinance_mcp``. Set ``YFINANCE_MCP_BACKEND=demo`` for fixed
offline data (used by tests). The server can only read prices, it cannot trade.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from yfinance_mcp.service import DemoBackend, MarketDataError, MarketService, YahooBackend


def _call(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Turn expected data errors into a clean tool error the model can read and recover from."""
    try:
        return fn()
    except MarketDataError as exc:
        raise ToolError(str(exc)) from exc


def build_server(service: MarketService | None = None) -> MCPServer:
    if service is None:
        demo = os.environ.get("YFINANCE_MCP_BACKEND") == "demo"
        backend = DemoBackend() if demo else YahooBackend()
        service = MarketService(backend)
    svc = service
    server = MCPServer("yfinance-mcp")

    @server.tool()
    def get_quote(ticker: str) -> dict[str, Any]:
        """Latest price, previous close and currency for one US stock ticker (cached 60s)."""
        return _call(lambda: svc.get_quote(ticker))

    @server.tool()
    def get_price_history(ticker: str, period: str = "1mo") -> dict[str, Any]:
        """Daily closing prices. period is one of 5d, 1mo, 3mo, 6mo, 1y."""
        return _call(lambda: svc.get_price_history(ticker, period))

    @server.tool()
    def get_52w_range(ticker: str) -> dict[str, Any]:
        """52-week high and low, and the percent the latest price is below the high."""
        return _call(lambda: svc.get_52w_range(ticker))

    return server
