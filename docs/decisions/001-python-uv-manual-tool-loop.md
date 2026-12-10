# ADR 001: Python, uv, and a hand-written agent loop on the Claude API

- Status: accepted
- Date: 2026-12-09

## Context

StockResearGenie is a portfolio project that shows production AI practices: multi-agent
routing, RAG, MCP, human approval before any trade, evals and tracing. We need a stack
reviewers know, and full control over every model and tool call.

## Decision

- **Python 3.12** with **uv** for dependencies and a lock file, so CI and local installs match.
- The official **`anthropic` Python SDK** calling the **Messages API** directly.
- A **hand-written tool loop** instead of the Claude Agent SDK or a framework. The Trade agent
  must stop before `place_order` and wait for a human, and each agent must see only its own
  tools. Owning the loop makes both easy to enforce and test.
- **One client wrapper** (`stockagent.llm.ClaudeClient`) for model, effort, refusal fallbacks,
  cost tracking and error messages. No other module imports `anthropic`.
- **Haiku 5.5** for development and evals, **Opus 5.5** for the demo, switched in `.env`.

## Consequences

- We write state handling and retries ourselves. v1.1 rebuilds the orchestrator in LangGraph to
  compare the two approaches on the same evals.
- Tests replace the SDK with a fake, so CI never calls the API and costs nothing.
