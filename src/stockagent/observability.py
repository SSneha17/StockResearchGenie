"""Tracing with Langfuse. Off unless both Langfuse keys are set.

By default a trace holds only metadata (model, tokens, cost, timing). Prompts and answers are
sent only when STOCKAGENT_TRACE_CONTENT=true. Every function here is a safe no-op when tracing
is off, and a tracing failure never breaks a user's request.
"""

from __future__ import annotations

import atexit
import logging
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from typing import Any

from stockagent.config import Settings

log = logging.getLogger(__name__)

_client: Any = None
_send_content = False


def init_tracing(settings: Settings) -> bool:
    """Start Langfuse if configured. Returns True when tracing is on."""
    global _client, _send_content
    _client = None
    _send_content = settings.trace_content
    if not (settings.tracing and settings.langfuse_public_key and settings.langfuse_secret_key):
        return False
    try:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=settings.langfuse_public_key.get_secret_value(),
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            host=settings.langfuse_host,
        )
    except Exception:
        log.warning("Langfuse could not start; continuing without tracing.", exc_info=True)
        return False
    atexit.register(flush)
    return True


def set_client(client: Any, *, send_content: bool = False) -> None:
    """Install a client directly (used by tests)."""
    global _client, _send_content
    _client, _send_content = client, send_content


def flush() -> None:
    if _client is not None:
        try:
            _client.flush()
        except Exception:
            log.warning("Langfuse flush failed.", exc_info=True)


@contextmanager
def span(name: str, **metadata: Any) -> Iterator[None]:
    """Group everything inside into one trace, such as one `genie` command."""
    if _client is None:
        yield
        return
    try:
        manager: AbstractContextManager[Any] = _client.start_as_current_observation(
            name=name, as_type="span", metadata=metadata or None
        )
    except Exception:
        log.warning("Langfuse span failed.", exc_info=True)
        manager = nullcontext()
    with manager:
        yield


def record_generation(
    *,
    model: str,
    effort: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int,
    cost_usd: float | None,
    latency_s: float,
    request_id: str | None,
    prompt: Any = None,
    output: str | None = None,
) -> None:
    """Record one Claude call as a Langfuse generation."""
    if _client is None:
        return
    usage = {
        "input": input_tokens,
        "output": output_tokens,
        "cache_read_input_tokens": cache_read_tokens,
    }
    try:
        with _client.start_as_current_observation(
            name="claude",
            as_type="generation",
            model=model,
            model_parameters={"effort": effort},
            usage_details=usage,
            cost_details={"total": cost_usd} if cost_usd is not None else None,
            metadata={"latency_s": round(latency_s, 3), "request_id": request_id},
            input=prompt if _send_content else None,
            output=output if _send_content else None,
        ):
            pass
    except Exception:
        log.warning("Langfuse generation failed.", exc_info=True)
