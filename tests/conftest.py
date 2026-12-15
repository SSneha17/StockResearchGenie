from __future__ import annotations

from collections.abc import Iterator

import pytest

from stockagent.config import get_settings


@pytest.fixture(autouse=True)
def _isolate_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory
) -> Iterator[None]:
    """Run each test with no real .env and no real credentials."""
    monkeypatch.chdir(tmp_path)
    for var in (
        "ANTHROPIC_API_KEY",
        "STOCKAGENT_MODEL",
        "STOCKAGENT_EFFORT",
        "STOCKAGENT_MAX_TOKENS",
        "STOCKAGENT_WATCHLIST",
        "ALPACA_BASE_URL",
    ):
        monkeypatch.delenv(var, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only (anyio's pytest plugin, no extra dependency)."""
    return "asyncio"
