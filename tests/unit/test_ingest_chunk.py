from __future__ import annotations

from datetime import date
from pathlib import Path

from stockagent.rag.chunk import (
    chunk_all,
    chunk_ticker_dir,
    earnings_chunk,
    monthly_chunks,
    next_earnings_date,
    split_text,
)
from stockagent.rag.ingest import ingest_ticker, read_prices
from stockagent.rag.models import EarningsEvent
from tests.rag_fixtures import END, FakeSource, make_bars, write_raw


def test_ingest_writes_files(tmp_path: Path) -> None:
    warnings = ingest_ticker(FakeSource(["AAPL"]), "aapl", tmp_path)
    assert warnings == []
    folder = tmp_path / "AAPL"
    assert {p.name for p in folder.iterdir()} == {
        "prices.csv",
        "news.json",
        "earnings.json",
        "meta.json",
    }
    assert read_prices(folder / "prices.csv")[-1].day == END


def test_failed_news_does_not_stop_prices(tmp_path: Path) -> None:
    warnings = ingest_ticker(FakeSource(["AAPL"], fail_news=True), "AAPL", tmp_path)
    assert len(warnings) == 1 and "news skipped" in warnings[0]
    assert (tmp_path / "AAPL" / "prices.csv").exists()
    assert not (tmp_path / "AAPL" / "news.json").exists()
    # Chunking still works without news.
    assert all(c.metadata["doc_type"] != "news" for c in chunk_ticker_dir(tmp_path / "AAPL"))


def test_split_text_short_and_long() -> None:
    assert split_text("") == []
    assert split_text("Short text.") == ["Short text."]
    long = " ".join(f"Sentence number {i} is here." for i in range(200))
    pieces = split_text(long, max_chars=300, overlap=50)
    assert len(pieces) > 3
    assert all(len(p) <= 300 for p in pieces)
    assert "Sentence number 0" in pieces[0] and "Sentence number 199" in pieces[-1]


def test_chunk_ids_and_metadata(tmp_path: Path) -> None:
    write_raw(tmp_path, ["AAPL"])
    chunks = chunk_ticker_dir(tmp_path / "AAPL")
    ids = [c.id for c in chunks]
    assert "AAPL:snapshot" in ids
    assert "AAPL:news:0" in ids
    assert "AAPL:earnings" in ids
    assert "AAPL:month:2026-12" in ids
    assert len(ids) == len(set(ids))
    for chunk in chunks:
        assert chunk.metadata["ticker"] == "AAPL"
        assert chunk.metadata["doc_type"] in {"snapshot", "month", "news", "earnings"}
        assert chunk.metadata["source_url"].startswith("https://")


def test_snapshot_text_states_the_facts(tmp_path: Path) -> None:
    write_raw(tmp_path, ["AAPL"])
    snapshot = next(c for c in chunk_ticker_dir(tmp_path / "AAPL") if c.id == "AAPL:snapshot")
    for phrase in (
        "AAPL snapshot as of 2026-12-09",
        "52-week high",
        "52-week low",
        "50-day moving average",
        "200-day moving average",
        "Next earnings date: 2027-01-27",
    ):
        assert phrase in snapshot.text


def test_monthly_chunk_marks_current_month_partial() -> None:
    chunks = monthly_chunks("AAPL", make_bars(0, n=60))
    assert chunks[-1].id == "AAPL:month:2026-12"
    assert "month so far" in chunks[-1].text
    assert "month so far" not in chunks[0].text


def test_next_earnings_ignores_past_and_reported() -> None:
    events = [
        EarningsEvent("2026-10-28", 1.5, 1.6, 5.0),
        EarningsEvent("2027-01-27", 1.7, None, None),
        EarningsEvent("2027-04-27", 1.8, None, None),
    ]
    assert next_earnings_date(events, date(2026, 12, 9)) == "2027-01-27"
    assert next_earnings_date([], date(2026, 12, 9)) is None
    assert earnings_chunk("AAPL", [], date(2026, 12, 9)) is None


def test_chunk_all_requires_ingested_data(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(FileNotFoundError, match="stockagent ingest"):
        chunk_all(tmp_path, ["AAPL"])
