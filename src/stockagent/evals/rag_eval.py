"""Retrieval eval: for each labeled question, did the right chunks come back?

Labels are chunk-id prefixes, so ``NVDA:news`` matches any NVDA news chunk and
``AAPL:snapshot`` matches that one chunk. Metrics need no LLM, so a run costs nothing.

- recall@k: share of expected chunks found in the top k
- MRR: 1 / rank of the first expected chunk found (0 if none)
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from stockagent.rag.models import Hit

Searcher = Callable[[str], Sequence[Hit]]


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    question: str
    expected: tuple[str, ...]
    category: str = ""


@dataclass(frozen=True)
class QuestionResult:
    question: EvalQuestion
    recall: float
    reciprocal_rank: float
    returned: tuple[str, ...]


@dataclass(frozen=True)
class EvalSummary:
    label: str
    recall_at_k: float
    mrr: float
    results: tuple[QuestionResult, ...]

    def by_category(self) -> dict[str, float]:
        groups: dict[str, list[float]] = {}
        for result in self.results:
            groups.setdefault(result.question.category or "other", []).append(result.recall)
        return {name: sum(vals) / len(vals) for name, vals in sorted(groups.items())}


def load_questions(path: Path) -> list[EvalQuestion]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    questions = [
        EvalQuestion(
            id=str(item["id"]),
            question=str(item["question"]),
            expected=tuple(str(e) for e in item["expected"]),
            category=str(item.get("category", "")),
        )
        for item in raw["questions"]
    ]
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("Eval question ids must be unique")
    return questions


def _matches(chunk_id: str, expected: str) -> bool:
    return chunk_id == expected or chunk_id.startswith(expected + ":")


def score_question(question: EvalQuestion, returned_ids: Sequence[str]) -> QuestionResult:
    found = [e for e in question.expected if any(_matches(r, e) for r in returned_ids)]
    recall = len(found) / len(question.expected)
    reciprocal = 0.0
    for rank, chunk_id in enumerate(returned_ids, start=1):
        if any(_matches(chunk_id, e) for e in question.expected):
            reciprocal = 1.0 / rank
            break
    return QuestionResult(question, recall, reciprocal, tuple(returned_ids))


def run_eval(label: str, questions: Sequence[EvalQuestion], search: Searcher) -> EvalSummary:
    results = tuple(
        score_question(q, [hit.chunk.id for hit in search(q.question)]) for q in questions
    )
    n = len(results) or 1
    return EvalSummary(
        label=label,
        recall_at_k=sum(r.recall for r in results) / n,
        mrr=sum(r.reciprocal_rank for r in results) / n,
        results=results,
    )
