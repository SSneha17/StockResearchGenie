from __future__ import annotations

import pytest
from pydantic import ValidationError

from stockagent.config import Settings


def test_defaults_are_safe() -> None:
    s = Settings()
    assert s.model == "claude-haiku-5-5"
    assert s.effort == "low"
    assert s.watchlist == ["AAPL", "MSFT", "NVDA", "JPM", "XOM"]
    assert "paper-api" in s.alpaca_base_url
    assert s.anthropic_api_key is None


def test_watchlist_parsed_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOCKAGENT_WATCHLIST", " aapl, tsla ,")
    assert Settings().watchlist == ["AAPL", "TSLA"]


def test_empty_api_key_means_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert Settings().anthropic_api_key is None


@pytest.mark.parametrize(
    "url",
    [
        "https://api.alpaca.markets",
        "https://paper-api.alpaca.markets.evil.example",
        "http://localhost:8080",
    ],
)
def test_live_or_unknown_alpaca_url_refused(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("ALPACA_BASE_URL", url)
    with pytest.raises(ValidationError, match="paper trading only"):
        Settings()


def test_invalid_effort_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOCKAGENT_EFFORT", "turbo")
    with pytest.raises(ValidationError):
        Settings()


def test_reads_dotenv_file(tmp_path: object) -> None:
    from pathlib import Path

    Path(".env").write_text("STOCKAGENT_MODEL=claude-opus-5-5\n", encoding="utf-8")
    assert Settings().model == "claude-opus-5-5"
