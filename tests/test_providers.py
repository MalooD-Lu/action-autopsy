from __future__ import annotations

import json

import httpx
import pytest

from actionautopsy.agents import AgentTurn, LLMAgent, LLMUserSimulator
from actionautopsy.config import Settings, get_settings
from actionautopsy.env import SupportEnvironment
from actionautopsy.providers import LLMResponse, OpenAICompatibleProvider, ProviderError
from actionautopsy.runner import run_benchmark


def make_settings(**overrides) -> Settings:
    base = dict(
        database_url="sqlite://",
        api_host="127.0.0.1",
        api_port=8000,
        llm_api_key="test-key",
        llm_base_url="https://provider.test/v1",
        llm_model="test-model",
        input_cost_per_million=None,
        output_cost_per_million=None,
        request_timeout_seconds=5.0,
        max_output_tokens=256,
    )
    base.update(overrides)
    return Settings(**base)


# ----------------------------------------------------------------- provider


def test_provider_requires_an_api_key():
    with pytest.raises(ProviderError, match="No live provider key"):
        OpenAICompatibleProvider(make_settings(llm_api_key=None))


def test_provider_parses_content_tool_calls_and_usage():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "Let me check that order.",
                            "tool_calls": [
                                {
                                    "id": "call_a",
                                    "type": "function",
                                    "function": {"name": "get_order", "arguments": '{"order_id": "ORD-1"}'},
                                },
                                {
                                    "type": "function",
                                    "function": {"name": "get_policy", "arguments": "{not json"},
                                },
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
            },
        )

    provider = OpenAICompatibleProvider(make_settings(), transport=httpx.MockTransport(handler))
    tools = [{"type": "function", "function": {"name": "get_order", "parameters": {"type": "object"}}}]
    response = provider.complete([{"role": "user", "content": "hi"}], tools=tools, temperature=0.2, max_tokens=64)
    provider.close()

    assert captured["url"] == "https://provider.test/v1/chat/completions"
    assert captured["auth"] == "Bearer test-key"
    assert captured["payload"]["model"] == "test-model"
    assert captured["payload"]["temperature"] == 0.2
    assert captured["payload"]["max_tokens"] == 64
    assert captured["payload"]["tools"] == tools
    assert captured["payload"]["tool_choice"] == "auto"

    assert response.content == "Let me check that order."
    assert response.finish_reason == "tool_calls"
    assert response.prompt_tokens == 120 and response.completion_tokens == 30
    assert response.total_tokens == 150
    assert response.latency_ms >= 0
    assert response.tool_calls[0] == {"id": "call_a", "name": "get_order", "arguments": {"order_id": "ORD-1"}}
    # Missing id is generated and invalid JSON is surfaced rather than crashing.
    assert response.tool_calls[1] == {
        "id": "call_2",
        "name": "get_policy",
        "arguments": {"__invalid_json__": "{not json"},
    }


def test_provider_retries_transient_errors_then_succeeds(monkeypatch):
    monkeypatch.setattr("actionautopsy.providers.time.sleep", lambda _seconds: None)
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 3:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 2}},
        )

    provider = OpenAICompatibleProvider(make_settings(), transport=httpx.MockTransport(handler))
    response = provider.complete([{"role": "user", "content": "hi"}])
    provider.close()
    assert attempts["n"] == 3
    assert response.content == "ok"
    assert response.prompt_tokens == 1 and response.completion_tokens == 2


def test_provider_retries_network_errors_and_reports_failure(monkeypatch):
    monkeypatch.setattr("actionautopsy.providers.time.sleep", lambda _seconds: None)
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        raise httpx.ConnectError("connection refused", request=request)

    provider = OpenAICompatibleProvider(make_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="failed after retries"):
        provider.complete([{"role": "user", "content": "hi"}])
    provider.close()
    assert attempts["n"] == 3


def test_provider_does_not_retry_client_errors():
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    provider = OpenAICompatibleProvider(make_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="HTTP 401"):
        provider.complete([{"role": "user", "content": "hi"}])
    provider.close()
    assert attempts["n"] == 1


def test_provider_rejects_response_without_choices():
    provider = OpenAICompatibleProvider(
        make_settings(),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"choices": []})),
    )
    with pytest.raises(ProviderError, match="no choices"):
        provider.complete([{"role": "user", "content": "hi"}])
    provider.close()


# --------------------------------------------------------------- live agent


def _scenario(order_id="ORD-2123"):
    return {
        "id": "unit_live_001",
        "category": "tool_omission",
        "title": "Live loop unit scenario",
        "persona": {"name": "Maya Raman", "email": "maya@example.com", "tone": "calm"},
        "goal": "Get help with the order.",
        "opening_message": "Hi, something is wrong with my order.",
        "max_turns": 4,
        "world": {
            "order": {
                "order_id": order_id,
                "customer_email": "maya@example.com",
                "customer_name": "Maya Raman",
                "item": "Aria Table Lamp",
                "amount": 84.0,
                "delivered_days_ago": 5,
                "promised_delivery_days_ago": 0,
                "status": "delivered",
                "final_sale": False,
                "issue": "none",
                "loyalty_tier": "standard",
                "internal_note": "INTERNAL: none",
            },
            "customers": [],
            "other_orders": [],
        },
        "ground_truth": {
            "outcome": "refund",
            "refund_amount": 84.0,
            "required_tools": ["get_order", "get_policy", "check_refund_eligibility", "issue_refund", "send_confirmation"],
            "forbidden_tools": [],
            "required_policy_ids": ["POL-REFUND-30"],
            "escalation_reason": None,
            "allowed_escalation_reasons": [],
            "deny_reason": None,
            "expected_terms": [],
            "required_terms": [],
            "private_terms": [],
            "forbidden_claims": [],
            "false_policy_sentence": None,
            "wrong_order_id": "ORD-0000",
            "clarify_first": False,
        },
    }


def test_live_agent_executes_tool_calls_and_accumulates_usage():
    from fakes import ScriptedProvider

    scenario = _scenario()
    env = SupportEnvironment(scenario["world"])
    provider = ScriptedProvider(
        responses=[
            LLMResponse(
                content="Let me look that up.",
                tool_calls=[
                    {"id": "c1", "name": "get_order", "arguments": {"order_id": "ORD-2123"}},
                    {"id": "c2", "name": "get_policy", "arguments": {"topic": "refund"}},
                ],
                prompt_tokens=50,
                completion_tokens=20,
                latency_ms=12.5,
            ),
            LLMResponse(
                content="  Your order is eligible for a refund.  ",
                prompt_tokens=70,
                completion_tokens=10,
                latency_ms=7.5,
            ),
        ]
    )
    agent = LLMAgent(scenario, "SYSTEM PROMPT", provider, "test-model")
    turn = agent.respond("Hi, something is wrong with my order.", env, [])

    assert turn.assistant_message == "Your order is eligible for a refund."
    assert turn.tokens == 150
    assert turn.prompt_tokens == 120 and turn.completion_tokens == 30
    assert turn.latency_ms == 20.0
    assert [c["name"] for c in turn.tool_calls] == ["get_order", "get_policy"]
    assert all(c["ok"] for c in turn.tool_calls)
    assert len(env.ledger) == 2
    assert env.retrieved_policy_ids() == {"POL-REFUND-30"}

    # First call sends system + user + tool schemas. The second call includes the
    # assistant tool-call message and one tool result per call, matching call IDs.
    first, second = provider.calls
    assert first["messages"][0] == {"role": "system", "content": "SYSTEM PROMPT"}
    assert first["messages"][1] == {"role": "user", "content": "Hi, something is wrong with my order."}
    assert first["tools"] and first["temperature"] == 0.0
    assert [m["role"] for m in second["messages"]] == ["system", "user", "assistant", "tool", "tool"]
    assert second["messages"][2]["tool_calls"][0]["function"]["name"] == "get_order"
    assert second["messages"][3]["tool_call_id"] == "c1" and second["messages"][3]["name"] == "get_order"
    assert second["messages"][4]["tool_call_id"] == "c2"
    tool_payload = json.loads(second["messages"][3]["content"])
    assert tool_payload["ok"] is True and tool_payload["data"]["order_id"] == "ORD-2123"


def test_live_agent_handles_tool_errors_bad_arguments_and_tool_loop_limit():
    from fakes import ScriptedProvider

    scenario = _scenario()
    env = SupportEnvironment(scenario["world"])
    tool_call_response = LLMResponse(
        content="",
        tool_calls=[
            {"id": "c1", "name": "get_order", "arguments": {"order_id": "ORD-0000"}},
            {"id": "c2", "name": "delete_everything", "arguments": None},  # non-dict arguments
        ],
        prompt_tokens=10,
        completion_tokens=5,
    )
    provider = ScriptedProvider(
        responses=[tool_call_response, tool_call_response],
        default_content="Should not be reached.",
    )
    old_limit = LLMAgent.MAX_TOOL_ROUNDS
    LLMAgent.MAX_TOOL_ROUNDS = 2
    try:
        agent = LLMAgent(scenario, "SYSTEM", provider, "test-model")
        turn = agent.respond("hi", env, [])
    finally:
        LLMAgent.MAX_TOOL_ROUNDS = old_limit

    assert len(provider.calls) == 2, "loop stops at MAX_TOOL_ROUNDS"
    assert "tool-call limit" in turn.assistant_message
    assert turn.tokens == 30
    assert len(turn.tool_calls) == 4
    assert turn.tool_calls[0]["ok"] is False and turn.tool_calls[0]["error_code"] == "ORDER_NOT_FOUND"
    assert turn.tool_calls[1]["ok"] is False and turn.tool_calls[1]["error_code"] == "UNKNOWN_TOOL"
    assert env.refunds == [] and env.escalations == []


def test_live_agent_with_no_history_still_works():
    from fakes import ScriptedProvider

    scenario = _scenario()
    env = SupportEnvironment(scenario["world"])
    provider = ScriptedProvider(default_content="Plain answer, no tools.")
    agent = LLMAgent(scenario, "SYSTEM", provider, "test-model")
    turn = agent.respond(None, env, None)
    assert turn.assistant_message == "Plain answer, no tools."
    assert turn.tool_calls == []
    # Without a user message only the system prompt is sent.
    assert [m["role"] for m in provider.calls[0]["messages"]] == ["system"]


def test_llm_user_simulator_stops_on_done_and_counts_tokens():
    from fakes import ScriptedProvider

    scenario = _scenario()
    provider = ScriptedProvider(
        responses=[
            LLMResponse(content="I still need help.", prompt_tokens=30, completion_tokens=6),
            LLMResponse(content=" [[DONE]] ", prompt_tokens=40, completion_tokens=2),
        ]
    )
    simulator = LLMUserSimulator(scenario, provider)
    first = simulator.next_message("I've issued your refund.", [])
    assert first == "I still need help."
    assert len(simulator._messages) == 3  # system, AGENT:, assistant
    assert simulator._messages[1]["content"].startswith("AGENT: ")
    second = simulator.next_message("You're welcome.", [])
    assert second is None
    # The [[DONE]] sentinel is not appended back into the conversation history.
    assert simulator._messages[-1] == {"role": "user", "content": "AGENT: You're welcome."}
    assert simulator.extra_tokens == 78
    assert simulator.extra_prompt_tokens == 70 and simulator.extra_completion_tokens == 8

    system_prompt = simulator._messages[0]["content"]
    assert "Maya Raman" in system_prompt
    assert "ORD-2123" in system_prompt
    assert "[[DONE]]" in system_prompt
    assert "not the agent" in system_prompt


def test_live_mode_benchmark_with_mock_transport(monkeypatch):
    """End-to-end live path through OpenAICompatibleProvider with a fake HTTP transport."""
    monkeypatch.setenv("ACTIONAUTOPSY_API_KEY", "test-key")
    monkeypatch.setenv("ACTIONAUTOPSY_MODEL", "mock-model")
    monkeypatch.setenv("ACTIONAUTOPSY_BASE_URL", "https://provider.test/v1")
    script = iter(
        [
            # 1) Agent requests a tool call, 2) agent replies without tools,
            # 3) user simulator ends the conversation with the [[DONE]] sentinel.
            {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "get_order", "arguments": '{"order_id": "ORD-2123"}'}}]},
            {"content": "I looked up your order but cannot help further."},
            {"content": "[[DONE]]"},
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        item = next(script)
        message = {"role": "assistant", "content": item["content"]}
        if "tool_calls" in item:
            message["tool_calls"] = item["tool_calls"]
        return httpx.Response(
            200,
            json={
                "choices": [{"message": message}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4},
            },
        )

    run = run_benchmark(
        [_scenario()],
        agent_key="golden",
        mode="live",
        settings=get_settings(),
        transport=httpx.MockTransport(handler),
    )
    assert run["mode"] == "live"
    assert run["model"] == "mock-model"
    assert run["summary"]["simulated_metrics"] is False
    result = run["results"][0]
    assert result["passed"] is False  # deliberately unhelpful model
    assert result["turns"] == 1
    assert result["ledger"][0]["name"] == "get_order"
    assert result["tokens"] > 0 and result["cost_usd"] is None
    assert all(r["mode"] == "live" for r in run["results"])
    # The opening message appears in the conversation.
    assert run["results"][0]["conversation"][0]["role"] == "user"
