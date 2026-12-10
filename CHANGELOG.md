# Changelog

## v0.1.0 - Foundation

- Project skeleton with uv, ruff, mypy (strict) and pytest
- Settings from `.env` with startup checks (Alpaca paper URL only, valid effort, watchlist)
- `ClaudeClient` wrapper: model and effort from config, cached system prompt, refusal
  fallbacks on supported models, cost per call, friendly errors
- `stockagent ask` CLI that prints the answer and its cost
- CI on GitHub Actions: lint, format, types, tests, gitleaks secret scan
- Pre-commit hooks, `.env.example`, ADR 001
