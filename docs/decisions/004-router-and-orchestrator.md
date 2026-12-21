# ADR 004: Router with structured output, plain-Python orchestrator

Status: accepted (v0.4)

## Context

Questions need different specialists: documents (Research), live numbers (Market), or both.

## Decision

- **LLM router, low effort.** A small call returns a `RoutePlan` (agents, tickers, reason).
  The API constrains output to the JSON schema and Pydantic validates it again; an invalid plan
  is an error, never a guess.
- **Orchestrator in plain asyncio.** Chosen agents run with `asyncio.gather`. Agents are plain
  async functions, so tests use fakes and v1.1 can swap in LangGraph for a side-by-side
  comparison.
- **Graceful degradation.** One agent failing (no index, Yahoo down) returns the other's answer
  with a note. Unknown exceptions are re-raised so bugs are not hidden.
- **Synthesis only when two agents answer**, with a prompt that forbids new facts and keeps
  citation markers.
- **Out of scope means no agents.** Trade requests are declined until v0.5 adds approval.

## Consequences

- One extra cheap call per question for routing; a second when two agents answer.
- Known gap: when Research is merged, the numbered Sources list is not printed (single
  `research` command still prints it). Revisit in v1.0 UI.
