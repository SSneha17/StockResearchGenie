from __future__ import annotations

import pytest

from yfinance_mcp.service import DemoBackend, MarketDataError, MarketService, validate_ticker


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class CountingBackend(DemoBackend):
    def __init__(self) -> None:
        self.quote_calls = 0

    def quote(self, ticker: str) -> dict[str, object]:
        self.quote_calls += 1
        return super().quote(ticker)


def test_validate_ticker_normalizes_and_rejects() -> None:
    assert validate_ticker(" nvda ") == "NVDA"
    assert validate_ticker("brk-b") == "BRK-B"
    for bad in ("", "TOOLONGX", "N VDA", "NVDA;DROP", "123"):
        with pytest.raises(MarketDataError):
            validate_ticker(bad)


def test_quote_is_cached_for_60_seconds() -> None:
    clock, backend = Clock(), CountingBackend()
    service = MarketService(backend, clock)
    assert service.get_quote("NVDA")["cached"] is False
    clock.now = 59
    assert service.get_quote("nvda")["cached"] is True
    assert backend.quote_calls == 1
    clock.now = 61
    assert service.get_quote("NVDA")["cached"] is False
    assert backend.quote_calls == 2


def test_52w_range_computes_percentages_in_code() -> None:
    data = MarketService(DemoBackend()).get_52w_range("NVDA")
    assert data["price"] == 180.0
    assert data["high_52w"] == 225.0
    assert data["pct_below_high"] == 20.0
    assert data["pct_above_low"] == 66.67


def test_history_validates_period_and_returns_rows() -> None:
    service = MarketService(DemoBackend())
    assert len(service.get_price_history("AAPL", "5d")["rows"]) == 3
    with pytest.raises(MarketDataError, match="period"):
        service.get_price_history("AAPL", "10y")


def test_unknown_ticker_is_a_data_error() -> None:
    with pytest.raises(MarketDataError):
        MarketService(DemoBackend()).get_quote("ZZZZ")
