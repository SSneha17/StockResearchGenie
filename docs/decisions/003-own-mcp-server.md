# ADR 003: Build our own MCP server, call it through a small toolbox

Status: accepted (v0.3)

## Context

The Market agent needs live prices. Options: call yfinance directly from the agent, use a
community MCP server, or write our own MCP server. The goal of the project includes showing
MCP, and later the Alpaca paper-trading tools (v0.5) must sit behind a controlled boundary.

## Decision

- **Own server** (`src/yfinance_mcp/`) with three read-only tools. Logic lives in a plain
  `MarketService` class (validation, 60s cache, 52-week percentages computed in code); the MCP
  layer only exposes it. A `demo` backend gives fixed numbers for offline tests.
- **Stdio transport.** The app starts the server as a subprocess. No ports, no auth to manage.
- **Toolbox with an allowlist.** Claude only sees tools named in `MARKET_TOOLS`; a call to any
  other name is refused before it reaches the server. This is the same gate v0.5 uses to keep
  order tools away from every agent except the approved path.
- **Tool errors are results, not crashes.** Invalid input comes back as `is_error` text so
  Claude can fix its call.
- **Hand-written tool loop** (8-turn cap, cost summed across turns), consistent with ADR 001.
- **Pinned `mcp>=2.3,<3`.** v2 renamed `FastMCP` to `MCPServer`; the pin avoids a surprise.

## Consequences

- yfinance is unofficial and can lag or break; the service isolates it behind one interface.
- Each agent run starts a subprocess (about a second). Fine for a demo; a long-lived server
  over HTTP is the production alternative, covered in v1.0.
