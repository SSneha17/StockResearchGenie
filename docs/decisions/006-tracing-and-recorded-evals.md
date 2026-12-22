# ADR 006: Langfuse tracing and recorded evals

Status: accepted (v0.6)

## Context

We need to see what each request cost and did, and catch prompt regressions, without paying
for live model calls on every CI run.

## Decision

- **Langfuse Cloud tracing**, wired in one place (`ClaudeClient`) plus one span per command, so
  every agent is traced without touching agent code. It is a no-op without keys.
- **Metadata only by default.** Traces carry model, effort, tokens, cache reads, cost and latency.
  Prompts and answers are sent only with `STOCKAGENT_TRACE_CONTENT=true`, because they can
  contain a user's holdings and intentions.
- **Tracing can never break a request.** Every Langfuse call is wrapped; failures are logged.
- **Record once, replay forever.** `eval-llm --record` calls Claude (Haiku, $0.50 cap) and saves
  responses keyed by a hash of the request. Replay returns them, so CI costs nothing.
- **Hash mismatch is a failure, not a skip.** Changing a prompt, schema or model invalidates
  the recording, which forces a re-record and a visible diff in the recordings file.
- **Two suites:** router choice (which agents) and trade-intent extraction (exact fields,
  and refusing non-orders). Exact-match accuracy, threshold 85%, no LLM judge.
- **Evals pinned to Haiku 5.5** so the model in `.env` cannot invalidate recordings.

## Consequences

- Replay proves our code handles real model output and flags regressions we record; it does
  not detect drift in a model's behaviour. A manual re-record is the drift check.
- The CI gate skips until the first recordings are committed.
