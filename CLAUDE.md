# StockResearGenie

Multi-agent stock research assistant (Python 3.12, `anthropic` SDK, RAG, MCP). Research
only, not financial advice. Built in small releases; each release is one GitHub push with a
tag. Design plan: see `docs/decisions/` and `README.md`.

## Commands (run from the repo root, always through `uv run`)

- `uv sync` install dependencies from `uv.lock`
- `uv run pytest` all tests (fake data and fake Claude: free, offline)
- `uv run ruff check .` and `uv run ruff format .` lint and format
- `uv run mypy` strict type check of `src/`
- `uv run stockagent ingest | index | research "..." | eval-rag` the app (see `docs/COMMANDS.md`)

Before saying a change is done, run pytest, ruff check, ruff format --check and mypy. All
four must pass.

## Layout

- `src/stockagent/cli.py` entry point (Typer). Keep it thin: wiring and printing only.
- `src/stockagent/config.py` all settings and startup checks (reads `.env`)
- `src/stockagent/llm/` the Claude client wrapper, citations, pricing
- `src/stockagent/rag/` ingest, chunk, embed, index, retrieve, rerank
- `src/stockagent/agents/` one file per agent (prompt name, tools, output type); `loop.py` is the shared tool loop, `router.py` picks agents, `orchestrator.py` runs them, `wiring.py` builds them
- `src/stockagent/mcp_client/` toolbox: connects to MCP servers, enforces the tool allowlist
- `src/stockagent/trading/` models, guardrails, approval gate + audit log, Alpaca paper broker, trade service. Orders need an `Approval`; never add a path that skips it
- `src/stockagent/observability.py` Langfuse tracing (no-op without keys, metadata only by default)
- `src/stockagent/evals/` RAG eval, LLM evals, record/replay. Recordings live in `evals/recordings/`; re-record after changing a prompt
- `agents/graph_orchestrator.py` LangGraph twin of `orchestrator.py`. Behaviour must stay identical: change `combine()` or both engines, and keep the parity tests green
- `src/stockagent/api/` FastAPI app (`create_app`), `ui/streamlit_app.py` calls only the API client. Never add an endpoint that places an order without the approve step
- `src/yfinance_mcp/` our MCP server (read-only market data); run with `python -m yfinance_mcp`
- `src/stockagent/evals/` eval runners; labeled data in `evals/datasets/`
- `prompts/<name>/<version>.md` versioned prompts. Never put prompt text in Python.
- `tests/unit/` tests; fixtures in `tests/rag_fixtures.py` and `tests/fakes.py`
- `docs/decisions/` one short ADR per big choice. Add one when you make such a choice.

## Rules

1. **Only `llm/client.py` imports `anthropic`.** Every Claude call goes through
   `ClaudeClient` so model, effort, fallbacks, cost and errors stay consistent.
2. **Paper trading only.** `ALPACA_BASE_URL` must be the Alpaca paper host; config refuses
   anything else. Never weaken that check. No order is placed without human approval
   (from v0.5).
3. **No secrets in code, tests or docs.** Keys live in the git-ignored `.env`. Do not read,
   print or commit `.env`.
4. **Numbers are computed in code, not by the model.** Stats go into chunks; Claude quotes
   them.
5. **Tests never hit the network or the paid API.** Use `FakeMessages`, `FakeSource` and
   `HashEmbedder`. Live checks are run by hand.
6. **Types at every edge.** `mypy --strict` must pass. Use dataclasses or Pydantic models,
   not loose dicts, between modules.
7. **Errors:** catch specific exceptions. Tool or API failures become clear messages, not
   stack traces, for the user.
8. **One concern per change.** Prefer small edits. Do not refactor unrelated code.

## Release process

For each iteration: work on the planned scope only, add tests, update `README.md`,
`CHANGELOG.md` and `docs/COMMANDS.md`, bump the version in `pyproject.toml` and
`src/stockagent/__init__.py`, run the four checks, then commit, tag `vX.Y.Z` and push.
The `/new-iteration` command lists these steps.

## Personal notes

Put personal preferences in `CLAUDE.local.md` (git-ignored), not here.
