from __future__ import annotations

from typer.testing import CliRunner

from stockagent.cli import app

runner = CliRunner()


def test_mcp_tools_lists_three_tools() -> None:
    result = runner.invoke(app, ["mcp-tools"])
    assert result.exit_code == 0
    for name in ("get_quote", "get_price_history", "get_52w_range"):
        assert name in result.output
