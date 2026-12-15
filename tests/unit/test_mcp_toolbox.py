from __future__ import annotations

import pytest

from stockagent.agents.market import MARKET_TOOLS
from stockagent.mcp_client import Toolbox, stdio_toolbox
from yfinance_mcp.server import build_server
from yfinance_mcp.service import DemoBackend, MarketService

pytestmark = pytest.mark.anyio


def _server():  # type: ignore[no-untyped-def]
    return build_server(MarketService(DemoBackend()))


async def test_lists_only_allowed_tools_in_anthropic_shape() -> None:
    async with Toolbox(_server(), frozenset({"get_quote"})) as box:
        assert box.names == ["get_quote"]
        definition = box.definitions[0]
        assert set(definition) == {"name", "description", "input_schema"}
        assert definition["input_schema"]["required"] == ["ticker"]


async def test_call_returns_text_and_blocks_disallowed_tools() -> None:
    async with Toolbox(_server(), frozenset({"get_quote"})) as box:
        ok = await box.call("get_quote", {"ticker": "nvda"})
        assert not ok.is_error and '"price": 180.0' in ok.text
        blocked = await box.call("get_52w_range", {"ticker": "NVDA"})
        assert blocked.is_error and "not available" in blocked.text


async def test_tool_errors_come_back_as_error_results() -> None:
    async with Toolbox(_server(), MARKET_TOOLS) as box:
        bad = await box.call("get_quote", {"ticker": "bad!!"})
        assert bad.is_error and "Invalid ticker" in bad.text


async def test_call_before_open_raises() -> None:
    with pytest.raises(RuntimeError):
        await Toolbox(_server(), MARKET_TOOLS).call("get_quote", {"ticker": "NVDA"})


async def test_real_stdio_subprocess_end_to_end() -> None:
    """Starts `python -m yfinance_mcp` for real, with offline demo data."""
    async with stdio_toolbox(MARKET_TOOLS, demo=True) as box:
        assert sorted(box.names) == ["get_52w_range", "get_price_history", "get_quote"]
        result = await box.call("get_52w_range", {"ticker": "MSFT"})
        assert not result.is_error and "pct_below_high" in result.text
