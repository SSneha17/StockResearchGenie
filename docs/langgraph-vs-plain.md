# LangGraph vs plain Python: measured on this project

The same orchestrator, built twice. Router, agents, prompts and `combine()` are shared; only the
wiring differs. Run either one: `stockagent genie --engine plain|graph "..."`.

## The graph

```mermaid
graph TD;
	__start__ --> route;
	route -.-> out_of_scope;
	route -.-> run_agent;
	run_agent --> merge;
	merge --> __end__;
	out_of_scope --> __end__;
```

`run_agent` runs once per chosen agent, in parallel (LangGraph `Send`). Their results are
combined by reducers on the state (`parts`, `errors`, `costs`).

## Numbers (author's machine, fake agents, so this is framework overhead only)

| | Plain | LangGraph |
| --- | --- | --- |
| Orchestration code (non-blank, non-comment lines) | 91 (includes the shared `combine`) | 100 (plus the shared `combine`) |
| Extra runtime packages | 0 | 16 (langgraph, langchain-core, langsmith, ...) |
| Overhead per question | about 1.4 ms | about 5.3 ms |
| A real question | 2 to 10 seconds, dominated by Claude calls | same, the overhead is noise |

Overhead is irrelevant next to model latency. The dependency weight and upgrade surface are not.

## What each did well

- **Plain:** easiest to read top to bottom, simplest to debug, no new dependencies, one place
  to put a breakpoint. Error handling (which failures are tolerable) is ordinary `try` and `isinstance`.
- **LangGraph:** parallel fan-out and result merging are declarative (`Send` plus reducers).
  The structure can be drawn automatically (the diagram above is generated from the code). Adding
  a node or a branch means adding an edge, not editing a function.
- **Neither needed:** persistence, resume after a crash, or long human pauses. These are where
  LangGraph earns its weight (checkpointers, `interrupt`). Our approval flow is a separate HTTP
  call with a short-lived id, which is simple and fails safe.

## Verdict for this project

Keep plain as the default. Reach for LangGraph when a workflow needs durable state, many
branches, loops, or approvals that can wait for days. The parity tests make switching cheap if
that day comes.
