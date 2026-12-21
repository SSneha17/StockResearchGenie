"""Hard limits on orders, enforced in code. They run before the human is asked, and a
blocked order can never be approved."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from stockagent.trading.models import OrderProposal


@dataclass(frozen=True)
class Limits:
    watchlist: Collection[str]
    max_qty: int
    max_usd: float


def check_order(
    order: OrderProposal,
    *,
    price: float,
    limits: Limits,
    held: Mapping[str, int],
    buying_power: float | None = None,
) -> list[str]:
    """Return the reasons the order is not allowed. An empty list means it passed."""
    problems: list[str] = []
    if order.ticker not in limits.watchlist:
        problems.append(f"{order.ticker} is not on your watchlist.")
    if order.qty > limits.max_qty:
        problems.append(f"Quantity {order.qty} is above the limit of {limits.max_qty} shares.")
    notional = order.qty * price
    if notional > limits.max_usd:
        problems.append(f"Order value ${notional:,.2f} is above the ${limits.max_usd:,.2f} limit.")
    if order.side == "sell" and order.qty > held.get(order.ticker, 0):
        problems.append(
            f"You hold {held.get(order.ticker, 0)} {order.ticker}; selling {order.qty} "
            "would be a short sale."
        )
    if order.side == "buy" and buying_power is not None and notional > buying_power:
        problems.append(f"Order value ${notional:,.2f} exceeds buying power ${buying_power:,.2f}.")
    return problems
