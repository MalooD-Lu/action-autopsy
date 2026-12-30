from __future__ import annotations

import json
from typing import Any

import httpx

from actionautopsy.providers import LLMResponse


class ScriptedProvider:
    """In-memory provider for exercising live-mode loops without network calls."""

    def __init__(self, responses: list[LLMResponse] | None = None, default_content: str = "I can help with that."):
        self.responses = list(responses or [])
        self.default_content = default_content
        self.calls: list[dict[str, Any]] = []

    def complete(self, messages, *, tools=None, temperature=0.0, max_tokens=None, response_format=None) -> LLMResponse:
        self.calls.append({"messages": list(messages), "tools": tools, "temperature": temperature, "max_tokens": max_tokens})
        if self.responses:
            return self.responses.pop(0)
        last = messages[-1] if messages else {}
        if last.get("role") == "user" and str(last.get("content", "")).startswith("AGENT: "):
            # Unscripted user-simulator call: end the conversation.
            return LLMResponse(content="[[DONE]]", prompt_tokens=4, completion_tokens=1, latency_ms=5.0)
        return LLMResponse(content=self.default_content, prompt_tokens=12, completion_tokens=4, latency_ms=8.0)


def chat_completion_body(
    *,
    content: str | None = "Hello",
    tool_calls: list[dict[str, Any]] | None = None,
    prompt_tokens: int = 20,
    completion_tokens: int = 8,
    finish_reason: str | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason or ("tool_calls" if tool_calls else "stop")}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens, "total_tokens": prompt_tokens + completion_tokens},
    }


def chat_transport(
    *,
    content: str | None = "[[DONE]]",
    tool_calls: list[dict[str, Any]] | None = None,
    status: int = 200,
    body: dict[str, Any] | None = None,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if body is not None:
            return httpx.Response(status, json=body)
        if status >= 400:
            return httpx.Response(status, json={"error": {"message": "synthetic failure"}})
        return httpx.Response(status, json=chat_completion_body(content=content, tool_calls=tool_calls))

    return httpx.MockTransport(handler)


def tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }
