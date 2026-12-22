# Command cheat sheet

All commands run in PowerShell from the project folder
(`C:\Users\sneha\DATA\Personal\Study\AI\PROJECTS\StockResearGenie`). `uv run` runs a command
inside the project's own Python environment, so you never activate anything by hand.

## One-time setup

| Command | What it does |
| --- | --- |
| `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` | Installs `uv`, the package manager. |
| `uv sync` | Creates `.venv` (Python 3.12, from `.python-version`) and installs the exact versions in `uv.lock`. |
| `Copy-Item .env.example .env` | Creates your private settings file. `.env` is git-ignored. Never commit it. |
| `ant auth login` | Signs in to your Claude Console account in the browser. Skip it if you put `ANTHROPIC_API_KEY` in `.env`. |
| `uv run pre-commit install` | Runs lint, format, type and secret checks automatically before each commit. |

## Copy-paste version with explanations

Every line says what it does and why you run it. Run top to bottom for a fresh start;
after that you only need the "daily use" lines.

```powershell
# ---------- ONE-TIME SETUP ----------

# Go to the project folder. Every command below runs from here.
cd "C:\Users\sneha\DATA\Personal\Study\AI\PROJECTS\StockResearGenie"

# Install the libraries into a private .venv, using the exact versions in uv.lock.
# Why: everyone (you, CI, me) gets identical versions, so "works on my machine" bugs disappear.
uv sync

# Make your private settings file from the template.
# Why: .env holds your keys and choices. It is git-ignored so it never reaches GitHub.
Copy-Item .env.example .env

# Sign in to Claude (opens the browser). Skip if you put ANTHROPIC_API_KEY in .env.
# Why: the app needs credentials to call Claude, and API calls bill to your Console credits.
ant auth login

# Turn on automatic checks before every commit (lint, format, types, secret scan).
# Why: catches mistakes and leaked keys before they are saved to git history.
uv run pre-commit install

# ---------- DAILY USE ----------

# Smoke test: ask Claude one question. Prints the answer and what the call cost.
# Why: proves your credentials, model setting and internet connection all work.
uv run stockagent ask "In two sentences, what does a 52-week high tell an investor?"

# Download prices, news and earnings for the watchlist into data/raw/.
# Why: this is the raw material for research. Needs internet, costs nothing, no Claude.
uv run stockagent ingest

# Turn the saved files into a searchable index (chunk, embed, store in ChromaDB).
# Why: lets us find the few relevant passages fast. First run downloads ~150 MB of models.
uv run stockagent index

# Ask a question about your stocks. Searches the index, then Claude answers with citations.
# Why: this is the actual product. The Sources list shows which passages were used.
uv run stockagent research "Which stock is closest to its 52-week low?"

# Score how good the search is on 30 labeled questions (vector vs keyword vs hybrid vs rerank).
# Why: gives numbers to judge changes by. Free, no Claude call. --details lists the misses.
uv run stockagent eval-rag --details

# ---------- CHECK THE CODE ----------

# Run all tests (fake data, fake Claude: free and offline).
# Why: confirms nothing broke after a change.
uv run pytest

# Lint: find likely bugs and style problems. --fix repairs what it safely can.
uv run ruff check .

# Auto-format the code to the project style.
uv run ruff format .

# Strict type check. Why: catches wrong-type mistakes before they run.
uv run mypy

# ---------- PUSH TO GITHUB ----------

# See what changed. Check that .env and data/ are NOT in the list.
git status

# Stage everything, then save a snapshot with a message describing the change.
git add .
git commit -m "feat: v0.2 data and RAG pipeline"

# Upload the commit to GitHub.
git push

# Label this snapshot as release v0.2.0 and upload the label.
# Why: tags mark each iteration so you can show the project's history release by release.
git tag v0.2.0
git push origin v0.2.0
```

## Run the app

| Command | What it does | Costs |
| --- | --- | --- |
| `uv run stockagent ask "question"` | Asks Claude directly, no stock data. Prints the answer and its cost. | Claude credits |
| `uv run stockagent ingest` | Downloads 2 years of prices, news and earnings for the watchlist into `data/raw/`. | Free |
| `uv run stockagent index` | Splits the saved data into chunks, embeds them and builds the search index in `data/index/`. First run downloads about 150 MB of models. | Free |
| `uv run stockagent research "question"` | Searches the index and answers from it with citations and a Sources list. Add `--k 8` for more passages. | Claude credits |
| `uv run stockagent eval-rag --details` | Scores search quality on 30 labeled questions for four methods. Fill the README table with the result. | Free |
| `uv run stockagent version` | Prints the version. | Free |

Order matters: `ingest`, then `index`, then `research` or `eval-rag`. Run `ingest` and
`index` again whenever you want fresh data.

## Check the code

| Command | What it does |
| --- | --- |
| `uv run pytest` | Runs all tests with fake data and a fake Claude. Free and offline. |
| `uv run pytest tests/unit/test_stats.py` | Runs one test file. |
| `uv run ruff check .` | Lint: finds likely bugs and style problems. Add `--fix` to auto-fix. |
| `uv run ruff format .` | Auto-formats the code. |
| `uv run mypy` | Strict type check of `src/`. |

CI on GitHub runs the same four checks on every push.

## Git: push a release

```powershell
git status                      # check .env and data/ are NOT listed
git add .
git commit -m "feat: short description"
git push
git tag v0.2.0                  # use the release number
git push origin v0.2.0
```

Then open the repo's Actions tab and confirm CI is green.

## Settings in `.env`

| Setting | Meaning |
| --- | --- |
| `STOCKAGENT_MODEL` | Claude model. `claude-haiku-5-5` for building (cheap), `claude-opus-5-5` for the demo. |
| `STOCKAGENT_EFFORT` | Thinking depth: low, medium, high. |
| `STOCKAGENT_WATCHLIST` | Comma-separated tickers. Re-run `ingest` and `index` after changing it. |
| `STOCKAGENT_RERANK_MODEL` | Should be `Xenova/ms-marco-MiniLM-L-6-v2` (about 80 MB). |
| `ANTHROPIC_API_KEY` | Optional if you used `ant auth login`. |

## Claude Code files (v0.2.1)

| File | What it does |
| --- | --- |
| `CLAUDE.md` | Read automatically by Claude Code at the start of a session: commands, layout, rules. |
| `.claude/settings.json` | Shared permissions: safe commands run without asking; `.env` cannot be read. |
| `.claude/agents/code-reviewer.md` | Read-only reviewer. In Claude Code ask: "use the code-reviewer agent on my changes". |
| `.claude/commands/new-iteration.md` | Type `/new-iteration v0.3 MCP server` in Claude Code to follow the release steps. |
| `CLAUDE.local.md`, `.claude/settings.local.json` | Your personal versions. Git-ignored. |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `onnxruntime ... CPython 3.15` install error | Delete `.venv`, then run `uv sync` again. The repo pins Python 3.12. |
| `Index was built with ... Run stockagent index` | You changed the embedding model. Run `uv run stockagent index`. |
| `No data for AAPL. Run stockagent ingest first.` | Run `ingest` before `index`. |
| `Claude rejected the credentials` | Run `ant auth login` or set `ANTHROPIC_API_KEY` in `.env`. |
| `Configuration error ... paper trading only` | `ALPACA_BASE_URL` must be the paper URL. This protects you from live trading. |
| An old big model is downloading | Check `.env` has the MiniLM reranker line above. |
| A command fails and you are unsure why | Copy the full error and paste it into the project thread. |

## v0.3: MCP server and Market agent

```powershell
# List the tools our MCP server offers. Starts the server, makes no Claude call, costs nothing.
uv run stockagent mcp-tools

# Ask a price question using fixed offline data (no Yahoo, small Claude cost).
# Why: proves the whole chain works (Claude -> tool loop -> MCP server) without network flakiness.
uv run stockagent market --demo "What is NVDA trading at vs its 52-week high?"

# Same question with live Yahoo data.
uv run stockagent market "What is NVDA trading at vs its 52-week high?"

# Compare two stocks: Claude calls both tools in one turn.
uv run stockagent market "Which is closer to its 52-week high, AAPL or MSFT?"

# Start the MCP server by hand (it waits for an MCP client on stdin; Ctrl+C to stop).
uv run python -m yfinance_mcp

# Inspect the server in a browser UI (needs Node.js). Take the README screenshot here.
npx @modelcontextprotocol/inspector uv run python -m yfinance_mcp
```

## v0.4: Router and orchestrator

```powershell
# Ask anything. The router picks Research, Market or both, runs them in parallel, merges.
# Why: this is the real entry point of the app; the earlier commands run one agent each.
uv run stockagent genie "Why did NVDA move and how far is it from its 52-week high?"

# Price-only question: only the Market agent runs (the Research models never load).
uv run stockagent genie "What is AAPL trading at?"

# Offline market data, useful when Yahoo is down.
uv run stockagent genie --demo "NVDA vs its 52-week high?"

# A trade request is refused: the router returns no agents.
uv run stockagent genie "Buy 10 NVDA"
```

## v0.5: paper trading (local simulator by default, no account or keys)

```powershell
# Default broker is a local simulator ($100,000 fake cash, saved in data\\paper\\account.json).
# Optional: to use Alpaca paper instead, set STOCKAGENT_BROKER=alpaca and the two ALPACA_ keys in .env.
# To reset the simulator, delete data\\paper\\account.json.

# Read-only: show your paper cash, buying power and positions.
uv run stockagent account

# Propose an order. You see a summary and must type y to send it. Default is No.
# Why: no order can reach the broker without your approval.
uv run stockagent trade "buy 2 shares of NVDA"

# Blocked before you are asked: over the share or dollar limit, not on watchlist, short sale.
uv run stockagent trade "buy 500 NVDA"

# Review every proposal, block, approval and submission.
Get-Content data\audit\orders.jsonl
```

## v0.6: tracing and evals

```powershell
# --- Tracing (optional) ---
# 1. Make a free account at https://cloud.langfuse.com, create a project, create API keys.
# 2. Put them in .env (never in chat or git):
#      LANGFUSE_PUBLIC_KEY=pk-lf-...
#      LANGFUSE_SECRET_KEY=sk-lf-...
# 3. Run any command, then open the project's Traces page.
uv run stockagent genie "What is AAPL trading at?"
# Traces hold model, tokens, cost and timing only. To also send prompts and answers,
# set STOCKAGENT_TRACE_CONTENT=true in .env. To switch tracing off: STOCKAGENT_TRACING=false.

# --- Evals ---
# Record real Claude answers ONCE (calls Claude live; Haiku; capped at $0.50; about 3 cents).
# Re-run after you change a router/trader prompt.
uv run stockagent eval-llm --record

# Replay the saved answers: free, instant, no network. This is what CI runs.
uv run stockagent eval-llm --details

# Commit the recordings so CI can replay them.
git add evals/recordings
```

## v1.0: API, UI and Docker

```powershell
# Run the HTTP API. Open http://127.0.0.1:8000/docs to try every endpoint in the browser.
uv run stockagent serve

# Optional: require a key. Put STOCKAGENT_API_KEY=<a long random string> in .env, then call with
#   Invoke-RestMethod -Headers @{"X-API-Key" = "<your-key>"} http://127.0.0.1:8000/account

# Install the UI library once, then start the UI (the API must be running).
uv sync --extra ui
uv run streamlit run ui/streamlit_app.py

# Containers: builds one image, starts API (8000) and UI (8501), keeps data in a Docker volume.
docker compose up --build
docker compose run --rm api stockagent ingest     # then: ... stockagent index
docker compose down                               # stop (add -v to also delete the data volume)
```

## v1.1: LangGraph engine

```powershell
# One-time: install the optional LangGraph library.
uv sync --extra graph

# Run the same question on each engine and compare. Answers should match.
uv run stockagent genie --engine plain "Why did NVDA move and how far is it from its 52-week high?"
uv run stockagent genie --engine graph "Why did NVDA move and how far is it from its 52-week high?"

# Make the graph engine the default for the CLI and API: STOCKAGENT_ENGINE=graph in .env
```
