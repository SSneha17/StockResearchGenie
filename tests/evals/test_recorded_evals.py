"""CI gate: replay saved Claude responses through the real router and trade code.

Costs nothing. Skipped until recordings exist (`stockagent eval-llm --record`, then commit
evals/recordings/*.json). Once they exist, accuracy below the threshold fails the build, and so
does a changed prompt whose recording was not refreshed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from stockagent.config import Settings
from stockagent.evals.llm_eval import SUITES, eval_settings, run_suite
from stockagent.evals.recording import ReplayMessages
from stockagent.llm import ClaudeClient

ROOT = Path(__file__).resolve().parents[2]
MIN_SCORE = 0.85


@pytest.mark.parametrize("suite", SUITES)
def test_recorded_suite_meets_threshold(suite: str) -> None:
    recording = ROOT / "evals" / "recordings" / f"{suite}.json"
    if not recording.exists():
        pytest.skip(f"no recording for {suite}; run `stockagent eval-llm --record`")
    claude = ClaudeClient(eval_settings(Settings()), messages=ReplayMessages(recording))
    report = run_suite(suite, claude, ROOT / "evals" / "datasets")
    assert report.score >= MIN_SCORE, "\n".join(report.failures)
