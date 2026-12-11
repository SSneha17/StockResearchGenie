"""Price statistics computed from daily bars: 52-week range, moving averages, returns."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from stockagent.rag.models import PriceBar

TRADING_DAYS = {"1m": 21, "3m": 63, "1y": 252}


@dataclass(frozen=True)
class PriceStats:
    as_of: date
    last_close: float
    high_52w: float
    high_52w_date: date
    low_52w: float
    low_52w_date: date
    pct_below_high: float
    pct_above_low: float
    sma_50: float | None
    sma_200: float | None
    ret_1m: float | None
    ret_3m: float | None
    ret_1y: float | None
    avg_volume_30d: int


def _pct(new: float, old: float) -> float:
    return (new / old - 1.0) * 100.0


def _sma(closes: Sequence[float], n: int) -> float | None:
    if len(closes) < n:
        return None
    return sum(closes[-n:]) / n


def _ret(closes: Sequence[float], n: int) -> float | None:
    if len(closes) <= n:
        return None
    return _pct(closes[-1], closes[-1 - n])


def compute_stats(bars: Sequence[PriceBar]) -> PriceStats:
    """Compute stats from bars sorted oldest to newest."""
    if not bars:
        raise ValueError("compute_stats needs at least one price bar")
    ordered = sorted(bars, key=lambda b: b.day)
    last = ordered[-1]
    window_start = last.day - timedelta(days=365)
    window = [b for b in ordered if b.day > window_start] or ordered

    high_bar = max(window, key=lambda b: b.high)
    low_bar = min(window, key=lambda b: b.low)
    closes = [b.close for b in ordered]
    recent_volumes = [b.volume for b in ordered[-30:]]

    return PriceStats(
        as_of=last.day,
        last_close=last.close,
        high_52w=high_bar.high,
        high_52w_date=high_bar.day,
        low_52w=low_bar.low,
        low_52w_date=low_bar.day,
        pct_below_high=_pct(last.close, high_bar.high),
        pct_above_low=_pct(last.close, low_bar.low),
        sma_50=_sma(closes, 50),
        sma_200=_sma(closes, 200),
        ret_1m=_ret(closes, TRADING_DAYS["1m"]),
        ret_3m=_ret(closes, TRADING_DAYS["3m"]),
        ret_1y=_ret(closes, TRADING_DAYS["1y"]),
        avg_volume_30d=int(sum(recent_volumes) / len(recent_volumes)),
    )
