"""Alpaca paper broker over plain HTTPS. Paper trading only, and orders need an Approval."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from stockagent.config import ALPACA_PAPER_HOST, Settings
from stockagent.trading.approval import Approval
from stockagent.trading.models import OrderProposal


class BrokerError(RuntimeError):
    """The broker could not do what was asked. The message is safe to show."""


@dataclass(frozen=True)
class OrderReceipt:
    order_id: str
    status: str


class Broker(Protocol):
    def account(self) -> dict[str, Any]: ...
    def positions(self) -> dict[str, int]: ...
    def submit(self, order: OrderProposal, approval: Approval, price: float) -> OrderReceipt: ...


class AlpacaBroker:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        # Settings already validates this; checking again keeps the broker safe on its own.
        if urlparse(settings.alpaca_base_url).hostname != ALPACA_PAPER_HOST:
            raise BrokerError("Only Alpaca paper trading is allowed.")
        if not settings.alpaca_api_key or not settings.alpaca_secret_key:
            raise BrokerError("Set ALPACA_API_KEY and ALPACA_SECRET_KEY in .env (paper keys).")
        self._client = client or httpx.Client(timeout=15)
        self._base = settings.alpaca_base_url.rstrip("/")
        self._headers = {
            "APCA-API-KEY-ID": settings.alpaca_api_key.get_secret_value(),
            "APCA-API-SECRET-KEY": settings.alpaca_secret_key.get_secret_value(),
        }

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(
                method, f"{self._base}{path}", headers=self._headers, **kwargs
            )
        except httpx.HTTPError as exc:
            raise BrokerError("Could not reach Alpaca. Check your connection.") from exc
        if response.status_code in (401, 403):
            raise BrokerError("Alpaca rejected the keys. Use the paper-trading keys.")
        if response.status_code >= 400:
            message = ""
            with contextlib.suppress(ValueError):
                message = str(response.json().get("message", ""))
            raise BrokerError(f"Alpaca error {response.status_code}: {message or 'no detail'}")
        return response.json()

    def account(self) -> dict[str, Any]:
        return dict(self._call("GET", "/v2/account"))

    def positions(self) -> dict[str, int]:
        rows = self._call("GET", "/v2/positions")
        return {row["symbol"]: int(float(row["qty"])) for row in rows}

    def submit(self, order: OrderProposal, approval: Approval, price: float) -> OrderReceipt:
        # `price` is the quote the user approved; Alpaca fills at its own market price.
        if not isinstance(approval, Approval) or approval.order != order:
            raise PermissionError("This order has no matching human approval.")
        body = self._call(
            "POST",
            "/v2/orders",
            json={
                "symbol": order.ticker,
                "qty": str(order.qty),
                "side": order.side,
                "type": "market",
                "time_in_force": "day",
            },
        )
        return OrderReceipt(order_id=str(body["id"]), status=str(body["status"]))
