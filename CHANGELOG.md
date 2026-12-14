# Changelog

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
