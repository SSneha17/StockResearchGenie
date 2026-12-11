"""Hybrid retrieval: vector search plus BM25 keyword search, merged with reciprocal rank
fusion, then an optional rerank.

Keyword search matters here because tickers, dates and numbers embed poorly.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from rank_bm25 import BM25Okapi

from stockagent.rag.embed import tokenize
from stockagent.rag.index import VectorIndex
from stockagent.rag.models import Chunk, Hit
from stockagent.rag.rerank import Reranker

Mode = Literal["vector", "bm25", "hybrid"]
RRF_K = 60

# Company names people type instead of tickers. Extend as the watchlist changes.
ALIASES = {
    "apple": "AAPL",
    "microsoft": "MSFT",
    "nvidia": "NVDA",
    "jpmorgan": "JPM",
    "jp morgan": "JPM",
    "chase": "JPM",
    "exxon": "XOM",
    "exxonmobil": "XOM",
}


def detect_tickers(question: str, watchlist: Sequence[str]) -> list[str]:
    """Return watchlist tickers mentioned by symbol or common company name."""
    found: list[str] = []
    lowered = question.lower()
    for ticker in watchlist:
        if re.search(rf"\b{re.escape(ticker.lower())}\b", lowered):
            found.append(ticker)
    for alias, ticker in ALIASES.items():
        if ticker in watchlist and ticker not in found and re.search(rf"\b{alias}\b", lowered):
            found.append(ticker)
    return found


def reciprocal_rank_fusion(rankings: Sequence[Sequence[Hit]], k: int = RRF_K) -> list[Hit]:
    """Merge ranked lists. A chunk ranked high in any list scores high; ranked high in
    several lists scores higher."""
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.chunk.id] = scores.get(hit.chunk.id, 0.0) + 1.0 / (k + rank)
            chunks[hit.chunk.id] = hit.chunk
    order = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)
    return [Hit(chunks[chunk_id], scores[chunk_id]) for chunk_id in order]


class HybridRetriever:
    def __init__(self, index: VectorIndex, reranker: Reranker | None = None) -> None:
        self._index = index
        self._reranker = reranker
        self._bm25_cache: dict[tuple[str, ...], tuple[list[Chunk], BM25Okapi]] = {}

    def _bm25(self, tickers: Sequence[str] | None) -> tuple[list[Chunk], BM25Okapi]:
        key = tuple(sorted(tickers or ()))
        if key not in self._bm25_cache:
            chunks = self._index.all_chunks(tickers)
            self._bm25_cache[key] = (chunks, BM25Okapi([tokenize(c.text) for c in chunks]))
        return self._bm25_cache[key]

    def keyword_search(self, query: str, k: int, tickers: Sequence[str] | None = None) -> list[Hit]:
        chunks, bm25 = self._bm25(tickers)
        if not chunks:
            return []
        scores = bm25.get_scores(tokenize(query))
        ranked = sorted(zip(chunks, scores, strict=True), key=lambda pair: pair[1], reverse=True)
        return [Hit(chunk, float(score)) for chunk, score in ranked[:k] if score > 0]

    def search(
        self,
        query: str,
        *,
        k: int = 6,
        tickers: Sequence[str] | None = None,
        mode: Mode = "hybrid",
        rerank: bool = True,
        pool: int = 30,
    ) -> list[Hit]:
        """Return the top ``k`` hits. ``pool`` is how many candidates each search supplies
        before fusion and reranking."""
        if mode == "vector":
            hits = self._index.vector_search(query, pool, tickers)
        elif mode == "bm25":
            hits = self.keyword_search(query, pool, tickers)
        else:
            hits = reciprocal_rank_fusion(
                [
                    self._index.vector_search(query, pool, tickers),
                    self.keyword_search(query, pool, tickers),
                ]
            )
        if rerank and self._reranker is not None and mode != "bm25":
            return self._reranker.rerank(query, hits[:pool], k)
        return hits[:k]
