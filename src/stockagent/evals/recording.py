"""Record and replay Claude responses so evals cost nothing in CI.

``RecordingMessages`` wraps the real API once (a manual run, with a dollar cap) and saves each
response in a JSON file keyed by a hash of the request. ``ReplayMessages`` answers from that
file. If a prompt, schema or model changes, the hash changes and replay fails loudly: that is
the signal to re-record, not a silent pass.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from stockagent.llm.pricing import cost_usd

KEYED_FIELDS = ("model", "system", "messages", "output_config", "tools")


class RecordingMissingError(RuntimeError):
    """Replay found no recorded response for this request."""


class BudgetExceededError(RuntimeError):
    """A recording run reached its dollar cap."""


def request_key(request: dict[str, Any]) -> str:
    keyed = {k: request.get(k) for k in KEYED_FIELDS}
    blob = json.dumps(keyed, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:20]


def _to_record(response: Any) -> dict[str, Any]:
    usage = response.usage
    return {
        "content": [{"type": "text", "text": b.text} for b in response.content if b.type == "text"],
        "model": response.model,
        "stop_reason": response.stop_reason,
        "usage": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_read_input_tokens": getattr(usage, "cache_read_input_tokens", 0) or 0,
            "cache_creation_input_tokens": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        },
        "request_id": getattr(response, "_request_id", None),
    }


def _from_record(record: dict[str, Any]) -> Any:
    return SimpleNamespace(
        content=[SimpleNamespace(**block) for block in record["content"]],
        model=record["model"],
        stop_reason=record["stop_reason"],
        usage=SimpleNamespace(**record["usage"]),
        _request_id=record.get("request_id"),
    )


def _load(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}


class RecordingMessages:
    def __init__(self, inner: Any, path: Path, budget_usd: float = 0.5) -> None:
        self._inner = inner
        self._path = path
        self._budget = budget_usd
        self.spent_usd = 0.0
        self.calls = 0
        self._records = _load(path)

    def create(self, **request: Any) -> Any:
        if self.spent_usd >= self._budget:
            raise BudgetExceededError(f"Recording stopped at the ${self._budget:.2f} cap.")
        response = self._inner.create(**request)
        record = _to_record(response)
        self._records[request_key(request)] = record
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._records, indent=1, sort_keys=True), encoding="utf-8")
        usage = record["usage"]
        self.spent_usd += (
            cost_usd(
                record["model"],
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cache_read_tokens=usage["cache_read_input_tokens"],
                cache_write_tokens=usage["cache_creation_input_tokens"],
            )
            or 0.0
        )
        self.calls += 1
        return response


class ReplayMessages:
    def __init__(self, path: Path) -> None:
        if not path.exists():
            raise RecordingMissingError(
                f"No recording at {path}. Run `stockagent eval-llm --record` once to create it."
            )
        self._records = _load(path)

    def create(self, **request: Any) -> Any:
        record = self._records.get(request_key(request))
        if record is None:
            raise RecordingMissingError(
                "No recorded response for this request. A prompt, schema or model changed: "
                "run `stockagent eval-llm --record` again."
            )
        return _from_record(record)
