"""Chunking: turn raw files into small, self-contained, citable pieces of text.

Each chunk states its ticker and period in the text itself, so it still makes sense
when retrieved alone. Metadata carries the same facts for filtering.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from stockagent.rag.ingest import read_earnings, read_news, read_prices
from stockagent.rag.models import Chunk, EarningsEvent, NewsItem, PriceBar
from stockagent.rag.stats import PriceStats, compute_stats

MAX_CHARS = 1600
OVERLAP_CHARS = 200
MAX_NEWS = 10
YAHOO_HISTORY = "https://finance.yahoo.com/quote/{ticker}/history"
YAHOO_EARNINGS = "https://finance.yahoo.com/quote/{ticker}/analysis"


def split_text(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Split long text on sentence ends into pieces of at most ``max_chars`` with overlap."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            cut = text.rfind(". ", start + max_chars // 2, end)
            if cut != -1:
                end = cut + 1
        pieces.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _signed(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.1f}%"


def _vs_average(price: float, average: float | None) -> str:
    if average is None:
        return "n/a"
    side = "above" if price >= average else "below"
    return f"{_money(average)} (price is {side} it)"


def snapshot_chunk(ticker: str, stats: PriceStats, next_earnings: str | None) -> Chunk:
    side_50 = _vs_average(stats.last_close, stats.sma_50)
    side_200 = _vs_average(stats.last_close, stats.sma_200)
    text = (
        f"{ticker} snapshot as of {stats.as_of.isoformat()}. "
        f"Last close {_money(stats.last_close)}. "
        f"52-week high {_money(stats.high_52w)} on {stats.high_52w_date.isoformat()}; "
        f"the price is {abs(stats.pct_below_high):.1f}% below its 52-week high. "
        f"52-week low {_money(stats.low_52w)} on {stats.low_52w_date.isoformat()}; "
        f"the price is {stats.pct_above_low:.1f}% above its 52-week low. "
        f"50-day moving average {side_50}. 200-day moving average {side_200}. "
        f"Returns: 1 month {_signed(stats.ret_1m)}, 3 months {_signed(stats.ret_3m)}, "
        f"1 year {_signed(stats.ret_1y)}. "
        f"Average daily volume over the last 30 days: {stats.avg_volume_30d:,} shares."
    )
    if next_earnings:
        text += f" Next earnings date: {next_earnings}."
    return Chunk(
        id=f"{ticker}:snapshot",
        text=text,
        metadata={
            "ticker": ticker,
            "doc_type": "snapshot",
            "period": stats.as_of.isoformat(),
            "title": f"{ticker} price snapshot, {stats.as_of.isoformat()}",
            "source_url": YAHOO_HISTORY.format(ticker=ticker),
        },
    )


def monthly_chunks(ticker: str, bars: Sequence[PriceBar]) -> list[Chunk]:
    by_month: dict[str, list[PriceBar]] = defaultdict(list)
    for bar in sorted(bars, key=lambda b: b.day):
        by_month[bar.day.strftime("%Y-%m")].append(bar)
    last_month = max(by_month) if by_month else ""
    chunks: list[Chunk] = []
    for month, days in by_month.items():
        first, last = days[0], days[-1]
        high = max(days, key=lambda b: b.high)
        low = min(days, key=lambda b: b.low)
        change = (last.close / first.open - 1.0) * 100.0
        label = date.fromisoformat(f"{month}-01").strftime("%B %Y")
        partial = " (month so far)" if month == last_month else ""
        text = (
            f"{ticker} price summary for {label}{partial}. "
            f"Opened at {_money(first.open)} and closed at {_money(last.close)}, "
            f"a change of {change:+.1f}%. "
            f"Month high {_money(high.high)} on {high.day.isoformat()}; "
            f"month low {_money(low.low)} on {low.day.isoformat()}. "
            f"Average daily volume {int(sum(d.volume for d in days) / len(days)):,} shares "
            f"over {len(days)} trading days."
        )
        chunks.append(
            Chunk(
                id=f"{ticker}:month:{month}",
                text=text,
                metadata={
                    "ticker": ticker,
                    "doc_type": "month",
                    "period": month,
                    "title": f"{ticker} price summary, {label}",
                    "source_url": YAHOO_HISTORY.format(ticker=ticker),
                },
            )
        )
    return chunks


def news_chunks(ticker: str, items: Sequence[NewsItem]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for index, item in enumerate(items[:MAX_NEWS]):
        body = f"{ticker} news: {item.title}. Published {item.published} by {item.publisher}. "
        for part, piece in enumerate(split_text(f"{body}{item.summary}")):
            chunk_id = f"{ticker}:news:{index}" + (f":{part}" if part else "")
            chunks.append(
                Chunk(
                    id=chunk_id,
                    text=piece,
                    metadata={
                        "ticker": ticker,
                        "doc_type": "news",
                        "period": item.published,
                        "title": item.title,
                        "source_url": item.url,
                    },
                )
            )
    return chunks


def next_earnings_date(events: Sequence[EarningsEvent], today: date) -> str | None:
    upcoming = sorted(
        e.day for e in events if e.day >= today.isoformat() and e.eps_reported is None
    )
    return upcoming[0] if upcoming else None


def earnings_chunk(ticker: str, events: Sequence[EarningsEvent], today: date) -> Chunk | None:
    if not events:
        return None
    reported = sorted((e for e in events if e.eps_reported is not None), key=lambda e: e.day)[-4:]
    upcoming = next_earnings_date(events, today)
    parts = [f"{ticker} earnings."]
    if upcoming:
        parts.append(f"Next earnings date: {upcoming}.")
    for event in reversed(reported):
        estimate = "n/a" if event.eps_estimate is None else f"{event.eps_estimate:.2f}"
        surprise = "n/a" if event.surprise_pct is None else f"{event.surprise_pct:+.1f}%"
        parts.append(
            f"On {event.day} reported EPS {event.eps_reported:.2f} versus an estimate of "
            f"{estimate} (surprise {surprise})."
        )
    return Chunk(
        id=f"{ticker}:earnings",
        text=" ".join(parts),
        metadata={
            "ticker": ticker,
            "doc_type": "earnings",
            "period": upcoming or "",
            "title": f"{ticker} earnings dates and results",
            "source_url": YAHOO_EARNINGS.format(ticker=ticker),
        },
    )


def chunk_ticker_dir(directory: Path, today: date | None = None) -> list[Chunk]:
    """Build every chunk for one ticker from its raw files."""
    ticker = directory.name.upper()
    bars = read_prices(directory / "prices.csv")
    events = read_earnings(directory / "earnings.json")
    stats = compute_stats(bars)
    reference_day = today or stats.as_of

    chunks = [snapshot_chunk(ticker, stats, next_earnings_date(events, reference_day))]
    chunks += monthly_chunks(ticker, bars)
    chunks += news_chunks(ticker, read_news(directory / "news.json"))
    earnings = earnings_chunk(ticker, events, reference_day)
    if earnings:
        chunks.append(earnings)
    return chunks


def chunk_all(raw_dir: Path, tickers: Sequence[str], today: date | None = None) -> list[Chunk]:
    chunks: list[Chunk] = []
    for ticker in tickers:
        directory = raw_dir / ticker.upper()
        if not (directory / "prices.csv").exists():
            raise FileNotFoundError(f"No data for {ticker}. Run `stockagent ingest` first.")
        chunks += chunk_ticker_dir(directory, today)
    return chunks
