# ADR 005: Paper trading behind code guardrails and a human approval token

Status: accepted (v0.5)

## Context

The agent can now place orders. A language model can misread a request, be fooled by text it
reads, or simply be wrong, so safety cannot depend on the model behaving.

## Decision

- **Claude only proposes.** The Trader step turns words into a structured `TradeIntent`. It has
  no broker access. Questions such as "should I buy" are not orders.
- **Guardrails are plain code** (`trading/guardrails.py`): watchlist only, max shares, max dollar
  value, no short sales, buying power. They run before the human is asked, so a blocked order
  can never be approved.
- **Approval is a type, not a convention.** `Approval` can only be created by `ApprovalGate`
  after a person answers yes (default No). `AlpacaBroker.submit` refuses any order without an
  `Approval` for exactly that order.
- **Orders are not an MCP tool.** The model-facing MCP tools stay read-only. An order tool would
  be callable by the model in a loop, which is the path we are closing. Account and positions are
  read through the broker class, not exposed to Claude.
- **Paper only, twice.** Settings reject a non-paper URL at startup; the broker checks again.
- **Audit log** (JSON lines, no keys) records every step so a session can be reconstructed.
- **Market orders, day only, whole shares.** Simple and predictable for a demo.

- **Two brokers behind one interface.** `SimulatedBroker` (default) keeps fake cash and
  positions in a local JSON file and fills at the approved price, so the demo needs no
  account or keys. `AlpacaBroker` is optional. Both require an `Approval`.

## Consequences

- Adding live trading would need a code change in several places on purpose.
- Prices come from Yahoo (delayed, unofficial); the notional check is an estimate.
- Trades are a separate command, not routed through `genie`, so a question can never turn into
  an order by accident.
