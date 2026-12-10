# StockResearGenie

A multi-agent stock research assistant built with Claude. Ask a question in plain English
and a router sends it to the right specialist: a **Research** agent that answers from a
local RAG index with citations, a **Market** agent that reads live prices through our own
MCP server, or a **Trade** agent that drafts a **paper** order and waits for your approval.

> Research only, not financial advice. Trading uses Alpaca paper accounts only; the app
> refuses to start with a live trading URL.

## Status

| Release | Adds | Status |
| --- | --- | --- |
| v0.1 | Project foundation, config checks, Claude client, CLI, CI | Done |
| v0.2 | yfinance data, hybrid RAG (ChromaDB + BM25 + rerank), cited answers | Next |
| v0.3 | Our `yfinance-mcp` server and the Market agent | Planned |
| v0.4 | Router agent with structured output, multi-agent orchestration | Planned |
| v0.5 | Alpaca paper trading via MCP, human approval, guardrails | Planned |
| v0.6 | Langfuse tracing, eval suite and reports in CI | Planned |
| v1.0 | FastAPI service, Streamlit UI, Docker Compose | Planned |
| v1.1 | Orchestrator rebuilt in LangGraph, side-by-side comparison | Planned |

## Quick start (Windows PowerShell)

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```powershell
# 1. Install uv (once)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# 2. Install dependencies
uv sync

# 3. Configure
Copy-Item .env.example .env
# Then either sign in with your Claude Console account:  ant auth login
# or put an API key from console.anthropic.com in .env as ANTHROPIC_API_KEY

# 4. Ask something
uv run stockagent ask "In two sentences, what does a 52-week high tell an investor?"
```

On macOS or Linux, use `cp .env.example .env` and the same `uv` commands.

## Development

```powershell
uv run pre-commit install   # lint, format, type check and secret scan on every commit
uv run ruff check .
uv run ruff format .
uv run mypy
uv run pytest
```

Tests never call the Claude API: they use a fake client, so CI is free and deterministic.

## Design choices

- **Claude API with our own agent loop**, not a framework. See
  [ADR 001](docs/decisions/001-python-uv-manual-tool-loop.md).
- **One Claude client wrapper** handles model, effort, refusal fallbacks, cost and errors.
- **Haiku 5.5 for development, Opus 5.5 for the demo**, set by `STOCKAGENT_MODEL`.
- **Secrets** live only in a git-ignored `.env`; gitleaks runs in pre-commit and CI.

### Plain SDK vs LangGraph: which is preferred when

| | Plain SDK (this repo, v1.0) | LangGraph (v1.1) |
| --- | --- | --- |
| Best for | Short, clear flows; high traffic; strict latency, cost or security review | Many steps, long human approval pauses, recovery after crashes |
| Approval pause | Our code stops on `place_order` and asks | Built-in `interrupt` saves state and resumes later |
| State and resume | We write it | Built in |
| Debugging | Every line is ours and visible | Some behavior lives inside the framework |
| Dependencies | Only the `anthropic` SDK | Adds LangGraph and its upgrades |
| Common in companies | Strong engineering teams and simple, critical paths | Complex, stateful agent workflows |

Rule of thumb: start with the plain SDK, and add a framework when state, pauses or
branching become hard to manage by hand.

## Project layout

```
src/stockagent/      application package
  config.py          settings and startup checks
  llm/               Claude client wrapper and pricing
  cli.py             `stockagent` command
tests/               unit tests (no network)
docs/decisions/      architecture decision records
.github/workflows/   CI
```

## License

MIT
