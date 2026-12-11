"""Wiring: build the index from raw files and open a retriever on it."""

from __future__ import annotations

from stockagent.config import Settings
from stockagent.rag.chunk import chunk_all
from stockagent.rag.embed import Embedder, FastEmbedder
from stockagent.rag.index import VectorIndex
from stockagent.rag.rerank import FastEmbedReranker, Reranker
from stockagent.rag.retrieve import HybridRetriever


def default_embedder(settings: Settings) -> Embedder:
    return FastEmbedder(settings.embed_model)


def default_reranker(settings: Settings) -> Reranker:
    return FastEmbedReranker(settings.rerank_model)


def build_index(settings: Settings, embedder: Embedder | None = None) -> int:
    """Chunk the raw files for the watchlist and rebuild the index. Returns chunk count."""
    chunks = chunk_all(settings.raw_dir, settings.watchlist)
    index = VectorIndex(settings.index_dir, embedder or default_embedder(settings))
    return index.rebuild(chunks)


def open_retriever(
    settings: Settings,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
) -> HybridRetriever:
    index = VectorIndex(settings.index_dir, embedder or default_embedder(settings))
    return HybridRetriever(index, reranker or default_reranker(settings))
