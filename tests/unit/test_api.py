from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from stockagent.agents.orchestrator import GenieAnswer
from stockagent.agents.router import RoutePlan
from stockagent.api.app import Services, create_app
from stockagent.api.client import ApiClient, ApiError
from stockagent.api.pending import PendingTrades
from stockagent.config import Settings
from stockagent.llm import ClaudeClient, ClaudeError
from stockagent.prompts import Prompt
from stockagent.trading.approval import ApprovalGate, AuditLog
from stockagent.trading.models import OrderProposal
from stockagent.trading.service import PreparedTrade, TradeService
from stockagent.trading.sim import SimulatedBroker
from tests.fakes import fake_response


class Script:
    def __init__(self, text: str) -> None:
        self.text = text

    def create(self, **kwargs: Any) -> Any:
        return fake_response(self.text)


def intent(**kw: Any) -> str:
    base = {"is_order": True, "ticker": "NVDA", "side": "buy", "qty": 2, "rationale": "r"}
    return json.dumps({**base, **kw})


async def price(_t: str) -> float:
    return 180.0


def make_app(tmp_path: Path, trade_text: str = "", api_key: str | None = None) -> TestClient:
    settings = Settings(STOCKAGENT_API_KEY=api_key) if api_key else Settings()
    audit = AuditLog(tmp_path / "audit.jsonl")
    broker = SimulatedBroker(tmp_path / "acct.json", 10000.0)
    trader = TradeService(
        settings,
        ClaudeClient(settings, messages=Script(trade_text or intent())),
        Prompt("trader", "v1", "x"),
        broker,
        price,
        ApprovalGate(lambda _s: False, audit),
        audit,
    )

    async def ask(question: str) -> GenieAnswer:
        if question == "boom":
            raise ClaudeError("Claude is down.")
        plan = RoutePlan(agents=["market"], tickers=["NVDA"], reason="price")
        return GenieAnswer(text="NVDA 180", plan=plan, cost_usd=0.001)

    app = create_app(settings, Services(ask, trader, broker, audit))
    return TestClient(app)


def test_health_and_ask(tmp_path: Path) -> None:
    with make_app(tmp_path) as client:
        assert client.get("/health").json()["status"] == "ok"
        body = client.post("/ask", json={"question": "NVDA price?"}).json()
        assert body["answer"] == "NVDA 180" and body["route"]["agents"] == ["market"]


def test_validation_and_upstream_errors(tmp_path: Path) -> None:
    with make_app(tmp_path) as client:
        assert client.post("/ask", json={"question": ""}).status_code == 422
        down = client.post("/ask", json={"question": "boom"})
        assert down.status_code == 502 and "Claude is down" in down.json()["detail"]


def test_api_key_required_when_configured(tmp_path: Path) -> None:
    with make_app(tmp_path, api_key="s3cret") as client:
        assert client.get("/health").status_code == 200  # open for health checks
        assert client.get("/account").status_code == 401
        assert client.get("/account", headers={"X-API-Key": "wrong"}).status_code == 401
        assert client.get("/account", headers={"X-API-Key": "s3cret"}).status_code == 200


def test_trade_needs_explicit_approval_and_is_single_use(tmp_path: Path) -> None:
    with make_app(tmp_path) as client:
        proposal = client.post("/trade", json={"instruction": "buy 2 NVDA"}).json()
        assert proposal["status"] == "pending_approval" and "BUY 2 NVDA" in proposal["summary"]
        assert client.get("/account").json()["positions"] == {}  # nothing sent yet
        done = client.post(f"/trade/{proposal['proposal_id']}/approve").json()
        assert done["status"] == "submitted" and done["order_id"].startswith("sim-")
        assert client.get("/account").json()["positions"] == {"NVDA": 2}
        again = client.post(f"/trade/{proposal['proposal_id']}/approve")
        assert again.status_code == 404  # cannot replay an approval
        events = [
            json.loads(x)["event"] for x in (tmp_path / "audit.jsonl").read_text().splitlines()
        ]
        assert events == ["proposed", "approved", "submitted"]


def test_decline_sends_nothing(tmp_path: Path) -> None:
    with make_app(tmp_path) as client:
        pid = client.post("/trade", json={"instruction": "buy 2 NVDA"}).json()["proposal_id"]
        assert client.post(f"/trade/{pid}/decline").json()["status"] == "declined"
        assert client.post(f"/trade/{pid}/approve").status_code == 404
        assert client.get("/account").json()["positions"] == {}


def test_blocked_and_non_orders_cannot_be_approved(tmp_path: Path) -> None:
    with make_app(tmp_path, intent(qty=50)) as client:
        blocked = client.post("/trade", json={"instruction": "buy 50 NVDA"}).json()
        assert blocked["status"] == "blocked" and blocked["proposal_id"] is None
        assert client.post("/trade/anything/approve").status_code == 404
    with make_app(tmp_path, intent(is_order=False, qty=0)) as client:
        assert (
            client.post("/trade", json={"instruction": "should I?"}).json()["status"] == "no_order"
        )


def test_pending_trades_expire() -> None:
    now = [0.0]
    pending = PendingTrades(lambda: now[0])
    prepared = PreparedTrade(OrderProposal(ticker="NVDA", side="buy", qty=1), 1.0, "s")
    pid = pending.add(prepared)
    now[0] = 601
    assert pending.take(pid) is None


def test_client_maps_errors_and_sends_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/ask":
            return httpx.Response(502, json={"detail": "Claude is down."})
        return httpx.Response(200, json={"ok": True})

    http = httpx.Client(
        base_url="http://api", headers={"X-API-Key": "k"}, transport=httpx.MockTransport(handler)
    )
    client = ApiClient("http://api", "k", http)
    assert client.account() == {"ok": True} and seen[0].headers["X-API-Key"] == "k"
    with pytest.raises(ApiError, match="Claude is down"):
        client.ask("q")

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no")

    down = ApiClient("http://api", None, httpx.Client(transport=httpx.MockTransport(refuse)))
    with pytest.raises(ApiError, match="Could not reach"):
        down.account()


def test_secret_key_is_not_in_settings_repr() -> None:
    assert "s3cret" not in repr(Settings(STOCKAGENT_API_KEY="s3cret"))


def test_real_lifespan_starts_mcp_server_and_serves_account() -> None:
    """No fakes: starts the MCP subprocess, builds the agents, uses the local simulator."""
    with TestClient(create_app(Settings())) as client:
        assert client.get("/health").status_code == 200
        info = client.get("/account").json()
        assert info["broker"] == "sim" and info["cash"] == "100000.0"
