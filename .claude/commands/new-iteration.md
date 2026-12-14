---
description: Start or finish a release iteration following the project's release process
argument-hint: "<version> <short scope, e.g. v0.3 yfinance MCP server>"
---
We are working on iteration: $ARGUMENTS

Follow the release process in `CLAUDE.md`.

1. Read `README.md` (status table) and `CHANGELOG.md` to see what is already shipped, and
   re-read the plan for this iteration's scope and done criteria. Stay inside that scope.
2. Write a short plan: files to add or change, tests to add, docs to update. Wait for my
   approval if the plan touches more than the stated scope.
3. Implement in small steps, adding tests as you go. Tests must stay offline.
4. Update `README.md` (status table), `CHANGELOG.md`, `docs/COMMANDS.md`, and add an ADR in
   `docs/decisions/` if there was a significant design choice. Bump the version.
5. Run `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`.
   Fix failures; do not skip or weaken tests.
6. Run the `code-reviewer` agent on the diff and address must-fix findings.
7. Give me: a short summary, what to check by hand, and the exact git commit, push and tag
   commands.
