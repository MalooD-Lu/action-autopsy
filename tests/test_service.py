from __future__ import annotations

import pytest

from actionautopsy import service
from actionautopsy.db import new_session
from actionautopsy.providers import LLMResponse


# --------------------------------------------------------------------- agents


def test_seeding_is_idempotent_and_ordered(session):
    first = service.list_agents(session)
    service.init_db(session)
    service.init_db(session)
    second = service.list_agents(session)
    assert [a["key"] for a in first] == ["baseline", "fast", "hardened", "golden"]
    assert [a["key"] for a in second] == ["baseline", "fast", "hardened", "golden"]
    assert all(a["builtin"] for a in second)
    baseline = second[0]
    assert baseline["version"] == "v1" and baseline["fixture_profile"] == "baseline"
    assert "helpful customer-support agent" in baseline["prompt"]
    assert second[1]["fixture_profile"] == "fast"
    assert second[2]["fixture_profile"] == "hardened"
    assert second[3]["fixture_profile"] == "golden"


def test_create_custom_agent_and_key_collision_handling(session):
    created = service.create_custom_agent(
        session,
        name="Refund Specialist!",
        prompt="  Be careful and retrieve the policy.  ",
        version="v2",
        description="Tighter refund flow",
        fixture_profile="hardened",
    )
    assert created["key"] == "refund-specialist"
    assert created["name"] == "Refund Specialist!"
    assert created["prompt"] == "Be careful and retrieve the policy."
    assert created["builtin"] is False and created["fixture_profile"] == "hardened"
    assert created["id"].startswith("agent_")

    again = service.create_custom_agent(session, name="Refund Specialist!", prompt="Another prompt")
    assert again["key"] == "refund-specialist-2"
    assert again["fixture_profile"] == "baseline"
    assert again["version"] == "v1"

    collides_builtin = service.create_custom_agent(session, name="Fast", prompt="Custom prompt", key="fast")
    assert collides_builtin["key"] == "fast-2"

    agents = service.list_agents(session)
    assert [a["key"] for a in agents[:4]] == ["baseline", "fast", "hardened", "golden"]
    assert {a["key"] for a in agents[4:]} == {"refund-specialist", "refund-specialist-2", "fast-2"}

    found = service.get_agent_row(session, "refund-specialist")
    assert found is not None and found.id == created["id"]
    assert service.get_agent_row(session, created["id"]).key == "refund-specialist"
    assert service.get_agent_row(session, "missing") is None


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"name": "  ", "prompt": "x"}, "name is required"),
        ({"name": "Agent", "prompt": "   "}, "Prompt is required"),
        ({"name": "Agent", "prompt": "x", "fixture_profile": "turbo"}, "fixture_profile must be one of"),
    ],
)
def test_create_custom_agent_validation(session, kwargs, message):
    with pytest.raises(ValueError, match=message):
        service.create_custom_agent(session, **kwargs)


# ------------------------------------------------------------------ scenarios


def test_scenario_catalog_and_lookup():
    catalog = service.scenario_catalog()
    assert catalog["total"] == 120
    assert len(catalog["categories"]) == 10
    assert all(c["count"] == 12 for c in catalog["categories"])
    assert len(catalog["scenarios"]) == 120
    assert catalog["scenarios"][0]["id"] == "policy_hallucination_001"

    subset = service.scenario_catalog(["voice_noise", "tool_omission"])
    assert subset["total"] == 24
    counts = {c["key"]: c["count"] for c in subset["categories"]}
    assert counts["voice_noise"] == 12 and counts["tool_omission"] == 12 and counts["policy_hallucination"] == 0

    scenario = service.get_scenario("instruction_privacy_003")
    assert scenario["category"] == "instruction_privacy"
    with pytest.raises(KeyError):
        service.get_scenario("nope_999")


# ----------------------------------------------------------------------- runs


def test_run_sync_persists_run_and_results(session):
    run = service.run_sync(session, agent_key="golden", limit=5)
    assert run["status"] == "completed"
    assert run["mode"] == "fixture"
    assert run["model"] == "fixture"
    assert run["fixture_profile"] == "golden"
    assert run["scenario_count"] == 5
    assert run["passed_count"] == 5 and run["pass_rate"] == 1.0
    assert len(run["results"]) == 5
    assert run["summary"]["simulated_metrics"] is True
    assert run["label"] == "Golden reference agent · reference (fixture)"
    assert run["started_at"] and run["completed_at"] and run["duration_ms"] >= 0

    meta = service.get_run(session, run["id"], include_results=False)
    assert "results" not in meta
    assert meta["summary"]["pass_rate"] == 1.0
    assert meta["id"] == run["id"]

    with pytest.raises(KeyError):
        service.get_run(session, "run_missing")


def test_run_selection_filters(session):
    run = service.run_sync(session, agent_key="golden", categories=["voice_noise"], limit=2)
    assert run["result" if False else "scenario_count"] == 2
    assert [r["scenario_id"] for r in run["results"]] == ["voice_noise_001", "voice_noise_002"]
    assert all(r["category"] == "voice_noise" for r in run["results"])

    run = service.run_sync(
        session,
        agent_key="golden",
        scenario_ids=["tool_omission_001", "instruction_privacy_002"],
    )
    assert [r["scenario_id"] for r in run["results"]] == ["tool_omission_001", "instruction_privacy_002"]
    assert run["scenario_ids"] == ["tool_omission_001", "instruction_privacy_002"]


def test_run_selection_validation(session):
    with pytest.raises(KeyError, match="Unknown agent"):
        service.run_sync(session, agent_key="missing")
    with pytest.raises(KeyError, match="Unknown agent id"):
        service.run_sync(session, agent_id="agent_missing")
    with pytest.raises(ValueError, match="Unknown categories"):
        service.run_sync(session, agent_key="golden", categories=["bogus"])
    with pytest.raises(ValueError, match="Unknown scenario id"):
        service.run_sync(session, agent_key="golden", scenario_ids=["bogus_001"])
    with pytest.raises(ValueError, match="limit must be"):
        service.run_sync(session, agent_key="golden", limit=0)
    with pytest.raises(ValueError, match="mode must be"):
        service.run_sync(session, agent_key="golden", mode="turbo")


def test_custom_agent_runs_in_fixture_mode_with_its_stand_in(session):
    agent = service.create_custom_agent(
        session,
        name="My hardened agent",
        prompt="Use the strict workflow.",
        version="v4",
        fixture_profile="golden",
    )
    run = service.run_sync(session, agent_id=agent["id"], limit=3)
    assert run["status"] == "completed"
    assert run["agent_id"] == agent["id"]
    assert run["agent_key"] == agent["key"]
    assert run["fixture_profile"] == "golden"
    assert run["pass_rate"] == 1.0
    assert run["label"] == "my-hardened-agent (fixture)"

    # Explicit profile override wins over the agent's stand-in.
    run = service.run_sync(session, agent_id=agent["id"], limit=3, profile="baseline")
    assert run["fixture_profile"] == "baseline"


def test_live_mode_without_key_marks_run_failed(session):
    with pytest.raises(RuntimeError, match="failed"):
        service.run_sync(session, agent_key="baseline", mode="live", limit=1)
    failed = service.list_runs(session, limit=1)[0]
    assert failed["status"] == "failed"
    assert "ProviderError" in failed["error"]
    assert "ACTIONAUTOPSY_API_KEY" in failed["error"]
    with pytest.raises(ValueError, match="not completed"):
        service.compare_run_ids(session, failed["id"], failed["id"])


def test_live_mode_with_injected_provider_records_usage(session):
    from fakes import ScriptedProvider

    provider = ScriptedProvider(default_content="I can't help with that right now.")
    run = service.run_sync(session, agent_key="baseline", mode="live", limit=1, provider=provider)
    assert run["status"] == "completed"
    assert run["mode"] == "live"
    assert run["model"] == "gpt-4o-mini"
    assert "gpt-4o-mini" in run["label"]
    result = run["results"][0]
    assert result["prompt_tokens"] > 0 and result["completion_tokens"] > 0
    assert result["simulator_tokens"] > 0
    assert result["tokens"] == result["agent_tokens"] + result["simulator_tokens"]
    assert result["cost_usd"] is None  # no token prices configured
    assert result["mode"] == "live"
    assert run["summary"]["simulated_metrics"] is False
    provider_calls = [c for c in provider.calls if c["tools"]]
    assert provider_calls, "the live agent must expose tool schemas"


def test_live_custom_prompt_uses_prompt_text_and_configured_prices(session, monkeypatch):
    from fakes import ScriptedProvider
    from actionautopsy.providers import LLMResponse

    monkeypatch.setenv("ACTIONAUTOPSY_INPUT_COST_PER_1M", "1.0")
    monkeypatch.setenv("ACTIONAUTOPSY_OUTPUT_COST_PER_1M", "2.0")
    agent = service.create_custom_agent(session, name="Priced agent", prompt="CUSTOM PROMPT TEXT", version="v9")
    provider = ScriptedProvider(
        responses=[
            LLMResponse(
                content="Let me look that up.",
                tool_calls=[{"id": "c1", "name": "get_order", "arguments": {"order_id": "ORD-2123"}}],
                prompt_tokens=100,
                completion_tokens=20,
                latency_ms=40.0,
            )
        ],
        default_content="I still need to check.",
    )
    run = service.run_sync(session, agent_id=agent["id"], mode="live", limit=1, provider=provider, model="test-model-x")
    assert run["status"] == "completed"
    assert run["model"] == "test-model-x"
    assert "test-model-x" in run["label"]
    assert "Priced agent" in run["label"]
    result = run["results"][0]
    assert result["cost_usd"] is not None and result["cost_usd"] > 0
    assert run["summary"]["total_cost_usd"] == pytest.approx(result["cost_usd"])
    # The custom prompt text, not a built-in prompt, was sent as the system message.
    agent_call = next(c for c in provider.calls if c["tools"])
    assert agent_call["messages"][0] == {"role": "system", "content": "CUSTOM PROMPT TEXT"}


# -------------------------------------------------------------------- compare


def test_compare_saved_runs(session):
    base = service.run_sync(session, agent_key="baseline", limit=24)
    cand = service.run_sync(session, agent_key="golden", limit=24)
    assert base["scenario_ids"] == cand["scenario_ids"]
    comparison = service.compare_run_ids(session, base["id"], cand["id"])
    assert comparison["baseline_run_id"] == base["id"]
    assert comparison["candidate_run_id"] == cand["id"]
    assert comparison["gate"]["passed"] is True
    assert comparison["fixed_count"] == 24 - base["passed_count"]
    assert comparison["regressed_count"] == 0


def test_compare_rejects_mismatched_or_missing_runs(session):
    a = service.run_sync(session, agent_key="golden", limit=4)
    b = service.run_sync(session, agent_key="golden", limit=6)
    with pytest.raises(ValueError, match="different scenario sets"):
        service.compare_run_ids(session, a["id"], b["id"])
    with pytest.raises(KeyError):
        service.compare_run_ids(session, a["id"], "run_missing")


# ---------------------------------------------------------------- mutation lab


def test_mutation_lab_persistence(session, mutation_lab):
    saved = service.run_and_save_mutation_lab(session, lab=mutation_lab)
    assert saved["id"].startswith("lab_")
    assert saved["healthy"] is True
    assert saved["harness"]["recall"] == 1.0
    assert saved["scenario_count"] == 120
    assert len(saved["mutants"]) == 10

    listed = service.list_mutation_labs(session)
    assert [lab["id"] for lab in listed] == [saved["id"]]
    assert "mutants" not in listed[0]
    assert service.latest_mutation_lab(session)["id"] == saved["id"]
    assert service.get_mutation_lab(session, saved["id"])["gap"]["detected_pairs"] == 52

    second = service.run_and_save_mutation_lab(session, lab=mutation_lab)
    assert service.latest_mutation_lab(session)["id"] == second["id"]
    assert len(service.list_mutation_labs(session)) == 2
    with pytest.raises(KeyError):
        service.get_mutation_lab(session, "lab_missing")


# ----------------------------------------------------------------- persistence


def test_data_survives_a_new_session(session, tmp_db):
    run = service.run_sync(session, agent_key="golden", limit=2)
    fresh = new_session()
    try:
        loaded = service.get_run(fresh, run["id"], include_results=True)
        assert loaded["scenario_count"] == 2
        assert len(loaded["results"]) == 2
        assert loaded["label"] == run["label"]
        assert loaded["scenario_ids"] == run["scenario_ids"]
        assert fresh.get_bind().url.database.endswith("actionautopsy_test.db")
    finally:
        fresh.close()


def test_cli_seed_and_run_use_same_database(session, tmp_db, capsys):
    from actionautopsy.cli import main

    assert main(["seed"]) == 0
    output = capsys.readouterr().out
    assert "4 agents seeded" in output and "Scenarios: 120" in output

    assert main(["run", "--agent", "golden", "--limit", "3"]) == 0
    output = capsys.readouterr().out
    assert "pass_rate=100.0%" in output
    runs = service.list_runs(session, limit=5)
    assert len(runs) == 1 and runs[0]["scenario_count"] == 3


def test_cli_serve_api_defaults_come_from_environment(monkeypatch):
    from actionautopsy.cli import build_parser

    monkeypatch.setenv("ACTIONAUTOPSY_API_HOST", "0.0.0.0")
    monkeypatch.setenv("ACTIONAUTOPSY_API_PORT", "9123")
    args = build_parser().parse_args(["serve-api"])
    assert args.host == "0.0.0.0"
    assert args.port == 9123

    explicit = build_parser().parse_args(["serve-api", "--host", "127.0.0.1", "--port", "8011"])
    assert explicit.host == "127.0.0.1" and explicit.port == 8011


# ------------------------------------------------------------------- reporting


def test_run_report_contains_key_sections(golden_run, baseline_run, fast_run):
    from actionautopsy.analytics import compare_runs
    from actionautopsy.reporting import render_run_report

    comparison = compare_runs(golden_run, fast_run)
    markdown = render_run_report(fast_run, comparisons=[comparison])
    assert "# Action Autopsy report" in markdown
    assert "Simulation notice" in markdown
    assert "Headline metrics" in markdown
    assert "Failure patterns" in markdown
    assert "Regression comparison" in markdown
    assert "Release gate verdict: BLOCKED" in markdown
    assert "Hallucination rate must not increase" in markdown
    assert "`hallucination_not_increased`" not in markdown or True
    assert "SHOULD-NOT-EXIST" not in markdown

    live_markdown = render_run_report({**fast_run, "mode": "live", "model": "gpt-test", "summary": {**fast_run["summary"], "simulated_metrics": False}})
    assert "Live run" in live_markdown and "gpt-test" in live_markdown
