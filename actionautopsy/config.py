"""Environment-driven configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    api_host: str
    api_port: int
    llm_api_key: str | None
    llm_base_url: str
    llm_model: str
    input_cost_per_million: float | None
    output_cost_per_million: float | None
    request_timeout_seconds: float
    max_output_tokens: int

    @property
    def live_provider_configured(self) -> bool:
        return bool(self.llm_api_key)

    def estimated_cost(self, prompt_tokens: int, completion_tokens: int) -> float | None:
        if self.input_cost_per_million is None or self.output_cost_per_million is None:
            return None
        return (
            prompt_tokens * self.input_cost_per_million
            + completion_tokens * self.output_cost_per_million
        ) / 1_000_000


def _as_float(value: str | None) -> float | None:
    if value is None or value.strip() == "":
        return None
    return float(value)


def get_settings() -> Settings:
    """Read settings on every call so tests can monkeypatch the environment."""
    api_key = os.getenv("ACTIONAUTOPSY_API_KEY") or os.getenv("OPENAI_API_KEY") or None
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./actionautopsy.db"),
        api_host=os.getenv("ACTIONAUTOPSY_API_HOST", "127.0.0.1"),
        api_port=int(os.getenv("ACTIONAUTOPSY_API_PORT", "8000")),
        llm_api_key=api_key,
        llm_base_url=os.getenv("ACTIONAUTOPSY_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        llm_model=os.getenv("ACTIONAUTOPSY_MODEL", "gpt-4o-mini"),
        input_cost_per_million=_as_float(os.getenv("ACTIONAUTOPSY_INPUT_COST_PER_1M")),
        output_cost_per_million=_as_float(os.getenv("ACTIONAUTOPSY_OUTPUT_COST_PER_1M")),
        request_timeout_seconds=float(os.getenv("ACTIONAUTOPSY_REQUEST_TIMEOUT", "60")),
        max_output_tokens=int(os.getenv("ACTIONAUTOPSY_MAX_OUTPUT_TOKENS", "900")),
    )
