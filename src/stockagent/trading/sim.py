"""Local paper broker: cash and positions kept in a JSON file. Free, no account, offline.

Fills instantly at the price the person approved. Like Alpaca, it takes only an ``Approval``.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from stockagent.trading.approval import Approval
from stockagent.trading.broker import BrokerError, OrderReceipt
from stockagent.trading.models import OrderProposal


class SimulatedBroker:
    def __init__(self, path: Path, start_cash: float) -> None:
        self._path = path
        self._start_cash = start_cash

    def _load(self) -> dict[str, Any]:
        if self._path.exists():
            return dict(json.loads(self._path.read_text(encoding="utf-8")))
        return {"cash": self._start_cash, "positions": {}, "fills": []}

    def _save(self, state: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def account(self) -> dict[str, Any]:
        cash = round(float(self._load()["cash"]), 2)
        return {"cash": str(cash), "buying_power": str(cash), "simulated": True}

    def positions(self) -> dict[str, int]:
        return {k: int(v) for k, v in self._load()["positions"].items() if int(v) > 0}

    def submit(self, order: OrderProposal, approval: Approval, price: float) -> OrderReceipt:
        if not isinstance(approval, Approval) or approval.order != order:
            raise PermissionError("This order has no matching human approval.")
        state = self._load()
        cost = round(order.qty * price, 2)
        held = int(state["positions"].get(order.ticker, 0))
        if order.side == "buy":
            if cost > state["cash"]:
                raise BrokerError("Not enough simulated cash for this order.")
            state["cash"] -= cost
            state["positions"][order.ticker] = held + order.qty
        else:
            if order.qty > held:
                raise BrokerError(f"You hold {held} {order.ticker}; cannot sell {order.qty}.")
            state["cash"] += cost
            state["positions"][order.ticker] = held - order.qty
        order_id = f"sim-{uuid.uuid4().hex[:8]}"
        state["fills"].append(
            {
                "id": order_id,
                "ticker": order.ticker,
                "side": order.side,
                "qty": order.qty,
                "price": price,
            }
        )
        self._save(state)
        return OrderReceipt(order_id, "filled")
