"""Human approval gate and audit log.

``Approval`` is the only thing the broker accepts. It can be created only inside
``ApprovalGate.request`` after a person says yes, so no agent or tool can place an order
without one.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from stockagent.trading.models import OrderProposal

_MINT = object()


@dataclass(frozen=True)
class Approval:
    order: OrderProposal
    approved_at: str
    _key: object = None

    def __post_init__(self) -> None:
        if self._key is not _MINT:
            raise PermissionError("Approvals can only be created by ApprovalGate.")


class AuditLog:
    """Append-only JSON lines: every proposal, block, decision and submission."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def record(self, event: str, **details: Any) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "event": event, **details}
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


class ApprovalGate:
    def __init__(self, ask: Callable[[str], bool], audit: AuditLog) -> None:
        """``ask`` shows the order summary to a person and returns their yes or no."""
        self._ask = ask
        self._audit = audit

    def request(self, order: OrderProposal, summary: str) -> Approval | None:
        if not self._ask(summary):
            self._audit.record("declined", order=order.model_dump())
            return None
        self._audit.record("approved", order=order.model_dump())
        return Approval(order, datetime.now(UTC).isoformat(timespec="seconds"), _MINT)
