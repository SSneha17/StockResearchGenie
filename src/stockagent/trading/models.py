from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TradeIntent(BaseModel):
    """What the Trader agent extracts from the user's words. Claude only proposes."""

    is_order: bool = Field(description="True only if the user clearly asked to buy or sell.")
    ticker: str = Field(description="Upper-case ticker, empty if none.")
    side: Literal["buy", "sell"] = Field(description="buy or sell")
    qty: int = Field(description="Whole shares. 0 if not stated.")
    rationale: str = Field(description="One short sentence quoting what the user asked.")


class OrderProposal(BaseModel, frozen=True):
    """A validated order the user may approve. Market order, good for the day."""

    ticker: str
    side: Literal["buy", "sell"]
    qty: int = Field(ge=1)
    rationale: str = ""
