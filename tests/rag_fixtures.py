"""Synthetic market data for offline tests."""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

from stockagent.rag.ingest import ingest_all
from stockagent.rag.models import EarningsEvent, NewsItem, PriceBar

END = date(2026, 12, 9)


def make_bars(seed: int, n: int = 420, end: date = END) -> list[PriceBar]:
    """Business days ending at ``end``; a gentle trend plus a wave, different per seed."""
    days: list[date] = []
    current = end
    while len(days) < n:
        if current.weekday() < 5:
            days.append(current)
        current -= timedelta(days=1)
    days.reverse()
    bars = []
    for i, day in enumerate(days):
        close = 100 + seed * 20 + i * 0.1 * (seed + 1) + 8 * math.sin(i / (9 + seed))
        bars.append(
            PriceBar(
                day=day,
                open=close - 0.5,
                high=close + 1.5,
                low=close - 1.5,
                close=close,
                volume=1_000_000 + seed * 100_000 + i,
            )
        )
    return bars


class FakeSource:
    def __init__(self, tickers: list[str], *, fail_news: bool = False) -> None:
        self._seeds = {t: i for i, t in enumerate(tickers)}
        self._fail_news = fail_news

    def price_history(self, ticker: str) -> list[PriceBar]:
        return make_bars(self._seeds[ticker])

    def news(self, ticker: str) -> list[NewsItem]:
        if self._fail_news:
            raise RuntimeError("news feed down")
        return [
            NewsItem(
                title=f"{ticker} launches new product line",
                summary=f"{ticker} announced a new product line aimed at enterprise customers.",
                published="2026-12-08",
                publisher="Example Wire",
                url=f"https://example.com/{ticker}/news/1",
            )
        ]

    def earnings(self, ticker: str) -> list[EarningsEvent]:
        return [
            EarningsEvent("2026-10-28", 1.50, 1.62, 8.0),
            EarningsEvent("2026-07-29", 1.40, 1.38, -1.4),
            EarningsEvent("2027-01-27", 1.70, None, None),
        ]


TICKERS = ["AAPL", "MSFT", "NVDA"]


def write_raw(raw_dir: Path, tickers: list[str] | None = None) -> list[str]:
    tickers = tickers or TICKERS
    ingest_all(FakeSource(tickers), tickers, raw_dir)
    return tickers
