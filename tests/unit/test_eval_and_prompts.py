from __future__ import annotations

from pathlib import Path

import pytest

from stockagent.evals.rag_eval import (
    EvalQuestion,
    load_questions,
    run_eval,
    score_question,
)
from stockagent.prompts import load_prompt
from stockagent.rag.models import Chunk, Hit

REPO = Path(__file__).resolve().parents[2]


def _hits(*ids: str) -> list[Hit]:
    return [Hit(Chunk(i, i), 1.0) for i in ids]


def test_score_question_recall_and_mrr() -> None:
    q = EvalQuestion("q1", "x", ("AAPL:snapshot", "MSFT:snapshot"))
    result = score_question(q, ["NVDA:news:0", "AAPL:snapshot", "XOM:earnings"])
    assert result.recall == 0.5
    assert result.reciprocal_rank == 0.5


def test_prefix_matching_does_not_overmatch() -> None:
    q = EvalQuestion("q1", "x", ("AAPL:news",))
    assert score_question(q, ["AAPL:news:3"]).recall == 1.0
    assert score_question(q, ["AAPL:newsletter"]).recall == 0.0
    assert score_question(q, ["AAPL:snapshot"]).reciprocal_rank == 0.0


def test_run_eval_averages_and_groups() -> None:
    qs = [
        EvalQuestion("a", "qa", ("A:snapshot",), "snapshot"),
        EvalQuestion("b", "qb", ("B:news",), "news"),
    ]
    summary = run_eval("t", qs, lambda text: _hits("A:snapshot") if text == "qa" else _hits("X:y"))
    assert summary.recall_at_k == 0.5
    assert summary.mrr == 0.5
    assert summary.by_category() == {"news": 0.0, "snapshot": 1.0}


def test_shipped_dataset_is_valid() -> None:
    questions = load_questions(REPO / "evals" / "datasets" / "rag.yaml")
    assert len(questions) == 30
    assert all(q.expected and q.question for q in questions)
    assert {q.category for q in questions} == {
        "snapshot",
        "cross-stock",
        "monthly",
        "news",
        "earnings",
    }


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    path = tmp_path / "d.yaml"
    path.write_text(
        'questions:\n  - {id: q1, question: "a", expected: ["A:x"]}\n'
        '  - {id: q1, question: "b", expected: ["B:x"]}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unique"):
        load_questions(path)


def test_load_prompt_strips_front_matter() -> None:
    prompt = load_prompt("research", "v1")
    assert prompt.version == "v1"
    assert prompt.text.startswith("You are the Research agent")
    assert "---" not in prompt.text.splitlines()[0]


def test_missing_prompt_is_clear() -> None:
    with pytest.raises(FileNotFoundError, match="research/v99"):
        load_prompt("research", "v99")
