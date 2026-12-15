"""Market-data logic behind the MCP tools: validation, caching, and two backends.

Kept free of any MCP code so it can be tested directly. The MCP layer in ``server.py``
only exposes these methods as tools.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any, ClassVar, Protocol

TICKER_RE = re.compile(r"^[A-Z]{1,5}([.-][A-Z])?$")
PERIODS = ("5d", "1mo", "3mo", "6mo", "1y")
QUOTE_TTL_SECONDS = 60.0


class MarketDataError(ValueError):
    """A tool call was invalid or the data source had nothing for it."""


class Backend(Protocol):
    def quote(self, ticker: str) -> dict[str, Any]: ...
    def history(self, ticker: str, period: str) -> list[dict[str, Any]]: ...
    def year_range(self, ticker: str) -> dict[str, Any]: ...


def validate_ticker(raw: str) -> str:
    """Upper-case and check the ticker shape, so odd input never reaches the data source."""
    ticker = raw.strip().upper()
    if not TICKER_RE.match(ticker):
        raise MarketDataError(f"Invalid ticker {raw!r}. Use 1-5 letters, e.g. NVDA.")
    return ticker


class MarketService:
    def __init__(self, backend: Backend, clock: Callable[[], float] = time.monotonic) -> None:
        self._backend = backend
        self._clock = clock
        self._quotes: dict[str, tuple[float, dict[str, Any]]] = {}

    def get_quote(self, ticker: str) -> dict[str, Any]:
        symbol = validate_ticker(ticker)
        now = self._clock()
        cached = self._quotes.get(symbol)
        if cached and now - cached[0] < QUOTE_TTL_SECONDS:
            return {**cached[1], "cached": True}
        data = {"ticker": symbol, **self._backend.quote(symbol)}
        self._quotes[symbol] = (now, data)
        return {**data, "cached": False}

    def get_price_history(self, ticker: str, period: str = "1mo") -> dict[str, Any]:
        symbol = validate_ticker(ticker)
        if period not in PERIODS:
            raise MarketDataError(f"Invalid period {period!r}. Choose one of {', '.join(PERIODS)}.")
        rows = self._backend.history(symbol, period)
        if not rows:
            raise MarketDataError(f"No price history found for {symbol}.")
        return {"ticker": symbol, "period": period, "rows": rows}

    def get_52w_range(self, ticker: str) -> dict[str, Any]:
        """52-week high and low, plus how far the latest price sits from each (computed here)."""
        symbol = validate_ticker(ticker)
        rng = self._backend.year_range(symbol)
        price = self.get_quote(symbol)["price"]
        high, low = rng["high_52w"], rng["low_52w"]
        return {
            "ticker": symbol,
            "price": price,
            "high_52w": high,
            "low_52w": low,
            "pct_below_high": round((high - price) / high * 100, 2),
            "pct_above_low": round((price - low) / low * 100, 2),
        }


class YahooBackend:
    """Live data from Yahoo Finance via yfinance (unofficial, so it can break or lag)."""

    def quote(self, ticker: str) -> dict[str, Any]:
        import yfinance as yf

        info = yf.Ticker(ticker).fast_info
        price = info.get("lastPrice")
        if price is None:
            raise MarketDataError(f"No quote found for {ticker}.")
        return {
            "price": round(float(price), 2),
            "previous_close": round(float(info.get("previousClose") or price), 2),
            "currency": info.get("currency") or "USD",
        }

    def history(self, ticker: str, period: str) -> list[dict[str, Any]]:
        import yfinance as yf

        frame = yf.Ticker(ticker).history(period=period)
        return [
            {"date": idx.strftime("%Y-%m-%d"), "close": round(float(row["Close"]), 2)}
            for idx, row in frame.iterrows()
        ]

    def year_range(self, ticker: str) -> dict[str, Any]:
        import yfinance as yf

        info = yf.Ticker(ticker).fast_info
        high, low = info.get("yearHigh"), info.get("yearLow")
        if high is None or low is None:
            raise MarketDataError(f"No 52-week range found for {ticker}.")
        return {"high_52w": round(float(high), 2), "low_52w": round(float(low), 2)}


class DemoBackend:
    """Fixed, deterministic numbers for offline tests and demos. Never used by default."""

    PRICES: ClassVar[dict[str, float]] = {
        "NVDA": 180.0,
        "AAPL": 230.0,
        "MSFT": 450.0,
        "JPM": 240.0,
        "XOM": 110.0,
    }

    def _price(self, ticker: str) -> float:
        if ticker not in self.PRICES:
            raise MarketDataError(f"No quote found for {ticker}.")
        return self.PRICES[ticker]

    def quote(self, ticker: str) -> dict[str, Any]:
        price = self._price(ticker)
        return {"price": price, "previous_close": round(price * 0.99, 2), "currency": "USD"}

    def history(self, ticker: str, period: str) -> list[dict[str, Any]]:
        price = self._price(ticker)
        return [
            {"date": f"2026-01-{d:02d}", "close": round(price * (1 + d / 100), 2)}
            for d in (1, 2, 3)
        ]

    def year_range(self, ticker: str) -> dict[str, Any]:
        price = self._price(ticker)
        return {"high_52w": round(price * 1.25, 2), "low_52w": round(price * 0.6, 2)}
