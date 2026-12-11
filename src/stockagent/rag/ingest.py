"""Ingest: pull data for each ticker and save it as plain files under data/raw/<TICKER>/.

Saving raw files keeps the index rebuildable offline and makes every answer traceable.
Each section (prices, news, earnings) fails on its own: a missing news feed does not stop
the prices from being saved.
"""

from __future__ import annotations

import csv
import json
import logging
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from pathlib import Path

from stockagent.rag.models import EarningsEvent, NewsItem, PriceBar
from stockagent.rag.sources import MarketDataSource

log = logging.getLogger(__name__)

PRICE_FIELDS = ["date", "open", "high", "low", "close", "volume"]


def ticker_dir(raw_dir: Path, ticker: str) -> Path:
    return raw_dir / ticker.upper()


def write_prices(path: Path, bars: Sequence[PriceBar]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(PRICE_FIELDS)
        for bar in bars:
            writer.writerow(
                [bar.day.isoformat(), bar.open, bar.high, bar.low, bar.close, bar.volume]
            )


def read_prices(path: Path) -> list[PriceBar]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [
            PriceBar(
                day=date.fromisoformat(row["date"]),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=int(float(row["volume"])),
            )
            for row in csv.DictReader(handle)
        ]


def read_news(path: Path) -> list[NewsItem]:
    if not path.exists():
        return []
    return [NewsItem(**item) for item in json.loads(path.read_text(encoding="utf-8"))]


def read_earnings(path: Path) -> list[EarningsEvent]:
    if not path.exists():
        return []
    return [EarningsEvent(**item) for item in json.loads(path.read_text(encoding="utf-8"))]


def ingest_ticker(
    source: MarketDataSource, ticker: str, raw_dir: Path, *, fetched_on: date | None = None
) -> list[str]:
    """Fetch and save one ticker. Returns warnings for sections that failed."""
    ticker = ticker.upper()
    out = ticker_dir(raw_dir, ticker)
    out.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    # Prices are required: without them there is nothing to research.
    write_prices(out / "prices.csv", source.price_history(ticker))

    try:
        news = source.news(ticker)
        (out / "news.json").write_text(
            json.dumps([asdict(n) for n in news], indent=2), encoding="utf-8"
        )
    except Exception as exc:
        warnings.append(f"{ticker}: news skipped ({exc})")

    try:
        earnings = source.earnings(ticker)
        (out / "earnings.json").write_text(
            json.dumps([asdict(e) for e in earnings], indent=2), encoding="utf-8"
        )
    except Exception as exc:
        warnings.append(f"{ticker}: earnings skipped ({exc})")

    meta = {"ticker": ticker, "fetched_on": (fetched_on or date.today()).isoformat()}
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for warning in warnings:
        log.warning(warning)
    return warnings


def ingest_all(
    source: MarketDataSource, tickers: Sequence[str], raw_dir: Path
) -> dict[str, list[str]]:
    """Ingest every ticker. Returns warnings by ticker; a ticker whose prices fail raises."""
    return {ticker.upper(): ingest_ticker(source, ticker, raw_dir) for ticker in tickers}
