"""Rerankers re-score a short list of hits against the query with a more careful model."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from stockagent.rag.models import Hit


class Reranker(Protocol):
    def rerank(self, query: str, hits: Sequence[Hit], top_k: int) -> list[Hit]: ...


class FastEmbedReranker:
    """Local cross-encoder through fastembed (downloads the model once)."""

    def __init__(self, model_name: str = "Xenova/ms-marco-MiniLM-L-6-v2") -> None:
        self.name = model_name
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._model = TextCrossEncoder(model_name=self.name)
        return self._model

    def rerank(self, query: str, hits: Sequence[Hit], top_k: int) -> list[Hit]:
        if not hits:
            return []
        scores = list(self._load().rerank(query, [h.chunk.text for h in hits]))
        ranked = sorted(zip(hits, scores, strict=True), key=lambda pair: pair[1], reverse=True)
        return [Hit(hit.chunk, float(score)) for hit, score in ranked[:top_k]]
