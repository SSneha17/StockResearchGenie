"""Application settings, loaded from environment variables and a git-ignored .env file.

Startup checks live here so the app fails fast on unsafe or missing configuration.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Effort = Literal["low", "medium", "high", "xhigh", "max"]

ALPACA_PAPER_HOST = "paper-api.alpaca.markets"


class ConfigError(ValueError):
    """Raised when configuration is unsafe or invalid."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Claude. None is fine: the SDK also reads an `ant auth login` profile.
    anthropic_api_key: SecretStr | None = None
    model: str = Field(default="claude-haiku-5-5", alias="STOCKAGENT_MODEL")
    effort: Effort = Field(default="low", alias="STOCKAGENT_EFFORT")
    max_tokens: int = Field(default=4096, ge=256, le=64000, alias="STOCKAGENT_MAX_TOKENS")

    watchlist: Annotated[list[str], NoDecode] = Field(
        default=["AAPL", "MSFT", "NVDA", "JPM", "XOM"], alias="STOCKAGENT_WATCHLIST"
    )

    # Alpaca, paper trading only.
    alpaca_api_key: SecretStr | None = None
    alpaca_secret_key: SecretStr | None = None
    alpaca_base_url: str = f"https://{ALPACA_PAPER_HOST}"

    # Langfuse tracing.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    @field_validator("anthropic_api_key", "alpaca_api_key", "alpaca_secret_key", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("watchlist", mode="before")
    @classmethod
    def _parse_watchlist(cls, value: object) -> object:
        if isinstance(value, str):
            value = [part for part in value.split(",") if part.strip()]
        if isinstance(value, list):
            tickers = [str(t).strip().upper() for t in value]
            if not tickers:
                raise ConfigError("STOCKAGENT_WATCHLIST must name at least one ticker")
            return tickers
        return value

    @field_validator("alpaca_base_url")
    @classmethod
    def _paper_only(cls, value: str) -> str:
        host = urlparse(value).hostname
        if host != ALPACA_PAPER_HOST:
            raise ConfigError(
                f"ALPACA_BASE_URL must point at {ALPACA_PAPER_HOST} (paper trading only); "
                f"got host {host!r}"
            )
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once per process."""
    return Settings()
