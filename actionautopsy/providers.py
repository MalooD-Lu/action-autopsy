"""Minimal OpenAI-compatible chat-completions client.

Works with OpenAI, OpenRouter, vLLM, Ollama's OpenAI endpoint, and other
compatible gateways. The fixture runner never imports or calls this module's
network path, so tests and demos run at zero cost.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from actionautopsy.config import Settings, get_settings


class ProviderError(RuntimeError):
    """Raised when a live model call fails after retries."""


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    finish_reason: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMProvider:
    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:  # pragma: no cover - interface
        raise NotImplementedError


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None):
        self.settings = settings or get_settings()
        if not self.settings.llm_api_key:
            raise ProviderError(
                "No live provider key configured. Set ACTIONAUTOPSY_API_KEY (or OPENAI_API_KEY), "
                "or run in fixture mode."
            )
        self._client = httpx.Client(
            base_url=self.settings.llm_base_url,
            timeout=self.settings.request_timeout_seconds,
            transport=transport,
            headers={
                "Authorization": f"Bearer {self.settings.llm_api_key}",
                "Content-Type": "application/json",
            },
        )

    def close(self) -> None:
        self._client.close()

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or self.settings.max_output_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if response_format:
            payload["response_format"] = response_format

        started = time.perf_counter()
        last_error: str | None = None
        for attempt in range(3):
            try:
                response = self._client.post("/chat/completions", json=payload)
                if response.status_code in {429, 500, 502, 503, 504}:
                    last_error = f"HTTP {response.status_code}: {response.text[:300]}"
                    time.sleep(0.75 * (attempt + 1))
                    continue
                if response.status_code >= 400:
                    raise ProviderError(f"Provider returned HTTP {response.status_code}: {response.text[:500]}")
                data = response.json()
                break
            except httpx.HTTPError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                time.sleep(0.75 * (attempt + 1))
        else:
            raise ProviderError(f"Live model call failed after retries: {last_error}")

        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"Provider returned no choices: {str(data)[:400]}")
        message = choices[0].get("message") or {}
        raw_calls = message.get("tool_calls") or []
        parsed_calls: list[dict[str, Any]] = []
        for call in raw_calls:
            function = call.get("function") or {}
            raw_args = function.get("arguments") or "{}"
            try:
                arguments = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (json.JSONDecodeError, TypeError, ValueError):
                arguments = {"__invalid_json__": str(raw_args)}
            parsed_calls.append(
                {
                    "id": call.get("id") or f"call_{len(parsed_calls) + 1}",
                    "name": function.get("name", ""),
                    "arguments": arguments,
                }
            )
        usage = data.get("usage") or {}
        latency_ms = (time.perf_counter() - started) * 1000
        return LLMResponse(
            content=message.get("content") or "",
            tool_calls=parsed_calls,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=latency_ms,
            finish_reason=choices[0].get("finish_reason"),
        )
