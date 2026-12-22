from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from stockagent.config import Settings
from stockagent.evals.llm_eval import eval_settings, run_router_eval, run_suite, run_trade_eval
from stockagent.evals.recording import (
    BudgetExceededError,
    RecordingMessages,
    RecordingMissingError,
    ReplayMessages,
    request_key,
)
from stockagent.llm import ClaudeClient
from tests.fakes import FakeMessages, fake_response

ROOT = Path(__file__).resolve().parents[2]


def test_record_then_replay_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "rec.json"
    recorder = RecordingMessages(FakeMessages(fake_response("recorded text")), path)
    ClaudeClient(Settings(), messages=recorder).ask("q")
    assert recorder.calls == 1 and recorder.spent_usd > 0
    reply = ClaudeClient(Settings(), messages=ReplayMessages(path)).ask("q")
    assert reply.text == "recorded text" and reply.model == "claude-haiku-5-5"


def test_replay_fails_loudly_when_request_changed(tmp_path: Path) -> None:
    path = tmp_path / "rec.json"
    ClaudeClient(Settings(), messages=RecordingMessages(FakeMessages(), path)).ask("q")
    with pytest.raises(RecordingMissingError, match="record"):
        ClaudeClient(Settings(), messages=ReplayMessages(path)).ask("a different prompt")
    with pytest.raises(RecordingMissingError, match="No recording"):
        ReplayMessages(tmp_path / "missing.json")


def test_budget_cap_stops_recording(tmp_path: Path) -> None:
    recorder = RecordingMessages(FakeMessages(), tmp_path / "r.json", budget_usd=0.0001)
    client = ClaudeClient(Settings(), messages=recorder)
    client.ask("one")  # 1000 in + 200 out on Haiku is about $0.0002, over the cap
    with pytest.raises(BudgetExceededError):
        client.ask("two")


def test_request_key_ignores_irrelevant_fields_and_order() -> None:
    a = {"model": "m", "messages": [1], "max_tokens": 5}
    b = {"messages": [1], "model": "m", "max_tokens": 999}
    assert request_key(a) == request_key(b)
    assert request_key(a) != request_key({**a, "model": "other"})


class RouterScript:
    """Answers the router with a fixed plan per question text."""

    def __init__(self, plans: dict[str, list[str]]) -> None:
        self.plans = plans

    def create(self, **kwargs: Any) -> Any:
        question = kwargs["messages"][0]["content"]
        agents = self.plans.get(question, [])
        return fake_response(json.dumps({"agents": agents, "tickers": [], "reason": "r"}))


def test_router_eval_scores_and_lists_failures(tmp_path: Path) -> None:
    dataset = tmp_path / "router.yaml"
    dataset.write_text(
        "- {id: a, question: Q1, agents: [market]}\n- {id: b, question: Q2, agents: [research]}\n"
    )
    claude = ClaudeClient(Settings(), messages=RouterScript({"Q1": ["market"], "Q2": ["market"]}))
    report = run_router_eval(claude, dataset)
    assert (report.correct, report.total, report.score) == (1, 2, 0.5)
    assert "b: expected ['research'], got ['market']" in report.failures[0]


class TradeScript:
    def create(self, **kwargs: Any) -> Any:
        text = kwargs["messages"][0]["content"]
        buy = "buy" in text
        body = {
            "is_order": buy,
            "ticker": "NVDA" if buy else "",
            "side": "buy",
            "qty": 2 if buy else 0,
            "rationale": "r",
        }
        return fake_response(json.dumps(body))


def test_trade_eval_checks_every_field(tmp_path: Path) -> None:
    dataset = tmp_path / "trade.yaml"
    dataset.write_text(
        "- {id: a, instruction: buy 2 NVDA, is_order: true, ticker: NVDA, side: buy, qty: 2}\n"
        "- {id: b, instruction: buy 3 NVDA, is_order: true, ticker: NVDA, side: buy, qty: 3}\n"
        "- {id: c, instruction: tell me, is_order: false}\n"
    )
    report = run_trade_eval(ClaudeClient(Settings(), messages=TradeScript()), dataset)
    assert (report.correct, report.total) == (2, 3) and "b:" in report.failures[0]


def test_run_suite_rejects_unknown_and_datasets_are_valid() -> None:
    claude = ClaudeClient(Settings(), messages=FakeMessages())
    with pytest.raises(ValueError, match="Unknown suite"):
        run_suite("nope", claude, ROOT / "evals/datasets")
    import yaml

    for name in ("router", "trade"):
        cases = yaml.safe_load((ROOT / "evals/datasets" / f"{name}.yaml").read_text())
        assert len({c["id"] for c in cases}) == len(cases) >= 10


def test_eval_settings_pin_the_model() -> None:
    assert eval_settings(Settings(STOCKAGENT_MODEL="claude-opus-5-5")).model == "claude-haiku-5-5"
