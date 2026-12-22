# StockResearGenie

A multi-agent stock research assistant built with Claude. Ask a question in plain English
and a router sends it to the right specialist: a **Research** agent that answers from a
local RAG index with citations, a **Market** agent that reads live prices through our own
MCP server, or a **Trade** agent that drafts a **paper** order and waits for your approval.

> Research only, not financial advice. Trading is paper only (a local simulator by default,
> Alpaca paper optional); the app refuses to start with a live trading URL, and no order is
> sent without your explicit approval.

## Architecture

```
  Streamlit UI  --HTTP-->  FastAPI service  -->  Router (structured output)
  (ui/)                    (stockagent/api)           |
                                                      +--> Research agent --> hybrid RAG (Chroma + BM25 + rerank)
   stockagent CLI  ------------------------------->   +--> Market agent  --> MCP client --> yfinance-mcp server
                                                      +--> merge answers (synthesis prompt)

   Trade request --> Trader (proposes) --> code guardrails --> YOU approve --> paper broker --> audit log
   Every Claude call: cost + latency metered, traced to Langfuse (optional), evals replayed in CI
```

## Status

| Release | Adds | Status |
| --- | --- | --- |
| v0.1 | Project foundation, config checks, Claude client, CLI, CI | Done |
| v0.2 | yfinance data, hybrid RAG (ChromaDB + BM25 + rerank), cited answers | Done |
| v0.2.1 | Dev tooling: CLAUDE.md, shared Claude Code settings, reviewer agent | Done |
| v0.3 | Our `yfinance-mcp` server and the Market agent | Done |
| v0.4 | Router agent with structured output, multi-agent orchestration | Done |
| v0.5 | Paper trading (local simulator, Alpaca optional), human approval, guardrails, audit log | Done |
| v0.6 | Langfuse tracing, recorded evals gated in CI | Done |
| v1.0 | FastAPI service, Streamlit UI, Docker Compose | Done |
| v1.1 | Orchestrator rebuilt in LangGraph, side-by-side comparison | Done |

## What to look at (demo script)

Five minutes, in this order, shows the whole project:

1. `stockagent genie "What is NVDA trading at vs its 52-week high?"` - the router picks the
   Market agent, which calls our MCP server. The tool calls and cost are printed.
2. `stockagent genie "Why did NVDA move and how far is it from its 52-week high?"` - two agents
   run in parallel, then a merge step. Citations like `[1]` point to the source passages.
3. `stockagent trade "buy 2 shares of NVDA"` - code guardrails check it, then it waits for your
   `y`. Try `buy 500 NVDA` to see a guardrail block it, and `genie "Buy 10 NVDA"` to see the
   router refuse.
4. `stockagent eval-llm --details` and `stockagent eval-rag --details` - the evals, free to run.
5. `stockagent serve` then open `/docs`, or start the Streamlit UI.

<!-- Add screenshots here once captured: docs/images/ui.png, docs/images/trace.png -->

## Safety model

- **Paper only.** The default broker is a local simulator. Alpaca is optional and only its
  paper host is accepted, checked at startup and again in the broker.
- **Claude proposes, code and a person decide.** Order placement is not a tool the model can
  call. Guardrails (watchlist, size, dollar limit, no short sales, buying power) run before you
  are asked, and the broker accepts only an `Approval` that the approval gate creates after a yes.
- **Everything is logged.** Each proposal, block, approval and fill goes to `data/audit/`.
- **Secrets stay out of git.** Keys live in `.env` (ignored); gitleaks runs in pre-commit and CI.
- **Private by default.** Tracing sends model, tokens, cost and timing only, not your text,
  unless you opt in.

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

# 5. Research your watchlist (v0.2)
uv run stockagent ingest      # download prices, news, earnings into data/raw/
uv run stockagent index       # chunk, embed and index them (first run downloads two small models)
uv run stockagent research "Which stock is closest to its 52-week low?"
uv run stockagent eval-rag --details   # score retrieval on 30 labeled questions, no LLM cost
```

### Run it as a service (v1.0)

```powershell
uv run stockagent genie "Why did NVDA move and how far is it from its 52-week high?"
uv run stockagent trade "buy 2 shares of NVDA"        # asks you to approve; paper money
uv run stockagent serve                               # API on http://127.0.0.1:8000/docs
uv sync --extra ui                                    # once, installs Streamlit
uv run streamlit run ui/streamlit_app.py              # UI on http://localhost:8501
```

Set `STOCKAGENT_API_KEY` in `.env` to require an `X-API-Key` header on every call except
`/health`. Or run both services in containers (needs Docker and your `.env`):

```powershell
docker compose up --build
docker compose run --rm api stockagent ingest         # fill the index inside the volume
docker compose run --rm api stockagent index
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

## How the research pipeline works

```
yfinance -> data/raw/<TICKER>/ (prices.csv, news.json, earnings.json)
         -> chunks (snapshot, one per month, news, earnings)
         -> embeddings (bge-small, local) -> ChromaDB      \
         -> BM25 keyword index                              -> reciprocal rank fusion
                                                            -> rerank (MiniLM cross-encoder, local)
                                                            -> top 6 passages -> Claude -> cited answer
```

- **Snapshot chunk** per ticker holds the 52-week high and low (with dates), distance from
  each, 50 and 200 day averages, returns and the next earnings date, all computed in code.
  Claude reads these numbers; it never calculates them.
- **Hybrid search** because tickers, dates and numbers embed poorly. Vector search finds
  meaning; BM25 finds exact terms; rank fusion merges them.
- **Citations** use Claude's `search_result` blocks. Each passage is sent as a citable source,
  and `[n]` markers in the answer point to the numbered Sources list.
- **Questions that name a stock** (by ticker or company name) search only that stock's chunks.
- **Prompts** live in `prompts/research/v1.md`; `STOCKAGENT_RESEARCH_PROMPT` picks the version.

## Retrieval eval

`stockagent eval-rag` scores four methods (vector only, keyword only, hybrid, hybrid + rerank)
on `evals/datasets/rag.yaml`: 30 questions labeled with the chunk each should return. Metrics
are recall@6 (share of the right chunks found in the top 6) and MRR (how high the first
right chunk ranks; 1.0 means always first). It uses no LLM, so it is free to run. Results
from the author's run (30 questions, top 6):

| Method | Recall@6 | MRR |
| --- | --- | --- |
| vector only | 0.89 | 0.78 |
| keyword (BM25) only | 0.86 | 0.54 |
| hybrid | 0.99 | 0.83 |
| hybrid + rerank | 1.00 | 0.89 |

Hybrid search finds more of the right chunks than either method alone, and the reranker
puts them higher in the list. With only 30 questions the scores are a guide, not proof;
the set grows whenever a bad answer is found.

## LLM evals and tracing

`stockagent eval-llm` scores two Claude-driven steps against labeled cases: the **router**
(which agents should answer, 20 cases) and the **trader** (extract the exact order, and refuse
questions that are not orders, 12 cases). Run `--record` once to save real answers (about three
cents), commit `evals/recordings/`, and from then on every run, including CI, replays them for
free. If a prompt changes, replay fails until you re-record, so prompt edits are always
reviewed. Optional Langfuse tracing records cost, tokens and latency for each Claude call.
Details: [ADR 006](docs/decisions/006-tracing-and-recorded-evals.md).

## Design choices

- **Claude API with our own agent loop**, not a framework. See
  [ADR 001](docs/decisions/001-python-uv-manual-tool-loop.md).
- **One Claude client wrapper** handles model, effort, refusal fallbacks, cost and errors.
- **Haiku 5.5 for development, Opus 5.5 for the demo**, set by `STOCKAGENT_MODEL`.
- **Secrets** live only in a git-ignored `.env`; gitleaks runs in pre-commit and CI.

### Plain SDK vs LangGraph: which is preferred when

Both engines are built and tested here: `stockagent genie --engine graph "..."` runs the
LangGraph version (`uv sync --extra graph` first). Measured comparison:
[docs/langgraph-vs-plain.md](docs/langgraph-vs-plain.md).

| | Plain SDK (default) | LangGraph (`--engine graph`) |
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
  llm/               Claude client wrapper, citations and pricing
  rag/               ingest, chunk, embed, index, retrieve, rerank
  agents/            router, Research, Market, orchestrator (plain + LangGraph), tool loop, wiring
  mcp_client/        toolbox: connects to MCP servers, enforces a tool allowlist
  trading/           guardrails, approval gate, audit log, simulator and Alpaca brokers
  api/               FastAPI app, schemas, pending approvals, HTTP client
  evals/             retrieval eval, LLM evals, record/replay
  observability.py   Langfuse tracing
src/yfinance_mcp/    our MCP server (read-only market data)
ui/                  Streamlit front end (calls only the API)
Dockerfile, compose.yaml   containers for API and UI
  prompts.py         versioned prompt loader
  cli.py             `stockagent` command
prompts/             versioned prompts
CLAUDE.md            rules and commands for Claude Code sessions
.claude/             shared Claude Code settings, reviewer agent, /new-iteration command
evals/datasets/      labeled eval questions
tests/               unit tests (no network)
docs/decisions/      architecture decision records
.github/workflows/   CI
```

## License

MIT
