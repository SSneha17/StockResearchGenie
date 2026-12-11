"""Plain data types shared across the RAG pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

Metadata = dict[str, str | int | float]


@dataclass(frozen=True)
class PriceBar:
    """One trading day of prices."""

    day: date
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class NewsItem:
    title: str
    summary: str
    published: str
    publisher: str
    url: str


@dataclass(frozen=True)
class EarningsEvent:
    day: str
    eps_estimate: float | None
    eps_reported: float | None
    surprise_pct: float | None


@dataclass(frozen=True)
class Chunk:
    """A retrievable piece of text with metadata for filtering and citation.

    Chunk ids are stable and readable: ``AAPL:snapshot``, ``AAPL:month:2026-10``,
    ``AAPL:news:0``, ``AAPL:earnings``. Evals label expected results by id prefix.
    """

    id: str
    text: str
    metadata: Metadata = field(default_factory=dict)

    @property
    def ticker(self) -> str:
        return str(self.metadata.get("ticker", ""))

    @property
    def title(self) -> str:
        return str(self.metadata.get("title", self.id))

    @property
    def source_url(self) -> str:
        return str(self.metadata.get("source_url", ""))


@dataclass(frozen=True)
class Hit:
    """A chunk returned by a search, with its score and rank-based provenance."""

    chunk: Chunk
    score: float
