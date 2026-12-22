# ADR 008: Keep plain Python as the default, add LangGraph as a second engine

Status: accepted (v1.1)

## Context

ADR 001 chose a hand-written loop over a framework. To check that choice with evidence, v1.1
rebuilds the orchestrator in LangGraph and compares the two.

## Decision

- Both engines implement `GenieEngine` (`answer(question) -> GenieAnswer`) and share the router,
  the agents and `combine()`. Only the wiring differs.
- **Plain stays the default.** The comparison (docs/langgraph-vs-plain.md) shows no feature we
  use today that LangGraph does better, and it costs 16 extra packages and a slower run.
- **LangGraph is optional** (`--extra graph`), imported only when selected, so the default
  install and the Docker image stay lean.
- **A parity test suite** runs every orchestrator scenario on both engines. Behaviour changes
  must land in both, or the build fails.
- Not adopted: LangGraph checkpointing and `interrupt`. Trade approval already works through
  our explicit approve step (ADR 005, 007); moving it into a graph would add risk for no gain.

## Consequences

- Two engines to maintain. If the graph engine stops being useful as a comparison, delete it.
