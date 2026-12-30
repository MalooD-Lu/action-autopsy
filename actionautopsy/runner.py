"""Simulation runner for a single scenario or a whole benchmark."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from actionautopsy.agents import (
    BUILTIN_AGENTS,
    AgentTurn,
    FixtureAgent,
    LLMAgent,
    LLMUserSimulator,
    ScriptedUserSimulator,
    get_builtin_agent,
)
from actionautopsy.analytics import summarize_results
from actionautopsy.config import Settings, get_settings
from actionautopsy.env import SupportEnvironment
from actionautopsy.evaluators import evaluate_scenario
from actionautopsy.providers import LLMProvider, OpenAICompatibleProvider
from actionautopsy.scenarios import load_prompt


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _transcript(turns: list[AgentTurn]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for index, turn in enumerate(turns, start=1):
        if turn.user_message:
            events.append({"role": "user", "turn": index, "content": turn.user_message})
        for call in turn.tool_calls:
            events.append(
                {
                    "role": "tool",
                    "turn": index,
                    "name": call["name"],
                    "arguments": call["arguments"],
                    "ok": call["ok"],
                    "result": call.get("result_summary") or call.get("data"),
                    "error_code": call.get("error_code"),
                }
            )
        events.append(
            {
                "role": "assistant",
                "turn": index,
                "content": turn.assistant_message,
                "done": turn.done,
            }
        )
    return events


def simulate_scenario(
    scenario: dict[str, Any],
    *,
    mode: str = "fixture",
    profile: str = "baseline",
    prompt: str = "",
    provider: LLMProvider | None = None,
    model: str = "fixture",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run one conversation and return a complete, serializable result."""
    env = SupportEnvironment(scenario["world"])
    if mode == "fixture":
        agent = FixtureAgent(scenario, profile)
        user_simulator: Any = ScriptedUserSimulator(scenario)
    elif mode == "live":
        if provider is None:
            raise ValueError("Live mode requires a provider")
        agent = LLMAgent(scenario, prompt, provider, model)
        user_simulator = LLMUserSimulator(scenario, provider)
    else:
        raise ValueError(f"Unsupported mode: {mode!r}")

    turns: list[AgentTurn] = []
    next_user_message: str | None = scenario["opening_message"]
    max_turns = int(scenario["max_turns"])
    for step in range(max_turns):
        turn = agent.respond(next_user_message, env, turns)
        turns.append(turn)
        if turn.done:
            break
        if step >= max_turns - 1:
            break
        next_user_message = user_simulator.next_message(turn.assistant_message, turns)
        if next_user_message is None:
            break

    evaluation = evaluate_scenario(scenario, env, turns, mode=mode)
    agent_tokens = sum(t.tokens for t in turns)
    simulator_tokens = int(getattr(user_simulator, "extra_tokens", 0))
    prompt_tokens = sum(t.prompt_tokens for t in turns) + int(
        getattr(user_simulator, "extra_prompt_tokens", 0)
    )
    completion_tokens = sum(t.completion_tokens for t in turns) + int(
        getattr(user_simulator, "extra_completion_tokens", 0)
    )
    total_tokens = agent_tokens + simulator_tokens

    cost_usd: float | None = None
    if mode == "live":
        active_settings = settings or get_settings()
        cost_usd = active_settings.estimated_cost(prompt_tokens, completion_tokens)

    return {
        "scenario_id": scenario["id"],
        "category": scenario["category"],
        "title": scenario["title"],
        "goal": scenario["goal"],
        "passed": evaluation["passed"],
        "task_success": evaluation["task_success"],
        "score": evaluation["score"],
        "critical_failures": evaluation["critical_failures"],
        "warnings": evaluation["warnings"],
        "failure_codes": evaluation["failure_codes"],
        "checks": evaluation["checks"],
        "outcome": evaluation["outcome"],
        "turns": evaluation["turns"],
        "tool_calls": evaluation["tool_calls"],
        "tool_errors": evaluation["tool_errors"],
        "tokens": total_tokens,
        "agent_tokens": agent_tokens,
        "simulator_tokens": simulator_tokens,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": evaluation["latency_ms"],
        "cost_usd": cost_usd,
        "mode": mode,
        "conversation": _transcript(turns),
        "ledger": [record.to_dict() for record in env.ledger],
        "snapshot": env.snapshot(),
        "evaluation": evaluation,
    }


def default_agent_label(agent_key: str, mode: str) -> str:
    try:
        agent = get_builtin_agent(agent_key)
        return f"{agent.name} · {agent.version} ({mode})"
    except KeyError:
        return f"{agent_key} ({mode})"


def run_benchmark(
    scenarios: list[dict[str, Any]],
    *,
    agent_key: str = "baseline",
    mode: str = "fixture",
    profile: str | None = None,
    prompt: str | None = None,
    label: str | None = None,
    model: str | None = None,
    provider: LLMProvider | None = None,
    settings: Settings | None = None,
    transport: Any = None,
) -> dict[str, Any]:
    """Run every supplied scenario and return a JSON-serializable run object."""
    settings = settings or get_settings()
    selected = list(scenarios)
    if not selected:
        raise ValueError("No scenarios selected.")

    builtin = None
    if agent_key in {"baseline", "fast", "hardened", "golden"}:
        builtin = get_builtin_agent(agent_key)

    if mode == "fixture":
        if prompt:
            raise ValueError(
                "Custom prompts require live mode. Fixture mode uses deterministic built-in profiles."
            )
        if builtin is None and profile is None:
            raise ValueError(
                f"Unknown agent key {agent_key!r} for fixture mode. Use one of {sorted(BUILTIN_AGENTS)} "
                "or pass an explicit fixture profile."
            )
        resolved_profile = profile or builtin.fixture_profile
        resolved_prompt = load_prompt(builtin.prompt_file) if builtin else ""
        resolved_model = "fixture"
        active_provider = None
    elif mode == "live":
        resolved_profile = None
        if prompt:
            resolved_prompt = prompt.strip()
            agent_name = label or "custom"
        elif builtin:
            resolved_prompt = load_prompt(builtin.prompt_file)
            agent_name = builtin.name
        else:
            raise ValueError("Live mode needs a built-in agent key or a custom prompt.")
        if not resolved_prompt:
            raise ValueError("Prompt cannot be empty.")
        resolved_model = model or settings.llm_model
        if provider is None:
            provider = OpenAICompatibleProvider(settings, transport=transport)
        active_provider = provider
        label = label or agent_name
    else:
        raise ValueError(f"Unsupported mode: {mode!r}")

    if builtin and mode == "fixture":
        label = label or f"{builtin.name} · {builtin.version} (fixture)"

    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    for scenario in selected:
        results.append(
            simulate_scenario(
                scenario,
                mode=mode,
                profile=resolved_profile or "baseline",
                prompt=resolved_prompt,
                provider=active_provider,
                model=resolved_model or "fixture",
                settings=settings,
            )
        )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    summary = summarize_results(results, mode=mode)
    return {
        "agent_key": agent_key,
        "agent_name": label or agent_key,
        "agent_version": builtin.version if builtin else "custom",
        "label": label or agent_key,
        "mode": mode,
        "fixture_profile": resolved_profile,
        "model": resolved_model,
        "prompt": resolved_prompt,
        "scenario_ids": [s["id"] for s in selected],
        "scenario_count": len(results),
        "status": "completed",
        "summary": summary,
        "results": results,
        "duration_ms": elapsed_ms,
        "started_at": _now(),
        "completed_at": _now(),
    }


__all__ = ["simulate_scenario", "run_benchmark", "default_agent_label"]
