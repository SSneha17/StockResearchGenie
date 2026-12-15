"""Toolbox: connects to an MCP server and offers its tools to Claude.

Two safety rules live here. Only tools on the allowlist are shown to Claude, and a call to
any other name is refused without reaching the server. Tool failures come back as results
with ``is_error`` so the model can read the message and correct itself.
"""

from __future__ import annotations

import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass
from types import TracebackType
from typing import Any

from mcp import Client, StdioServerParameters
from mcp.types import TextContent


@dataclass(frozen=True)
class ToolResult:
    text: str
    is_error: bool = False


class Toolbox:
    def __init__(self, server: Any, allowed: frozenset[str]) -> None:
        """``server`` is anything ``mcp.Client`` accepts: stdio parameters, or an in-process
        server object for tests."""
        self._server = server
        self._allowed = allowed
        self._stack = AsyncExitStack()
        self._client: Client | None = None
        self._definitions: list[dict[str, Any]] = []

    async def __aenter__(self) -> Toolbox:
        client = await self._stack.enter_async_context(Client(self._server))
        self._client = client
        listed = await client.list_tools()
        self._definitions = [
            {"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
            for t in listed.tools
            if t.name in self._allowed
        ]
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._stack.aclose()
        self._client = None

    @property
    def definitions(self) -> list[dict[str, Any]]:
        """Tool definitions in the shape the Anthropic API expects."""
        return list(self._definitions)

    @property
    def names(self) -> list[str]:
        return [d["name"] for d in self._definitions]

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        if self._client is None:
            raise RuntimeError("Toolbox is not open. Use `async with`.")
        if name not in self.names:
            return ToolResult(f"Tool {name!r} is not available.", is_error=True)
        result = await self._client.call_tool(name, arguments)
        text = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
        return ToolResult(text or "(empty result)", is_error=bool(result.is_error))


def stdio_toolbox(allowed: frozenset[str], *, demo: bool = False) -> Toolbox:
    """Start our own yfinance-mcp server as a subprocess. ``demo`` uses fixed offline data."""
    env = {"YFINANCE_MCP_BACKEND": "demo"} if demo else None
    params = StdioServerParameters(command=sys.executable, args=["-m", "yfinance_mcp"], env=env)
    return Toolbox(params, allowed)
