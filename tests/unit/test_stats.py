from __future__ import annotations

from datetime import date, timedelta

import pytest

from stockagent.rag.models import PriceBar
from stockagent.rag.stats import compute_stats
from tests.rag_fixtures import make_bars


def _bar(day: date, close: float, high: float | None = None, low: float | None = None) -> PriceBar:
    return PriceBar(day, close, high or close, low or close, close, 1000)


def test_requires_data() -> None:
    with pytest.raises(ValueError):
        compute_stats([])


def test_52_week_range_and_distance() -> None:
    end = date(2026, 12, 9)
    bars = [
        _bar(end - timedelta(days=500), 500, high=500, low=500),  # outside the window
        _bar(end - timedelta(days=100), 150, high=200, low=140),
        _bar(end - timedelta(days=50), 120, high=125, low=80),
        _bar(end, 100, high=105, low=98),
    ]
    stats = compute_stats(bars)
    assert stats.high_52w == 200
    assert stats.high_52w_date == end - timedelta(days=100)
    assert stats.low_52w == 80
    assert stats.pct_below_high == pytest.approx(-50.0)
    assert stats.pct_above_low == pytest.approx(25.0)
    assert stats.last_close == 100


def test_moving_averages_and_returns_need_enough_history() -> None:
    short = compute_stats(make_bars(0, n=30))
    assert short.sma_50 is None and short.sma_200 is None and short.ret_1y is None
    assert short.ret_1m is not None

    full = compute_stats(make_bars(0, n=300))
    assert full.sma_50 is not None and full.sma_200 is not None
    assert full.ret_1y is not None


def test_sma_value() -> None:
    bars = [_bar(date(2026, 1, 1) + timedelta(days=i), float(i + 1)) for i in range(50)]
    assert compute_stats(bars).sma_50 == pytest.approx(25.5)


def test_input_order_does_not_matter() -> None:
    bars = make_bars(1, n=100)
    assert compute_stats(list(reversed(bars))) == compute_stats(bars)
