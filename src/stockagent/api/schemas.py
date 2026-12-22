from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class RouteInfo(BaseModel):
    agents: list[str]
    tickers: list[str]
    reason: str


class AskResponse(BaseModel):
    answer: str
    route: RouteInfo
    cost_usd: float | None
    agent_errors: dict[str, str]


class TradeRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=300)


class TradeProposalResponse(BaseModel):
    status: Literal["pending_approval", "blocked", "no_order"]
    message: str
    proposal_id: str | None = None
    summary: str | None = None
    problems: list[str] = []


class TradeResultResponse(BaseModel):
    status: Literal["submitted", "declined"]
    message: str
    order_id: str | None = None


class AccountResponse(BaseModel):
    broker: str
    cash: str | None
    buying_power: str | None
    positions: dict[str, int]
