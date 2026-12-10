from __future__ import annotations

import pytest

from stockagent.llm.pricing import cost_usd


def test_opus_cost() -> None:
    # 1M in at $4 + 1M out at $20
    assert cost_usd(
        "claude-opus-5-5", input_tokens=1_000_000, output_tokens=1_000_000
    ) == pytest.approx(24.0)


def test_haiku_cost_small_call() -> None:
    cost = cost_usd("claude-haiku-5-5", input_tokens=1000, output_tokens=200)
    assert cost == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1_000_000)


def test_cache_tokens_counted() -> None:
    cost = cost_usd(
        "claude-opus-5-5",
        input_tokens=0,
        output_tokens=0,
        cache_read_tokens=1_000_000,
        cache_write_tokens=1_000_000,
    )
    assert cost == pytest.approx(0.20 + 4.00 * 1.25)


def test_unknown_model_has_no_price() -> None:
    assert cost_usd("some-other-model", input_tokens=10, output_tokens=10) is None
