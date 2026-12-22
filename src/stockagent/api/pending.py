"""Orders waiting for a human decision. Single use, expire after a few minutes, in memory."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable

from stockagent.trading.service import PreparedTrade

TTL_SECONDS = 600.0


class PendingTrades:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._items: dict[str, tuple[float, PreparedTrade]] = {}

    def add(self, prepared: PreparedTrade) -> str:
        self._expire()
        proposal_id = secrets.token_urlsafe(12)
        self._items[proposal_id] = (self._clock(), prepared)
        return proposal_id

    def take(self, proposal_id: str) -> PreparedTrade | None:
        """Remove and return the order, or None if unknown, used already, or expired."""
        self._expire()
        item = self._items.pop(proposal_id, None)
        return item[1] if item else None

    def _expire(self) -> None:
        now = self._clock()
        for key in [k for k, (t, _) in self._items.items() if now - t > TTL_SECONDS]:
            del self._items[key]
