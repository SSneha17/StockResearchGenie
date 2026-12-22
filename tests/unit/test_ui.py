from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

UI = Path(__file__).resolve().parents[2] / "ui" / "streamlit_app.py"


class FakeClient:
    def __init__(self, *_a: Any, **_k: Any) -> None: ...

    def ask(self, question: str) -> dict[str, Any]:
        return {
            "answer": "NVDA is 180",
            "route": {"agents": ["market"], "tickers": ["NVDA"], "reason": "price"},
            "cost_usd": 0.001,
            "agent_errors": {},
        }


def test_ui_renders_and_asks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("stockagent.api.client.ApiClient", FakeClient)
    app = AppTest.from_file(str(UI), default_timeout=20).run()
    assert not app.exception
    assert app.title[0].value.endswith("StockResearGenie")
    app.text_input[0].set_value("NVDA price?").run()
    app.button[0].click().run()
    assert not app.exception
    assert any("NVDA is 180" in m.value for m in app.markdown)
