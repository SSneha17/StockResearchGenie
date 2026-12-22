"""ClaudeClient: the only module that talks to the Anthropic API.

Every call goes through here so model, effort, refusal fallbacks, cost tracking and
error handling stay consistent across agents.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar, cast

import anthropic
from pydantic import BaseModel, ValidationError

from stockagent import observability
from stockagent.config import Effort, Settings
from stockagent.llm.pricing import cost_usd

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Server-side refusal fallback: if the model declines on safety grounds, the API
# reruns the request on a suitable model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MODELS_WITH_FALLBACKS = frozenset(
    {
        "claude-opus-5-5",
        "claude-opus-5",
        "claude-sonnet-5-5",
        "claude-fable-5-2",
        "claude-fable-5-1",
    }
)


class ClaudeError(RuntimeError):
    """A Claude call failed in a way the user should see as a short message."""


@dataclass(frozen=True)
class Source:
    """A passage handed to Claude as citable evidence."""

    title: str
    source: str
    text: str


@dataclass(frozen=True)
class CitationRef:
    """A claim in the answer points back to one source passage."""

    source_index: int
    cited_text: str


@dataclass(frozen=True)
class ClaudeReply:
    text: str
    model: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float | None
    request_id: str | None
    citations: tuple[CitationRef, ...] = ()


@dataclass(frozen=True)
class ToolCall:
    """Claude asked to run one of our tools."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ChatTurn:
    """One model turn in a tool conversation: the reply, the raw blocks to replay, tool calls."""

    reply: ClaudeReply
    content: list[dict[str, Any]]
    tool_calls: tuple[ToolCall, ...]


def _block_to_param(block: Any) -> dict[str, Any] | None:
    """Turn a response block back into a request block, unchanged (thinking blocks need that)."""
    if hasattr(block, "model_dump"):
        return cast(dict[str, Any], block.model_dump(exclude_none=True))
    if block.type == "text":
        return {"type": "text", "text": block.text}
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    return None


def _forbid_extra_keys(schema: Any) -> None:
    """Structured outputs need ``additionalProperties: false`` on every object."""
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            schema.setdefault("additionalProperties", False)
        for value in schema.values():
            _forbid_extra_keys(value)
    elif isinstance(schema, list):
        for item in schema:
            _forbid_extra_keys(item)


class _BetaMessages(Protocol):
    def create(self, **kwargs: Any) -> Any: ...


class ClaudeClient:
    """Wraps the Anthropic SDK with project defaults."""

    def __init__(self, settings: Settings, messages: _BetaMessages | None = None) -> None:
        self._settings = settings
        self._messages: _BetaMessages
        if messages is None:
            api_key = (
                settings.anthropic_api_key.get_secret_value()
                if settings.anthropic_api_key
                else None
            )
            # With no key, the SDK resolves ANTHROPIC_API_KEY or an `ant auth login` profile.
            sdk = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
            self._messages = cast(_BetaMessages, sdk.beta.messages)
        else:
            self._messages = messages

    @property
    def messages(self) -> _BetaMessages:
        """The underlying messages API (used by the eval recorder to wrap it)."""
        return self._messages

    def ask(
        self,
        prompt: str,
        *,
        system: str | None = None,
        effort: Effort | None = None,
        model: str | None = None,
    ) -> ClaudeReply:
        return self._send(
            [{"role": "user", "content": prompt}], system=system, effort=effort, model=model
        )

    def ask_with_sources(
        self,
        question: str,
        sources: Sequence[Source],
        *,
        system: str | None = None,
        effort: Effort | None = None,
        model: str | None = None,
    ) -> ClaudeReply:
        """Answer from the given passages. Claude cites them; inline markers [n] in the
        reply text refer to ``sources[n - 1]``."""
        blocks: list[dict[str, Any]] = [
            {
                "type": "search_result",
                "source": src.source or "local-index",
                "title": src.title,
                "content": [{"type": "text", "text": src.text}],
                "citations": {"enabled": True},
            }
            for src in sources
        ]
        blocks.append({"type": "text", "text": question})
        return self._send(
            [{"role": "user", "content": blocks}],
            system=system,
            effort=effort,
            model=model,
            mark_citations=True,
        )

    def ask_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
        effort: Effort | None = None,
        model: str | None = None,
    ) -> tuple[T, ClaudeReply]:
        """Ask for JSON that matches a Pydantic model. The API constrains the output to the
        schema, and we validate it again so callers get a typed object or a clear error."""
        json_schema = schema.model_json_schema()
        _forbid_extra_keys(json_schema)
        response = self._request(
            [{"role": "user", "content": prompt}],
            system=system,
            effort=effort,
            model=model,
            output_format={"type": "json_schema", "schema": json_schema},
        )
        reply = self._to_reply(response)
        try:
            return schema.model_validate_json(reply.text), reply
        except ValidationError as exc:
            raise ClaudeError(
                f"Claude returned output that does not match {schema.__name__}."
            ) from exc

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None,
        tools: Sequence[dict[str, Any]],
        effort: Effort | None = None,
        model: str | None = None,
    ) -> ChatTurn:
        """One turn of a tool conversation. The caller runs any tool calls and loops."""
        response = self._request(messages, system=system, effort=effort, model=model, tools=tools)
        if response.stop_reason == "max_tokens":
            raise ClaudeError("The answer was cut off (max_tokens). Raise STOCKAGENT_MAX_TOKENS.")
        reply = self._to_reply(response)
        content = [p for b in response.content if (p := _block_to_param(b)) is not None]
        calls = tuple(
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input))
            for b in response.content
            if b.type == "tool_use"
        )
        return ChatTurn(reply=reply, content=content, tool_calls=calls)

    def _send(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None,
        effort: Effort | None,
        model: str | None,
        mark_citations: bool = False,
    ) -> ClaudeReply:
        response = self._request(messages, system=system, effort=effort, model=model)
        return self._to_reply(response, mark_citations=mark_citations)

    def _request(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None,
        effort: Effort | None,
        model: str | None,
        tools: Sequence[dict[str, Any]] = (),
        output_format: dict[str, Any] | None = None,
    ) -> Any:
        model = model or self._settings.model
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": self._settings.max_tokens,
            "messages": messages,
            "output_config": {"effort": effort or self._settings.effort},
        }
        if output_format:
            request["output_config"]["format"] = output_format
        if tools:
            request["tools"] = list(tools)
        if system:
            request["system"] = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        if model in MODELS_WITH_FALLBACKS:
            request["betas"] = [FALLBACK_BETA]
            request["fallbacks"] = "default"

        started = time.monotonic()
        try:
            response = self._messages.create(**request)
        except anthropic.AuthenticationError as exc:
            raise ClaudeError(
                "Claude rejected the credentials. Run `ant auth login` or set "
                "ANTHROPIC_API_KEY in .env."
            ) from exc
        except anthropic.NotFoundError as exc:
            raise ClaudeError(f"Model {model!r} was not found. Check STOCKAGENT_MODEL.") from exc
        except anthropic.RateLimitError as exc:
            raise ClaudeError("Rate limited after retries. Try again in a minute.") from exc
        except anthropic.BadRequestError as exc:
            raise ClaudeError(f"Claude rejected the request: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise ClaudeError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ClaudeError("Could not reach the Claude API. Check your connection.") from exc
        self._trace(response, request, effort or self._settings.effort, time.monotonic() - started)
        return response

    @staticmethod
    def _trace(response: Any, request: dict[str, Any], effort: str, latency_s: float) -> None:
        usage = response.usage
        read = getattr(usage, "cache_read_input_tokens", None) or 0
        write = getattr(usage, "cache_creation_input_tokens", None) or 0
        text = "".join(b.text for b in response.content if b.type == "text")
        observability.record_generation(
            model=response.model,
            effort=effort,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=read,
            cost_usd=cost_usd(
                response.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=read,
                cache_write_tokens=write,
            ),
            latency_s=latency_s,
            request_id=getattr(response, "_request_id", None),
            prompt=request["messages"],
            output=text,
        )

    @staticmethod
    def _to_reply(response: Any, *, mark_citations: bool = False) -> ClaudeReply:
        if response.stop_reason == "refusal":
            raise ClaudeError("Claude declined this request.")
        text_parts: list[str] = []
        refs: list[CitationRef] = []
        for block in response.content:
            if block.type != "text":
                continue
            text_parts.append(block.text)
            block_refs = [
                CitationRef(c.search_result_index, c.cited_text)
                for c in (getattr(block, "citations", None) or [])
                if c.type == "search_result_location"
            ]
            refs.extend(block_refs)
            if mark_citations and block_refs:
                marks = sorted({r.source_index + 1 for r in block_refs})
                text_parts.append(" " + "".join(f"[{n}]" for n in marks))
        text = "".join(text_parts)
        usage = response.usage
        cache_read = getattr(usage, "cache_read_input_tokens", None) or 0
        cache_write = getattr(usage, "cache_creation_input_tokens", None) or 0
        reply = ClaudeReply(
            text=text,
            model=response.model,
            stop_reason=response.stop_reason,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            cost_usd=cost_usd(
                response.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=cache_read,
                cache_write_tokens=cache_write,
            ),
            request_id=getattr(response, "_request_id", None),
            citations=tuple(refs),
        )
        log.info(
            "claude_call",
            extra={
                "model": reply.model,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "cost_usd": reply.cost_usd,
                "request_id": reply.request_id,
            },
        )
        return reply
