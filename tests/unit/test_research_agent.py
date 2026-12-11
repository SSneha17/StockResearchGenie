from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from stockagent.agents.research import DISCLAIMER, ResearchAgent
from stockagent.config import Settings
from stockagent.llm import ClaudeClient
from stockagent.prompts import Prompt
from stockagent.rag.chunk import chunk_all
from stockagent.rag.embed import HashEmbedder
from stockagent.rag.index import VectorIndex
from stockagent.rag.retrieve import HybridRetriever
from tests.fakes import FakeMessages, fake_response
from tests.rag_fixtures import TICKERS, write_raw


def _cited_response(index: int = 0) -> Any:
    response = fake_response(model="claude-haiku-5-5")
    response.content = [
        SimpleNamespace(
            type="text",
            text="NVDA closed at the figure shown",
            citations=[
                SimpleNamespace(
                    type="search_result_location",
                    search_result_index=index,
                    cited_text="Last close",
                    source="https://example.com",
                    title="t",
                )
            ],
        ),
        SimpleNamespace(type="text", text=". Overall steady.", citations=None),
    ]
    return response


@pytest.fixture
def retriever(tmp_path: Path) -> HybridRetriever:
    raw = tmp_path / "raw"
    write_raw(raw)
    index = VectorIndex(tmp_path / "index", HashEmbedder())
    index.rebuild(chunk_all(raw, TICKERS))
    return HybridRetriever(index)


def _agent(retriever: HybridRetriever, fake: FakeMessages) -> ResearchAgent:
    return ResearchAgent(
        retriever,
        ClaudeClient(Settings(), messages=fake),
        Prompt("research", "v1", "Be careful."),
        TICKERS,
    )


def test_answer_sends_search_results_and_returns_citations(retriever: HybridRetriever) -> None:
    fake = FakeMessages(_cited_response(0))
    result = _agent(retriever, fake).answer("What is NVDA's 52-week high?")

    request = fake.calls[0]
    content = request["messages"][0]["content"]
    blocks = [b for b in content if b["type"] == "search_result"]
    assert blocks and all(b["citations"] == {"enabled": True} for b in blocks)
    assert content[-1] == {"type": "text", "text": "What is NVDA's 52-week high?"}
    assert request["system"][0]["text"] == "Be careful."
    assert request["output_config"] == {"effort": "high"}
    # Question names NVDA, so only NVDA passages were sent.
    assert all("NVDA" in b["content"][0]["text"] for b in blocks)

    assert "[1]" in result.text  # inline marker after the cited sentence
    assert result.text.endswith(DISCLAIMER)
    assert [h.chunk.ticker for h in result.cited_hits] == ["NVDA"]


def test_out_of_range_citation_is_ignored(retriever: HybridRetriever) -> None:
    result = _agent(retriever, FakeMessages(_cited_response(999))).answer("NVDA price?")
    assert result.cited_hits == []


def test_no_hits_is_a_clear_error(tmp_path: Path) -> None:
    index = VectorIndex(tmp_path / "index", HashEmbedder())
    index.rebuild([])
    agent = ResearchAgent(
        HybridRetriever(index),
        ClaudeClient(Settings(), messages=FakeMessages()),
        Prompt("research", "v1", "x"),
        TICKERS,
    )
    with pytest.raises(Exception, match="index"):
        agent.answer("anything")
