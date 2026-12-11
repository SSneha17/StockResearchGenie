"""Vector index on ChromaDB, stored on disk. We pass our own embeddings, so Chroma never
downloads a model of its own."""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from stockagent.rag.embed import Embedder
from stockagent.rag.models import Chunk, Hit

COLLECTION = "stocks"
BATCH = 128


class IndexNotReadyError(RuntimeError):
    """The index is missing, empty, or built with a different embedding model."""


class VectorIndex:
    def __init__(self, path: Path, embedder: Embedder) -> None:
        self._embedder = embedder
        self._client: Any = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )

    def _collection(self) -> Any:
        collection = self._client.get_or_create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine", "embedder": self._embedder.name}
        )
        built_with = (collection.metadata or {}).get("embedder")
        if built_with and built_with != self._embedder.name:
            raise IndexNotReadyError(
                f"Index was built with {built_with!r} but the app uses {self._embedder.name!r}. "
                "Run `stockagent index` to rebuild it."
            )
        return collection

    def rebuild(self, chunks: Sequence[Chunk]) -> int:
        """Replace the whole index with ``chunks``."""
        with contextlib.suppress(Exception):  # nothing to delete on a first build
            self._client.delete_collection(COLLECTION)
        collection = self._collection()
        for start in range(0, len(chunks), BATCH):
            batch = chunks[start : start + BATCH]
            collection.add(
                ids=[c.id for c in batch],
                documents=[c.text for c in batch],
                metadatas=[dict(c.metadata) for c in batch],
                embeddings=self._embedder.embed_documents([c.text for c in batch]),
            )
        return len(chunks)

    def count(self) -> int:
        return int(self._collection().count())

    def _where(self, tickers: Sequence[str] | None) -> dict[str, Any] | None:
        if not tickers:
            return None
        if len(tickers) == 1:
            return {"ticker": tickers[0]}
        return {"ticker": {"$in": list(tickers)}}

    def all_chunks(self, tickers: Sequence[str] | None = None) -> list[Chunk]:
        found = self._collection().get(where=self._where(tickers))
        return [
            Chunk(id=i, text=d, metadata=dict(m or {}))
            for i, d, m in zip(found["ids"], found["documents"], found["metadatas"], strict=True)
        ]

    def vector_search(self, query: str, k: int, tickers: Sequence[str] | None = None) -> list[Hit]:
        collection = self._collection()
        if collection.count() == 0:
            raise IndexNotReadyError("The index is empty. Run `stockagent index` first.")
        result = collection.query(
            query_embeddings=[self._embedder.embed_query(query)],
            n_results=min(k, collection.count()),
            where=self._where(tickers),
        )
        return [
            Hit(Chunk(id=i, text=d, metadata=dict(m or {})), 1.0 - float(dist))
            for i, d, m, dist in zip(
                result["ids"][0],
                result["documents"][0],
                result["metadatas"][0],
                result["distances"][0],
                strict=True,
            )
        ]
