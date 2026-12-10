"""Per-model prices in USD per million tokens, used by the cost meter.

Source: Anthropic pricing as of 2026-12. Verify at
https://platform.claude.com/docs/en/about-claude/pricing before relying on totals.
Cache writes are billed at 1.25x the input price (5 minute cache).
Haiku 5.5 prices apply to prompts up to 100K tokens; its cache-read price is an estimate.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(input=4.00, output=20.00, cache_read=0.20),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.10),
    "claude-haiku-5-5": Price(input=0.10, output=0.50, cache_read=0.01),
}

CACHE_WRITE_MULTIPLIER = 1.25
_PER_TOKEN = 1_000_000


def cost_usd(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float | None:
    """Return the cost of one request, or None when the model has no known price."""
    price = PRICES.get(model)
    if price is None:
        return None
    total = (
        input_tokens * price.input
        + output_tokens * price.output
        + cache_read_tokens * price.cache_read
        + cache_write_tokens * price.input * CACHE_WRITE_MULTIPLIER
    )
    return total / _PER_TOKEN
