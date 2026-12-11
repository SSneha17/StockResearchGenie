from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd
import pytest
from typer.testing import CliRunner

from stockagent import cli
from stockagent.llm import ClaudeClient
from stockagent.rag import pipeline, sources
from stockagent.rag.embed import HashEmbedder
from stockagent.rag.rerank import Reranker
from stockagent.rag.sources import YFinanceSource
from tests.fakes import FakeMessages
from tests.rag_fixtures import FakeSource
from tests.unit.test_research_agent import _cited_response

runner = CliRunner()


class FakeYahooTicker:
    news: ClassVar[Any] = [
        {  # newer nested shape
            "content": {
                "title": "Chip demand soars",
                "summary": "Demand rose.",
                "pubDate": "2026-12-08T10:00:00Z",
                "canonicalUrl": {"url": "https://example.com/a"},
                "provider": {"displayName": "Example Wire"},
            }
        },
        {  # older flat shape
            "title": "Old style headline",
            "publisher": "Old Wire",
            "link": "https://example.com/b",
            "providerPublishTime": 1765000000,
        },
        {"content": {"title": ""}},  # no title: skipped
    ]

    def history(self, period: str, interval: str) -> pd.DataFrame:
        index = pd.to_datetime(["2026-12-08", "2026-12-09"])
        return pd.DataFrame(
            {
                "Open": [10.0, 11.0],
                "High": [12.0, 13.0],
                "Low": [9.0, 10.0],
                "Close": [11.0, 12.0],
                "Volume": [100, 200],
            },
            index=index,
        )

    @property
    def earnings_dates(self) -> pd.DataFrame:
        index = pd.to_datetime(["2027-01-27", "2026-10-28"])
        return pd.DataFrame(
            {
                "EPS Estimate": [1.7, 1.5],
                "Reported EPS": [float("nan"), 1.6],
                "Surprise(%)": [float("nan"), 6.7],
            },
            index=index,
        )


class FakeYahoo(YFinanceSource):
    def _ticker(self, symbol: str) -> Any:
        return FakeYahooTicker()


def test_yfinance_source_parses_prices() -> None:
    bars = FakeYahoo().price_history("NVDA")
    assert [b.day for b in bars] == [date(2026, 12, 8), date(2026, 12, 9)]
    assert bars[-1].close == 12.0 and bars[-1].volume == 200


def test_yfinance_source_parses_both_news_shapes() -> None:
    items = FakeYahoo().news("NVDA")
    assert [i.title for i in items] == ["Chip demand soars", "Old style headline"]
    assert items[0].url == "https://example.com/a" and items[0].publisher == "Example Wire"
    assert items[1].url == "https://example.com/b" and items[1].publisher == "Old Wire"


def test_yfinance_source_parses_earnings_with_missing_values() -> None:
    events = FakeYahoo().earnings("NVDA")
    upcoming = next(e for e in events if e.day == "2027-01-27")
    assert upcoming.eps_reported is None and upcoming.eps_estimate == 1.7
    reported = next(e for e in events if e.day == "2026-10-28")
    assert reported.eps_reported == 1.6


def test_empty_price_history_is_an_error() -> None:
    class Empty(FakeYahoo):
        def _ticker(self, symbol: str) -> Any:
            ticker = FakeYahooTicker()
            ticker.history = lambda period, interval: pd.DataFrame()  # type: ignore[method-assign,assignment]
            return ticker

    with pytest.raises(ValueError, match="No price data"):
        Empty().price_history("ZZZZ")


def _prepare_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("STOCKAGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STOCKAGENT_WATCHLIST", "AAPL,MSFT,NVDA")


def test_ingest_index_research_flow(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _prepare_env(monkeypatch, tmp_path)
    monkeypatch.setattr(sources, "YFinanceSource", lambda: FakeSource(["AAPL", "MSFT", "NVDA"]))
    monkeypatch.setattr(pipeline, "default_embedder", lambda settings: HashEmbedder())

    class KeepOrder:
        def rerank(self, query: str, hits: Any, top_k: int) -> Any:
            return list(hits)[:top_k]

    reranker: Reranker = KeepOrder()
    monkeypatch.setattr(pipeline, "default_reranker", lambda settings: reranker)

    result = runner.invoke(cli.app, ["ingest"])
    assert result.exit_code == 0, result.output
    assert "AAPL: ok" in result.output
    assert (tmp_path / "data" / "raw" / "NVDA" / "prices.csv").exists()

    result = runner.invoke(cli.app, ["index"])
    assert result.exit_code == 0, result.output
    assert "Indexed" in result.output

    def fake_init(self: ClaudeClient, settings: Any, messages: Any = None) -> None:
        self._settings = settings
        self._messages = FakeMessages(_cited_response(0))

    monkeypatch.setattr(ClaudeClient, "__init__", fake_init)
    result = runner.invoke(cli.app, ["research", "What is NVDA's 52-week high?"])
    assert result.exit_code == 0, result.output
    assert "Sources" in result.output
    assert "NVDA price snapshot" in result.output
    assert "not financial advice" in result.output

    qs = tmp_path / "q.yaml"
    qs.write_text(
        'questions:\n  - {id: a, category: snapshot, question: "NVDA 52-week high",'
        ' expected: ["NVDA:snapshot"]}\n',
        encoding="utf-8",
    )
    result = runner.invoke(cli.app, ["eval-rag", "--dataset", str(qs), "--details"])
    assert result.exit_code == 0, result.output
    assert "hybrid + rerank" in result.output


def test_index_without_ingest_is_friendly(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _prepare_env(monkeypatch, tmp_path)
    monkeypatch.setattr(pipeline, "default_embedder", lambda settings: HashEmbedder())
    result = runner.invoke(cli.app, ["index"])
    assert result.exit_code == 1
    assert "stockagent ingest" in result.output


def test_ingest_reports_a_failing_ticker_and_continues(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _prepare_env(monkeypatch, tmp_path)
    good = FakeSource(["AAPL", "NVDA"])

    class Flaky:
        def price_history(self, ticker: str) -> Any:
            if ticker == "MSFT":
                raise ValueError("No price data returned for MSFT")
            return good.price_history(ticker)

        news = good.news
        earnings = good.earnings

    monkeypatch.setattr(sources, "YFinanceSource", lambda: Flaky())
    result = runner.invoke(cli.app, ["ingest"])
    assert result.exit_code == 0
    assert "MSFT: failed" in result.output
    assert "NVDA: ok" in result.output
