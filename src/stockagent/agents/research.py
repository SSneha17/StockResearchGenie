"""Research agent: answers from the RAG index with citations. It has no tools that act."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from stockagent.llm import CitationRef, ClaudeClient, ClaudeReply, Source
from stockagent.prompts import Prompt
from stockagent.rag.models import Hit
from stockagent.rag.retrieve import HybridRetriever, detect_tickers

DISCLAIMER = "Research only, not financial advice."


@dataclass(frozen=True)
class ResearchAnswer:
    text: str
    hits: tuple[Hit, ...]
    citations: tuple[CitationRef, ...]
    reply: ClaudeReply

    @property
    def cited_hits(self) -> list[Hit]:
        """Hits Claude actually cited, in numbered order."""
        indexes = sorted({c.source_index for c in self.citations})
        return [self.hits[i] for i in indexes if i < len(self.hits)]


class ResearchAgent:
    def __init__(
        self,
        retriever: HybridRetriever,
        claude: ClaudeClient,
        prompt: Prompt,
        watchlist: Sequence[str],
    ) -> None:
        self._retriever = retriever
        self._claude = claude
        self._prompt = prompt
        self._watchlist = list(watchlist)

    def answer(self, question: str, *, k: int = 6) -> ResearchAnswer:
        tickers = detect_tickers(question, self._watchlist) or None
        hits = self._retriever.search(question, k=k, tickers=tickers)
        if not hits:
            raise LookupError("No matching data found. Run `stockagent ingest` and `index` first.")
        sources = [
            Source(title=h.chunk.title, source=h.chunk.source_url, text=h.chunk.text) for h in hits
        ]
        reply = self._claude.ask_with_sources(
            question, sources, system=self._prompt.text, effort="high"
        )
        return ResearchAnswer(
            text=f"{reply.text}\n\n{DISCLAIMER}",
            hits=tuple(hits),
            citations=reply.citations,
            reply=reply,
        )
