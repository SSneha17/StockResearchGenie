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
| v0.2 | yfinance data, hybrid RAG (ChromaDB + BM25 + rerank), cited answers | Done |
| v0.2.1 | Dev tooling: CLAUDE.md, shared Claude Code settings, reviewer agent | Done |
| v0.3 | Our `yfinance-mcp` server and the Market agent | Done |
| v0.4 | Router agent with structured output, multi-agent orchestration | Done |
| v0.5 | Paper trading (local simulator, Alpaca optional), human approval, guardrails, audit log | Done |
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

# 5. Research your watchlist (v0.2)
uv run stockagent ingest      # download prices, news, earnings into data/raw/
uv run stockagent index       # chunk, embed and index them (first run downloads two small models)
uv run stockagent research "Which stock is closest to its 52-week low?"
uv run stockagent eval-rag --details   # score retrieval on 30 labeled questions, no LLM cost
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
  llm/               Claude client wrapper, citations and pricing
  rag/               ingest, chunk, embed, index, retrieve, rerank
  agents/            Research agent (more agents arrive in later releases)
  evals/             retrieval eval runner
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
