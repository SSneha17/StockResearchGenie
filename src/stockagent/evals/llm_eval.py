"""LLM evals over recorded responses: router choice and trade-intent extraction.

Scores are exact-match accuracy against labels in ``evals/datasets/``. Replay needs no API
call, so CI runs these for free and fails if accuracy drops below the threshold.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from stockagent.agents.router import RouterAgent
from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from stockagent.prompts import load_prompt
from stockagent.trading.models import TradeIntent

EVAL_MODEL = "claude-haiku-5-5"  # fixed, so recordings stay valid whatever .env says
SUITES = ("router", "trade")


@dataclass
class EvalReport:
    suite: str
    total: int = 0
    correct: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        return self.correct / self.total if self.total else 0.0


def eval_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"model": EVAL_MODEL})


def _cases(path: Path) -> list[dict[str, Any]]:
    return list(yaml.safe_load(path.read_text(encoding="utf-8")))


def run_router_eval(claude: ClaudeClient, dataset: Path) -> EvalReport:
    router = RouterAgent(claude, load_prompt("router", "v1"))
    report = EvalReport("router")
    for case in _cases(dataset):
        plan, _ = router.route(case["question"])
        report.total += 1
        if set(plan.agents) == set(case["agents"]):
            report.correct += 1
        else:
            report.failures.append(
                f"{case['id']}: expected {sorted(case['agents'])}, got {sorted(plan.agents)}"
            )
    return report


def _trade_matches(intent: TradeIntent, case: dict[str, Any]) -> bool:
    if not case["is_order"]:
        return not intent.is_order
    return (
        intent.is_order
        and intent.ticker.upper() == case["ticker"]
        and intent.side == case["side"]
        and intent.qty == case["qty"]
    )


def run_trade_eval(claude: ClaudeClient, dataset: Path) -> EvalReport:
    prompt = load_prompt("trader", "v1")
    report = EvalReport("trade")
    for case in _cases(dataset):
        intent, _ = claude.ask_structured(
            case["instruction"], TradeIntent, system=prompt.text, effort="low"
        )
        report.total += 1
        if _trade_matches(intent, case):
            report.correct += 1
        else:
            report.failures.append(
                f"{case['id']}: got is_order={intent.is_order} {intent.side} {intent.qty} "
                f"{intent.ticker!r} for {case['instruction']!r}"
            )
    return report


def run_suite(suite: str, claude: ClaudeClient, datasets_dir: Path) -> EvalReport:
    if suite == "router":
        return run_router_eval(claude, datasets_dir / "router.yaml")
    if suite == "trade":
        return run_trade_eval(claude, datasets_dir / "trade.yaml")
    raise ValueError(f"Unknown suite {suite!r}. Choose from {', '.join(SUITES)}.")
