"""ClaudeClient: the only module that talks to the Anthropic API.

Every call goes through here so model, effort, refusal fallbacks, cost tracking and
error handling stay consistent across agents.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol, cast

import anthropic

from stockagent.config import Effort, Settings
from stockagent.llm.pricing import cost_usd

log = logging.getLogger(__name__)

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

    def ask(
        self,
        prompt: str,
        *,
        system: str | None = None,
        effort: Effort | None = None,
        model: str | None = None,
    ) -> ClaudeReply:
        model = model or self._settings.model
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": self._settings.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {"effort": effort or self._settings.effort},
        }
        if system:
            request["system"] = [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ]
        if model in MODELS_WITH_FALLBACKS:
            request["betas"] = [FALLBACK_BETA]
            request["fallbacks"] = "default"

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

        return self._to_reply(response)

    @staticmethod
    def _to_reply(response: Any) -> ClaudeReply:
        if response.stop_reason == "refusal":
            raise ClaudeError("Claude declined this request.")
        text = "".join(block.text for block in response.content if block.type == "text")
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
