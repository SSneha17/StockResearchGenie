# Changelog

## v1.1.0 - LangGraph engine and README polish

- `agents/graph_orchestrator.py`: the orchestrator rebuilt as a LangGraph state graph
  (route, parallel fan-out with `Send`, merge). Same inputs, same `GenieAnswer`
- `STOCKAGENT_ENGINE=plain|graph` and `stockagent genie --engine graph`; the API honours the setting
- Shared `combine()` so both engines merge answers with identical code; `GenieEngine` protocol
- Every orchestrator test scenario runs on both engines (parity); CLI test too
- `docs/langgraph-vs-plain.md`: measured comparison; ADR 008
- README: demo script, safety model, LLM evals and tracing sections
- `langgraph` is an optional extra (`uv sync --extra graph`) and a dev dependency

## v1.0.0 - API, UI and containers

- FastAPI service (`stockagent serve`): `/ask`, `/account`, `/trade`, `/trade/{id}/approve`,
  `/trade/{id}/decline`, `/health`, interactive docs at `/docs`
- Trades over HTTP keep the human gate: `/trade` only prepares an order; approval is a separate
  call, single use, expires after 10 minutes
- Optional `STOCKAGENT_API_KEY` (checked in constant time) for every route except `/health`
- Streamlit UI (`ui/streamlit_app.py`) that talks only to the API
- `Dockerfile` (non-root, locked dependencies) and `compose.yaml` (API + UI, data volume,
  ports bound to localhost)
- Trade flow split into `prepare` / `execute` / `decline`; the terminal command uses the same code
- Research retriever is loaded once per process, not per request
- 11 new tests including a real MCP subprocess start; ADR 007

## v0.6.0 - Tracing and recorded evals

- Langfuse tracing (`observability.py`): one trace per `genie`/`market`/`research`/`trade` run,
  one generation per Claude call with model, effort, tokens, cache reads, cost and latency.
  Off without keys. Prompts and answers are not sent unless `STOCKAGENT_TRACE_CONTENT=true`
- Record/replay (`evals/recording.py`): `eval-llm --record` saves real responses (dollar cap);
  replay is free. A changed prompt or model changes the request hash and fails loudly
- Eval suites: router choice (20 cases) and trade-intent extraction (12 cases)
- `stockagent eval-llm [--suite router|trade|all] [--record] [--min-score 0.85] [--details]`
- `tests/evals/test_recorded_evals.py` gates CI at 85% once recordings are committed
- 17 new offline tests; ADR 006

## v0.5.1 - Local paper broker (no Alpaca account needed)

- `SimulatedBroker`: cash and positions in `data/paper/account.json`, fills at the price you
  approved. Free, offline, no keys. Now the default (`STOCKAGENT_BROKER=sim`)
- Alpaca is optional: set `STOCKAGENT_BROKER=alpaca` plus paper keys
- Same guardrails, approval token and audit log for both brokers
- Start cash via `STOCKAGENT_SIM_CASH` (default 100000)

## v0.5.0 - Paper trading with human approval

- `stockagent trade "buy 2 NVDA"`: Trader agent extracts a structured order (it only proposes),
  code guardrails check it, you approve or decline at a prompt (default No), then it is sent
- Guardrails: watchlist only, max shares, max dollar value, no short sales, buying power
- `Approval` token: the broker refuses any order without a matching human approval, and the
  token cannot be created outside the approval gate
- Alpaca broker over HTTPS, paper host enforced twice (settings and broker)
- Audit log `data/audit/orders.jsonl`: proposed, blocked, approved, declined, submitted, failed
- `stockagent account`: read-only paper account and positions
- Limits in `.env`: `STOCKAGENT_MAX_ORDER_QTY`, `STOCKAGENT_MAX_ORDER_USD`
- 19 new offline tests; ADR 005

## v0.4.0 - Router and orchestrator

- `agents/router.py` + `prompts/router/v1.md`: Router returns a schema-validated `RoutePlan`
  (which agents, tickers, reason) using structured outputs
- `agents/orchestrator.py`: runs the chosen agents in parallel, merges two answers with a
  synthesis prompt (`prompts/synthesis/v1.md`), survives one agent failing, refuses trade requests
- `agents/wiring.py`: the one place that builds all agents; Research loads lazily
- `ClaudeClient.ask_structured()`: JSON constrained by a Pydantic model, validated again
- CLI: `stockagent genie "..."` (add `--demo` for offline market data)
- 10 new offline tests; ADR 004

## v0.3.0 - MCP server and Market agent

- `src/yfinance_mcp/`: our own MCP server with three read-only tools (`get_quote`,
  `get_price_history`, `get_52w_range`), ticker validation and a 60-second quote cache
- `stockagent/mcp_client/`: toolbox that starts the server over stdio, lists its tools and
  only lets Claude call tools on an allowlist
- `agents/loop.py`: hand-written tool loop, 8-turn limit, cost added up across turns
- `agents/market.py` and `prompts/market/v1.md`: Market agent answers prices from tools only
- `ClaudeClient.chat()`: one tool-conversation turn, replays Claude's blocks unchanged
- CLI: `stockagent market "..."` (add `--demo` for offline data) and `stockagent mcp-tools`
- 19 new offline tests, including a real stdio subprocess run
- ADR 003: why we built our own MCP server

## v0.2.1 - Dev tooling

- `CLAUDE.md`: commands, layout, rules and release process for Claude Code sessions
- `.claude/settings.json`: allows pytest, ruff, mypy and read-only git; denies reading `.env`
  and force pushes
- `.claude/agents/code-reviewer.md`: read-only reviewer that checks changes against the rules
- `.claude/commands/new-iteration.md`: `/new-iteration` runs the release process
- Personal files (`.claude/settings.local.json`, `CLAUDE.local.md`) are git-ignored

## v0.2.0 - Data and RAG

- `stockagent ingest`: prices (2 years), news and earnings from yfinance into `data/raw/`
- Price stats computed in code: 52-week range with dates, 50/200 day averages, returns
- Chunking into snapshot, monthly, news and earnings chunks with stable ids
- Local embeddings (bge-small) in ChromaDB, BM25 keyword search, reciprocal rank fusion,
  local cross-encoder rerank
- Research agent answering with Claude `search_result` citations; inline `[n]` markers
- Versioned prompt files (`prompts/research/v1.md`)
- `stockagent eval-rag`: 30 labeled questions, recall@k and MRR for four retrieval methods
- ADR 002: retrieval design

## v0.1.0 - Foundation

- Project skeleton with uv, ruff, mypy (strict) and pytest
- Settings from `.env` with startup checks (Alpaca paper URL only, valid effort, watchlist)
- `ClaudeClient` wrapper: model and effort from config, cached system prompt, refusal
  fallbacks on supported models, cost per call, friendly errors
- `stockagent ask` CLI that prints the answer and its cost
- CI on GitHub Actions: lint, format, types, tests, gitleaks secret scan
- Pre-commit hooks, `.env.example`, ADR 001
