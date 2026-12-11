from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from stockagent.rag.chunk import chunk_all
from stockagent.rag.embed import HashEmbedder, tokenize
from stockagent.rag.index import IndexNotReadyError, VectorIndex
from stockagent.rag.models import Chunk, Hit
from stockagent.rag.retrieve import HybridRetriever, detect_tickers, reciprocal_rank_fusion
from tests.rag_fixtures import TICKERS, write_raw


@pytest.fixture
def index(tmp_path: Path) -> VectorIndex:
    raw = tmp_path / "raw"
    write_raw(raw)
    idx = VectorIndex(tmp_path / "index", HashEmbedder())
    idx.rebuild(chunk_all(raw, TICKERS))
    return idx


def _hit(chunk_id: str, score: float = 1.0) -> Hit:
    return Hit(Chunk(chunk_id, chunk_id, {"ticker": chunk_id.split(":")[0]}), score)


def test_tokenize_keeps_tickers_numbers_and_percent() -> None:
    assert tokenize("NVDA is +4.5% at $123.45") == ["nvda", "is", "4.5%", "at", "123.45"]


def test_hash_embedder_is_deterministic_and_normalized() -> None:
    e = HashEmbedder()
    a, b = e.embed_query("apple earnings"), e.embed_query("apple earnings")
    assert a == b
    assert sum(x * x for x in a) == pytest.approx(1.0)
    assert e.embed_documents(["x", "y"])[0] != e.embed_documents(["x", "y"])[1]


def test_rrf_rewards_agreement() -> None:
    first = [_hit("A:x"), _hit("B:x")]
    second = [_hit("C:x"), _hit("B:x"), _hit("D:x")]
    fused = reciprocal_rank_fusion([first, second])
    ids = [h.chunk.id for h in fused]
    assert ids[0] == "B:x"  # ranked in both lists
    assert set(ids) == {"A:x", "B:x", "C:x", "D:x"}


def test_index_count_and_rebuild_replaces(index: VectorIndex, tmp_path: Path) -> None:
    before = index.count()
    assert before > len(TICKERS) * 3
    index.rebuild([Chunk("Z:snapshot", "only one", {"ticker": "Z"})])
    assert index.count() == 1
    assert before > 1


def test_vector_search_respects_ticker_filter(index: VectorIndex) -> None:
    hits = index.vector_search("price snapshot", 10, ["MSFT"])
    assert hits and all(h.chunk.ticker == "MSFT" for h in hits)
    both = index.vector_search("price snapshot", 20, ["MSFT", "NVDA"])
    assert {h.chunk.ticker for h in both} == {"MSFT", "NVDA"}


def test_keyword_search_finds_exact_terms(index: VectorIndex) -> None:
    retriever = HybridRetriever(index)
    hits = retriever.keyword_search("NVDA earnings EPS surprise", 3)
    assert hits[0].chunk.id == "NVDA:earnings"


def test_hybrid_returns_top_k_and_modes_work(index: VectorIndex) -> None:
    retriever = HybridRetriever(index)
    for mode in ("vector", "bm25", "hybrid"):
        hits = retriever.search("When is the next earnings date for AAPL?", k=4, mode=mode)  # type: ignore[arg-type]
        assert 0 < len(hits) <= 4
    top = retriever.search("AAPL next earnings date", k=4)
    assert "AAPL:earnings" in [h.chunk.id for h in top]


def test_rerank_is_applied_to_hybrid_not_bm25(index: VectorIndex) -> None:
    class ReverseReranker:
        def rerank(self, query: str, hits: Sequence[Hit], top_k: int) -> list[Hit]:
            return list(reversed(list(hits)))[:top_k]

    plain = HybridRetriever(index).search("AAPL earnings", k=3, pool=6)
    reranked = HybridRetriever(index, ReverseReranker()).search("AAPL earnings", k=3, pool=6)
    assert [h.chunk.id for h in plain] != [h.chunk.id for h in reranked]
    no_rerank = HybridRetriever(index, ReverseReranker()).search(
        "AAPL earnings", k=3, pool=6, rerank=False
    )
    assert [h.chunk.id for h in no_rerank] == [h.chunk.id for h in plain]


def test_empty_index_gives_clear_error(tmp_path: Path) -> None:
    empty = VectorIndex(tmp_path / "empty", HashEmbedder())
    with pytest.raises(IndexNotReadyError, match="stockagent index"):
        empty.vector_search("anything", 3)


def test_embedder_mismatch_is_refused(index: VectorIndex, tmp_path: Path) -> None:
    other = VectorIndex(tmp_path / "index", HashEmbedder(dim=64))
    with pytest.raises(IndexNotReadyError, match="Run `stockagent index`"):
        other.count()


def test_detect_tickers() -> None:
    watch = ["AAPL", "MSFT", "NVDA", "JPM", "XOM"]
    assert detect_tickers("What is nvda trading at?", watch) == ["NVDA"]
    assert detect_tickers("How is Apple vs Microsoft doing?", watch) == ["AAPL", "MSFT"]
    assert detect_tickers("Tell me about Exxon Mobil", watch) == ["XOM"]
    assert detect_tickers("Which stock is cheapest?", watch) == []
    assert detect_tickers("What about apple?", ["MSFT"]) == []
