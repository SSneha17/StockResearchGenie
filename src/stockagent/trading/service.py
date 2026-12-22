"""The trade flow: propose -> guardrails -> human approval -> broker -> audit log."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import ValidationError

from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from stockagent.prompts import Prompt
from stockagent.trading.approval import Approval, ApprovalGate, AuditLog
from stockagent.trading.broker import Broker, BrokerError
from stockagent.trading.guardrails import Limits, check_order
from stockagent.trading.models import OrderProposal, TradeIntent

Status = Literal["no_order", "blocked", "declined", "submitted"]
PriceFn = Callable[[str], Awaitable[float]]


@dataclass
class TradeOutcome:
    status: Status
    message: str
    order: OrderProposal | None = None
    problems: list[str] = field(default_factory=list)
    order_id: str | None = None


@dataclass(frozen=True)
class PreparedTrade:
    """A checked order waiting for a human decision."""

    order: OrderProposal
    price: float
    summary: str


class TradeService:
    def __init__(
        self,
        settings: Settings,
        claude: ClaudeClient,
        prompt: Prompt,
        broker: Broker,
        price_of: PriceFn,
        gate: ApprovalGate,
        audit: AuditLog,
    ) -> None:
        self._settings = settings
        self._claude = claude
        self._prompt = prompt
        self._broker = broker
        self._price_of = price_of
        self._gate = gate
        self._audit = audit

    async def prepare(self, instruction: str) -> PreparedTrade | TradeOutcome:
        """Turn words into a checked order. Nothing is sent. Returns an outcome if it stops here."""
        intent, _ = await asyncio.to_thread(
            self._claude.ask_structured,
            instruction,
            TradeIntent,
            system=self._prompt.text,
            effort="low",
        )
        try:
            order = OrderProposal(
                ticker=intent.ticker.strip().upper(),
                side=intent.side,
                qty=intent.qty,
                rationale=intent.rationale,
            )
        except ValidationError:
            order = None
        if not intent.is_order or order is None or not order.ticker:
            return TradeOutcome(
                "no_order", "That is not a clear buy or sell order with a quantity."
            )
        self._audit.record("proposed", instruction=instruction, order=order.model_dump())

        price = await self._price_of(order.ticker)
        held = await asyncio.to_thread(self._broker.positions)
        account = await asyncio.to_thread(self._broker.account)
        buying_power = float(account["buying_power"]) if "buying_power" in account else None
        limits = Limits(
            self._settings.watchlist, self._settings.max_order_qty, self._settings.max_order_usd
        )
        problems = check_order(
            order, price=price, limits=limits, held=held, buying_power=buying_power
        )
        if problems:
            self._audit.record("blocked", order=order.model_dump(), problems=problems)
            return TradeOutcome("blocked", "Blocked by guardrails.", order, problems)

        summary = (
            f"{order.side.upper()} {order.qty} {order.ticker} at market "
            f"(about ${order.qty * price:,.2f} at ${price:,.2f}). PAPER account."
        )
        return PreparedTrade(order, price, summary)

    async def execute(self, prepared: PreparedTrade, approval: Approval) -> TradeOutcome:
        """Send an approved order. The broker rejects it without a matching approval."""
        order = prepared.order
        try:
            receipt = await asyncio.to_thread(self._broker.submit, order, approval, prepared.price)
        except BrokerError as exc:
            self._audit.record("failed", order=order.model_dump(), error=str(exc))
            raise
        self._audit.record(
            "submitted", order=order.model_dump(), order_id=receipt.order_id, status=receipt.status
        )
        return TradeOutcome(
            "submitted",
            f"Paper order {receipt.status}: {prepared.summary}",
            order,
            [],
            receipt.order_id,
        )

    def decline(self, prepared: PreparedTrade) -> TradeOutcome:
        self._audit.record("declined", order=prepared.order.model_dump())
        return TradeOutcome("declined", "Not approved. Nothing was sent.", prepared.order)

    async def run(self, instruction: str) -> TradeOutcome:
        """Command-line flow: prepare, ask the person at the terminal, then execute."""
        prepared = await self.prepare(instruction)
        if isinstance(prepared, TradeOutcome):
            return prepared
        approval = self._gate.request(prepared.order, prepared.summary)
        if approval is None:
            return TradeOutcome("declined", "Not approved. Nothing was sent.", prepared.order)
        return await self.execute(prepared, approval)


async def quote_price(toolbox_call: Callable[..., Awaitable[object]], ticker: str) -> float:
    """Read the latest price through the MCP toolbox (read-only)."""
    result = await toolbox_call("get_quote", {"ticker": ticker})
    text: str = getattr(result, "text", "")
    if getattr(result, "is_error", False):
        raise BrokerError(f"Could not get a price for {ticker}: {text}")
    return float(json.loads(text)["price"])
