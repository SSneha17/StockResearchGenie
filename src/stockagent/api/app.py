"""FastAPI app. Run with ``stockagent serve``.

Trading over HTTP keeps the same rule as the terminal: ``/trade`` only prepares an order, and
nothing is sent until a person calls ``/trade/{id}/approve``.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from stockagent import __version__, observability
from stockagent.agents.market import MARKET_TOOLS
from stockagent.agents.orchestrator import GenieAnswer
from stockagent.agents.wiring import build_orchestrator, build_trade_service
from stockagent.api.pending import PendingTrades
from stockagent.api.schemas import (
    AccountResponse,
    AskRequest,
    AskResponse,
    RouteInfo,
    TradeProposalResponse,
    TradeRequest,
    TradeResultResponse,
)
from stockagent.config import Settings, get_settings
from stockagent.llm import ClaudeError
from stockagent.mcp_client import stdio_toolbox
from stockagent.trading.approval import ApprovalGate, AuditLog
from stockagent.trading.broker import Broker, BrokerError
from stockagent.trading.factory import make_broker
from stockagent.trading.service import TradeOutcome, TradeService


@dataclass
class Services:
    ask: Callable[[str], Awaitable[GenieAnswer]]
    trader: TradeService
    broker: Broker
    audit: AuditLog


@asynccontextmanager
async def build_services(settings: Settings) -> AsyncIterator[Services]:
    """Start the MCP market-data server once and share it across requests."""
    audit = AuditLog(settings.data_dir / "audit" / "orders.jsonl")
    async with stdio_toolbox(MARKET_TOOLS) as toolbox:
        orchestrator = build_orchestrator(settings, toolbox)
        # The terminal prompt is never used here; approval happens at /approve.
        trader = build_trade_service(settings, toolbox, lambda _summary: False, audit)
        yield Services(orchestrator.answer, trader, make_broker(settings), audit)


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    cfg = settings or get_settings()
    observability.init_tracing(cfg)
    pending = PendingTrades()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if services is not None:
            app.state.services = services
            yield
        else:
            async with build_services(cfg) as built:
                app.state.services = built
                yield

    app = FastAPI(title="StockResearGenie", version=__version__, lifespan=lifespan)

    def require_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
        if cfg.api_key is None:
            return
        expected = cfg.api_key.get_secret_value()
        if x_api_key is None or not secrets.compare_digest(x_api_key, expected):
            raise HTTPException(status_code=401, detail="Missing or wrong X-API-Key.")

    auth = [Depends(require_key)]

    def svc(request: Request) -> Services:
        found: Services = request.app.state.services
        return found

    @app.exception_handler(ClaudeError)
    @app.exception_handler(BrokerError)
    async def _upstream_error(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.post("/ask", response_model=AskResponse, dependencies=auth)
    async def ask(body: AskRequest, request: Request) -> AskResponse:
        with observability.span("api.ask"):
            result = await svc(request).ask(body.question)
        plan = result.plan
        return AskResponse(
            answer=result.text,
            route=RouteInfo(agents=list(plan.agents), tickers=plan.tickers, reason=plan.reason),
            cost_usd=result.cost_usd,
            agent_errors=result.errors,
        )

    @app.get("/account", response_model=AccountResponse, dependencies=auth)
    async def account(request: Request) -> AccountResponse:
        broker = svc(request).broker
        info = broker.account()
        return AccountResponse(
            broker=cfg.broker,
            cash=_text(info.get("cash")),
            buying_power=_text(info.get("buying_power")),
            positions=broker.positions(),
        )

    @app.post("/trade", response_model=TradeProposalResponse, dependencies=auth)
    async def propose_trade(body: TradeRequest, request: Request) -> TradeProposalResponse:
        """Prepare an order and run the guardrails. Nothing is sent."""
        with observability.span("api.trade"):
            prepared = await svc(request).trader.prepare(body.instruction)
        if isinstance(prepared, TradeOutcome):
            return TradeProposalResponse(
                status="blocked" if prepared.status == "blocked" else "no_order",
                message=prepared.message,
                problems=prepared.problems,
            )
        return TradeProposalResponse(
            status="pending_approval",
            message="Waiting for your approval.",
            proposal_id=pending.add(prepared),
            summary=prepared.summary,
        )

    @app.post("/trade/{proposal_id}/approve", response_model=TradeResultResponse, dependencies=auth)
    async def approve(proposal_id: str, request: Request) -> TradeResultResponse:
        """The human decision. Calling this is the approval; the order can be approved once."""
        services_ = svc(request)
        prepared = pending.take(proposal_id)
        if prepared is None:
            raise HTTPException(status_code=404, detail="Unknown, used or expired proposal.")
        gate = ApprovalGate(lambda _summary: True, services_.audit)
        approval = gate.request(prepared.order, prepared.summary)
        if approval is None:  # unreachable: the gate above always says yes
            raise HTTPException(status_code=500, detail="Approval failed.")
        outcome = await services_.trader.execute(prepared, approval)
        return TradeResultResponse(
            status="submitted", message=outcome.message, order_id=outcome.order_id
        )

    @app.post("/trade/{proposal_id}/decline", response_model=TradeResultResponse, dependencies=auth)
    async def decline(proposal_id: str, request: Request) -> TradeResultResponse:
        prepared = pending.take(proposal_id)
        if prepared is None:
            raise HTTPException(status_code=404, detail="Unknown, used or expired proposal.")
        outcome = svc(request).trader.decline(prepared)
        return TradeResultResponse(status="declined", message=outcome.message)

    return app


def _text(value: object) -> str | None:
    return None if value is None else str(value)
