from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from stockagent.prompts import Prompt
from stockagent.trading.approval import Approval, ApprovalGate, AuditLog
from stockagent.trading.broker import AlpacaBroker, BrokerError, OrderReceipt
from stockagent.trading.factory import make_broker
from stockagent.trading.guardrails import Limits, check_order
from stockagent.trading.models import OrderProposal
from stockagent.trading.service import TradeService
from stockagent.trading.sim import SimulatedBroker
from tests.fakes import fake_response

pytestmark = pytest.mark.anyio

LIMITS = Limits(["NVDA", "AAPL"], max_qty=10, max_usd=2000)


def order(ticker: str = "NVDA", side: str = "buy", qty: int = 2) -> OrderProposal:
    return OrderProposal(ticker=ticker, side=side, qty=qty)  # type: ignore[arg-type]


# ---- guardrails -----------------------------------------------------------------------


def test_good_order_passes() -> None:
    assert check_order(order(), price=180, limits=LIMITS, held={}) == []


@pytest.mark.parametrize(
    ("o", "price", "held", "bp", "fragment"),
    [
        (order("TSLA"), 100, {}, None, "watchlist"),
        (order(qty=11), 10, {}, None, "above the limit of 10"),
        (order(qty=10), 250, {}, None, "$2,000.00 limit"),
        (order(side="sell", qty=3), 100, {"NVDA": 2}, None, "short sale"),
        (order(qty=5), 100, {}, 400.0, "buying power"),
    ],
)
def test_guardrails_block(
    o: OrderProposal, price: float, held: dict[str, int], bp: float | None, fragment: str
) -> None:
    problems = check_order(o, price=price, limits=LIMITS, held=held, buying_power=bp)
    assert any(fragment in p for p in problems)


def test_sell_within_holdings_passes() -> None:
    assert check_order(order(side="sell", qty=2), price=100, limits=LIMITS, held={"NVDA": 2}) == []


# ---- approval -------------------------------------------------------------------------


def test_approval_cannot_be_forged() -> None:
    with pytest.raises(PermissionError):
        Approval(order(), "now")


def test_gate_yes_and_no_are_logged(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "a" / "orders.jsonl")
    assert ApprovalGate(lambda _s: False, audit).request(order(), "s") is None
    approval = ApprovalGate(lambda _s: True, audit).request(order(), "s")
    assert approval is not None and approval.order == order()
    events = [
        json.loads(line)["event"] for line in (tmp_path / "a/orders.jsonl").read_text().splitlines()
    ]
    assert events == ["declined", "approved"]


# ---- broker ---------------------------------------------------------------------------


def settings(**kw: Any) -> Settings:
    return Settings(alpaca_api_key=SecretStr("PKTEST"), alpaca_secret_key=SecretStr("SECRET"), **kw)


def mock_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def approved(o: OrderProposal, tmp_path: Path) -> Approval:
    a = ApprovalGate(lambda _s: True, AuditLog(tmp_path / "x.jsonl")).request(o, "s")
    assert a is not None
    return a


def test_broker_needs_keys() -> None:
    with pytest.raises(BrokerError, match="ALPACA_API_KEY"):
        AlpacaBroker(Settings())


def test_submit_sends_paper_market_order(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "ord-1", "status": "accepted"})

    broker = AlpacaBroker(settings(), mock_client(handler))
    receipt = broker.submit(order(), approved(order(), tmp_path), 180.0)
    assert receipt == OrderReceipt("ord-1", "accepted")
    req = seen[0]
    assert req.url.host == "paper-api.alpaca.markets" and req.url.path == "/v2/orders"
    assert req.headers["APCA-API-KEY-ID"] == "PKTEST"
    assert json.loads(req.content) == {
        "symbol": "NVDA", "qty": "2", "side": "buy", "type": "market", "time_in_force": "day",
    }  # fmt: skip


def test_submit_refuses_mismatched_approval(tmp_path: Path) -> None:
    broker = AlpacaBroker(settings(), mock_client(lambda r: httpx.Response(200, json={})))
    with pytest.raises(PermissionError):
        broker.submit(order(qty=5), approved(order(qty=2), tmp_path), 180.0)


def test_positions_account_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/positions":
            return httpx.Response(200, json=[{"symbol": "AAPL", "qty": "3"}])
        if request.url.path == "/v2/account":
            return httpx.Response(401, json={})
        return httpx.Response(422, json={"message": "insufficient qty"})

    broker = AlpacaBroker(settings(), mock_client(handler))
    assert broker.positions() == {"AAPL": 3}
    with pytest.raises(BrokerError, match="rejected the keys"):
        broker.account()
    with pytest.raises(BrokerError, match="insufficient qty"):
        broker._call("POST", "/v2/orders")


# ---- service --------------------------------------------------------------------------


class FakeBroker:
    def __init__(self, held: dict[str, int] | None = None) -> None:
        self.held = held or {}
        self.submitted: list[OrderProposal] = []

    def account(self) -> dict[str, Any]:
        return {"buying_power": "100000"}

    def positions(self) -> dict[str, int]:
        return self.held

    def submit(self, o: OrderProposal, approval: Approval, price: float) -> OrderReceipt:
        self.submitted.append(o)
        return OrderReceipt("ord-9", "accepted")


class Script:
    def __init__(self, text: str) -> None:
        self.text = text

    def create(self, **kwargs: Any) -> Any:
        return fake_response(self.text)


def intent(**kw: Any) -> str:
    base = {"is_order": True, "ticker": "nvda", "side": "buy", "qty": 2, "rationale": "r"}
    return json.dumps({**base, **kw})


async def price(_ticker: str) -> float:
    return 180.0


def service(
    tmp_path: Path, text: str, broker: FakeBroker, answer: bool, asked: list[str] | None = None
) -> TradeService:
    s = Settings()
    audit = AuditLog(tmp_path / "orders.jsonl")

    def ask(summary: str) -> bool:
        if asked is not None:
            asked.append(summary)
        return answer

    return TradeService(
        s,
        ClaudeClient(s, messages=Script(text)),
        Prompt("trader", "v1", "extract"),
        broker,
        price,
        ApprovalGate(ask, audit),
        audit,
    )


async def test_approved_order_is_submitted(tmp_path: Path) -> None:
    broker, asked = FakeBroker(), []
    out = await service(tmp_path, intent(), broker, True, asked).run("buy 2 NVDA")
    assert out.status == "submitted" and out.order_id == "ord-9"
    assert broker.submitted == [OrderProposal(ticker="NVDA", side="buy", qty=2, rationale="r")]
    assert "BUY 2 NVDA" in asked[0] and "PAPER" in asked[0]
    events = [json.loads(x)["event"] for x in (tmp_path / "orders.jsonl").read_text().splitlines()]
    assert events == ["proposed", "approved", "submitted"]


async def test_declined_order_sends_nothing(tmp_path: Path) -> None:
    broker = FakeBroker()
    out = await service(tmp_path, intent(), broker, False).run("buy 2 NVDA")
    assert out.status == "declined" and broker.submitted == []


async def test_blocked_order_never_asks_the_human(tmp_path: Path) -> None:
    broker, asked = FakeBroker(), []
    out = await service(tmp_path, intent(qty=50), broker, True, asked).run("buy 50 NVDA")
    assert out.status == "blocked" and asked == [] and broker.submitted == []
    assert any("limit" in p for p in out.problems)


async def test_question_is_not_an_order(tmp_path: Path) -> None:
    text = intent(is_order=False, qty=0)
    out = await service(tmp_path, text, FakeBroker(), True).run("should I buy NVDA?")
    assert out.status == "no_order"


async def test_missing_quantity_is_not_an_order(tmp_path: Path) -> None:
    out = await service(tmp_path, intent(qty=0), FakeBroker(), True).run("buy NVDA")
    assert out.status == "no_order"


# ---- simulated broker -----------------------------------------------------------------


def test_sim_buy_then_sell_updates_cash_and_positions(tmp_path: Path) -> None:
    broker = SimulatedBroker(tmp_path / "acct.json", 10000.0)
    assert broker.account()["cash"] == "10000.0" and broker.positions() == {}
    buy = order(qty=3)
    assert broker.submit(buy, approved(buy, tmp_path), 100.0).status == "filled"
    assert broker.positions() == {"NVDA": 3} and broker.account()["cash"] == "9700.0"
    sell = order(side="sell", qty=2)
    broker.submit(sell, approved(sell, tmp_path), 110.0)
    assert broker.positions() == {"NVDA": 1} and broker.account()["cash"] == "9920.0"
    # state survives a new instance (it is a file)
    assert SimulatedBroker(tmp_path / "acct.json", 1.0).positions() == {"NVDA": 1}


def test_sim_rejects_overspend_oversell_and_missing_approval(tmp_path: Path) -> None:
    broker = SimulatedBroker(tmp_path / "acct.json", 100.0)
    big = order(qty=5)
    with pytest.raises(BrokerError, match="cash"):
        broker.submit(big, approved(big, tmp_path), 100.0)
    sell = order(side="sell", qty=1)
    with pytest.raises(BrokerError, match="cannot sell"):
        broker.submit(sell, approved(sell, tmp_path), 100.0)
    with pytest.raises(PermissionError):
        broker.submit(big, approved(order(qty=1), tmp_path), 1.0)


def test_factory_defaults_to_simulator_and_needs_keys_for_alpaca() -> None:
    assert isinstance(make_broker(Settings()), SimulatedBroker)
    with pytest.raises(BrokerError):
        make_broker(Settings(STOCKAGENT_BROKER="alpaca"))
