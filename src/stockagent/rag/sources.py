"""Market data sources. The pipeline depends on the protocol, not on yfinance."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Protocol

from stockagent.rag.models import EarningsEvent, NewsItem, PriceBar

log = logging.getLogger(__name__)


class MarketDataSource(Protocol):
    def price_history(self, ticker: str) -> list[PriceBar]: ...
    def news(self, ticker: str) -> list[NewsItem]: ...
    def earnings(self, ticker: str) -> list[EarningsEvent]: ...


def _float_or_none(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN check


class YFinanceSource:
    """Pulls data from Yahoo Finance through the unofficial yfinance library."""

    def __init__(self, period: str = "2y") -> None:
        self._period = period

    def _ticker(self, symbol: str) -> Any:
        import yfinance as yf

        return yf.Ticker(symbol)

    def price_history(self, ticker: str) -> list[PriceBar]:
        frame = self._ticker(ticker).history(period=self._period, interval="1d")
        bars: list[PriceBar] = []
        for stamp, row in frame.iterrows():
            bars.append(
                PriceBar(
                    day=stamp.date(),
                    open=float(row["Open"]),
                    high=float(row["High"]),
                    low=float(row["Low"]),
                    close=float(row["Close"]),
                    volume=int(row["Volume"]),
                )
            )
        if not bars:
            raise ValueError(f"No price data returned for {ticker}")
        return bars

    def news(self, ticker: str) -> list[NewsItem]:
        items: list[NewsItem] = []
        for raw in self._ticker(ticker).news or []:
            # yfinance has shipped two shapes: flat dicts and {"content": {...}}.
            content = raw.get("content", raw)
            title = content.get("title") or ""
            if not title:
                continue
            url = (content.get("canonicalUrl") or {}).get("url") or content.get("link") or ""
            publisher = (content.get("provider") or {}).get("displayName") or content.get(
                "publisher", ""
            )
            items.append(
                NewsItem(
                    title=title,
                    summary=content.get("summary") or content.get("description") or "",
                    published=str(
                        content.get("pubDate") or content.get("providerPublishTime") or ""
                    ),
                    publisher=str(publisher),
                    url=str(url),
                )
            )
        return items

    def earnings(self, ticker: str) -> list[EarningsEvent]:
        frame = self._ticker(ticker).earnings_dates
        if frame is None or frame.empty:
            return []
        events: list[EarningsEvent] = []
        for stamp, row in frame.iterrows():
            events.append(
                EarningsEvent(
                    day=stamp.date().isoformat(),
                    eps_estimate=_float_or_none(row.get("EPS Estimate")),
                    eps_reported=_float_or_none(row.get("Reported EPS")),
                    surprise_pct=_float_or_none(row.get("Surprise(%)")),
                )
            )
        return events


def today() -> date:
    return date.today()
