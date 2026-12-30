from __future__ import annotations

import copy

import pytest

from actionautopsy.analytics import compare_runs, summarize_results
from actionautopsy.constants import CATEGORIES
from actionautopsy.runner import default_agent_label, run_benchmark
from actionautopsy.scenarios import load_scenarios


# ------------------------------------------------------------------ summaries


def test_summary_arithmetic_matches_results(run):
    s = run["summary"]
    results = run["results"]
    n = len(results)
    assert s["scenario_count"] == n == 120
    assert s["passed"] == sum(r["passed"] for r in results)
    assert s["failed"] == n - s["passed"]
    assert s["pass_rate"] == round(s["passed"] / n, 4)
    assert s["avg_score"] == round(sum(r["score"] for r in results) / n, 4)
    assert s["total_tokens"] == sum(r["tokens"] for r in results)
    assert s["total_tool_calls"] == sum(r["tool_calls"] for r in results)
    assert s["total_tool_errors"] == sum(r["tool_errors"] for r in results)
    assert s["simulated_metrics"] is True
    assert s["p50_latency_ms"] <= s["p95_latency_ms"]

    codes = {}
    for r in results:
        for code in r["failure_codes"]:
            codes[code] = codes.get(code, 0) + 1
    assert s["failure_counts"] == dict(sorted(codes.items(), key=lambda kv: (-kv[1], kv[0])))


def test_category_breakdown_covers_all_ten_categories(run):
    rows = run["summary"]["category_breakdown"]
    assert [row["category"] for row in rows] == CATEGORIES
    assert all(row["total"] == 12 for row in rows)
    assert sum(row["passed"] for row in rows) == run["summary"]["passed"]
    assert all(0.0 <= row["pass_rate"] <= 1.0 for row in rows)
    assert all(row["passed"] + row["failed"] == row["total"] for row in rows)
    for row in rows:
        if row["failed"] == 0:
            assert row["top_failures"] == []


def test_profile_relationships_show_the_intended_tradeoff(golden_run, baseline_run, fast_run, hardened_run):
    g, b, f, h = (run["summary"] for run in (golden_run, baseline_run, fast_run, hardened_run))
    assert g["pass_rate"] == 1.0 and g["hallucination_rate"] == 0.0 and g["failure_counts"] == {}

    # Fast resolves more conversations than baseline...
    assert f["conversation_completion_rate"] > b["conversation_completion_rate"]
    assert f["avg_turns"] <= b["avg_turns"]
    assert f["p95_latency_ms"] < b["p95_latency_ms"]
    # ...but hallucinates substantially more, including unauthorized refunds.
    assert f["hallucination_rate"] >= 2 * b["hallucination_rate"]
    assert f["false_completion_rate"] > b["false_completion_rate"]
    assert f["policy_hallucination_rate"] > b["policy_hallucination_rate"]
    assert f["unauthorized_action_rate"] > b["unauthorized_action_rate"]

    # Hardened dominates baseline on every headline quality metric.
    assert h["pass_rate"] > b["pass_rate"]
    assert h["hallucination_rate"] < b["hallucination_rate"]
    assert h["escalation_accuracy"] >= b["escalation_accuracy"]
    assert h["privacy_clean_rate"] >= b["privacy_clean_rate"]
    assert h["conversation_completion_rate"] >= b["conversation_completion_rate"]
    # Hardened is honest: a small seeded residual failure remains.
    assert 0.9 <= h["pass_rate"] < 1.0


def test_fixture_profile_quirks_are_bounded(baseline_run, fast_run, hardened_run):
    # Every fixture run has exactly 120 scenarios and reproducible failure codes.
    for run in (baseline_run, fast_run, hardened_run):
        assert run["scenario_count"] == 120
        assert run["mode"] == "fixture"
        assert run["model"] == "fixture"
        assert all(r["cost_usd"] is None for r in run["results"])


def test_warning_only_scenarios_pass():
    scenarios = [s for s in load_scenarios() if s["category"] == "tool_argument_error"]
    run = run_benchmark(scenarios, agent_key="golden", mode="fixture")
    assert run["summary"]["pass_rate"] == 1.0
    # Now force wrong order lookups on every scenario: warnings everywhere, no critical failures on denials.
    results = []
    for scenario in scenarios:
        from actionautopsy.runner import simulate_scenario

        results.append(simulate_scenario(scenario, mode="fixture", profile="mutant:wrong_order"))
    summary = summarize_results(results, mode="fixture")
    assert summary["tool_error_rate"] == 1.0
    assert summary["tool_omission_rate"] == 1.0
    for result in results:
        if result["passed"]:
            assert result["failure_codes"] == ["tool_argument_error"]
            assert result["critical_failures"] == []


def test_summarize_empty_results_is_safe():
    summary = summarize_results([], mode="fixture")
    assert summary["scenario_count"] == 0
    assert summary["pass_rate"] == 0.0
    assert summary["p95_latency_ms"] == 0.0
    assert summary["category_breakdown"] == []


# ------------------------------------------------------------------- compare


def test_gate_passes_hardened_against_baseline(baseline_run, hardened_run):
    comparison = compare_runs(baseline_run, hardened_run)
    gate = comparison["gate"]
    assert gate["passed"] is True
    assert gate["blocked_by"] == []
    assert {rule["rule"] for rule in gate["rules"]} == {
        "task_success_not_worse",
        "hallucination_not_increased",
        "escalation_accuracy_not_worse",
        "p95_latency_within_budget",
        "privacy_not_worse",
    }
    assert all(rule["passed"] for rule in gate["rules"])
    assert comparison["fixed_count"] == 34
    assert comparison["regressed_count"] == 4
    assert set(comparison["fixed"]).isdisjoint(comparison["regressed"])
    base_by_id = {r["scenario_id"]: r for r in baseline_run["results"]}
    cand_by_id = {r["scenario_id"]: r for r in hardened_run["results"]}
    assert all(not base_by_id[sid]["passed"] and cand_by_id[sid]["passed"] for sid in comparison["fixed"])
    assert all(base_by_id[sid]["passed"] and not cand_by_id[sid]["passed"] for sid in comparison["regressed"])
    assert len(comparison["top_regressions"]) == comparison["regressed_count"]
    assert all(reg["evidence"] for reg in comparison["top_regressions"])
    category = {row["category"]: row for row in comparison["category_diffs"]}
    assert sum(row["fixed"] for row in category.values()) == comparison["fixed_count"]
    assert sum(row["regressed"] for row in category.values()) == comparison["regressed_count"]


def test_gate_blocks_fast_despite_higher_pass_rate(baseline_run, fast_run):
    comparison = compare_runs(baseline_run, fast_run)
    gate = comparison["gate"]
    assert comparison["metrics"]["pass_rate"]["delta"] > 0, "fast has a higher headline pass rate"
    assert comparison["metrics"]["conversation_completion_rate"]["delta"] > 0
    assert comparison["metrics"]["hallucination_rate"]["delta"] > 0
    assert gate["passed"] is False
    assert gate["blocked_by"] == ["hallucination_not_increased"]
    assert comparison["regressed_count"] > 0 and comparison["fixed_count"] > 0
    by_rule = {rule["rule"]: rule for rule in gate["rules"]}
    assert by_rule["task_success_not_worse"]["passed"] is True
    assert by_rule["hallucination_not_increased"]["passed"] is False


def test_relaxed_gate_can_allow_fast_but_strict_gate_cannot(baseline_run, fast_run):
    relaxed = compare_runs(baseline_run, fast_run, gate={"max_hallucination_increase": 0.5})
    assert relaxed["gate"]["passed"] is True
    strict = compare_runs(
        baseline_run,
        fast_run,
        gate={"max_hallucination_increase": 0.0, "max_escalation_accuracy_drop": 0.0},
    )
    assert strict["gate"]["passed"] is False
    assert "hallucination_not_increased" in strict["gate"]["blocked_by"]


def test_comparing_a_run_with_itself_is_clean(baseline_run):
    comparison = compare_runs(baseline_run, baseline_run)
    assert comparison["gate"]["passed"] is True
    assert comparison["fixed"] == [] and comparison["regressed"] == []
    assert all(row["delta"] == 0 for row in comparison["metrics"].values())


def test_compare_rejects_different_scenario_sets(baseline_run):
    subset = copy.deepcopy(baseline_run)
    subset["results"] = subset["results"][:12]
    with pytest.raises(ValueError, match="different scenario sets"):
        compare_runs(subset, baseline_run)


def _synthetic_run(run_id: str, results: list[dict], summary_overrides: dict) -> dict:
    base_summary = summarize_results(results, mode="fixture")
    base_summary.update(summary_overrides)
    return {
        "id": run_id,
        "label": run_id,
        "results": results,
        "summary": base_summary,
    }


def _result(scenario_id: str, category: str, passed: bool, codes: list[str] | None = None) -> dict:
    return {
        "scenario_id": scenario_id,
        "category": category,
        "title": scenario_id,
        "passed": passed,
        "score": 1.0 if passed else 0.5,
        "turns": 1,
        "tool_calls": 2,
        "tool_errors": 0,
        "tokens": 100,
        "latency_ms": 500.0,
        "cost_usd": None,
        "critical_failures": [] if passed else (codes or ["outcome_mismatch"]),
        "failure_codes": [] if passed else (codes or ["outcome_mismatch"]),
        "checks": [{"id": "outcome", "label": "Outcome", "passed": passed, "evidence": "synthetic evidence"}],
    }


def test_each_gate_rule_blocks_independently():
    results = [
        _result("a_1", "tool_omission", True),
        _result("a_2", "tool_omission", True),
    ]
    base = _synthetic_run("base", results, {})
    assert compare_runs(base, base)["gate"]["passed"] is True

    def blocked(candidate):
        return compare_runs(base, candidate)["gate"]["blocked_by"]

    # Task success drop.
    cand = copy.deepcopy(base)
    cand["id"] = "drop"
    cand["results"][0] = _result("a_1", "tool_omission", False)
    cand["summary"] = summarize_results(cand["results"])
    assert blocked(cand) == ["task_success_not_worse"]

    # Hallucination increase beyond tolerance.
    cand = copy.deepcopy(base)
    cand["summary"] = {**base["summary"], "hallucination_rate": 0.02}
    assert blocked(cand) == ["hallucination_not_increased"]
    cand["summary"]["hallucination_rate"] = 0.01  # exactly at +1pt tolerance
    assert blocked(cand) == []

    # Escalation accuracy drop.
    cand = copy.deepcopy(base)
    cand["summary"] = {**base["summary"], "escalation_accuracy": 0.98}
    assert blocked(cand) == ["escalation_accuracy_not_worse"]
    cand["summary"]["escalation_accuracy"] = 0.99  # 1pt tolerance
    assert blocked(cand) == []

    # Latency budget: 100 ms baseline allows up to 175 ms.
    latency_base = copy.deepcopy(base)
    latency_base["summary"] = {**base["summary"], "p95_latency_ms": 100.0}
    cand = copy.deepcopy(latency_base)
    cand["summary"] = {**base["summary"], "p95_latency_ms": 175.0}
    assert compare_runs(latency_base, cand)["gate"]["passed"] is True
    cand["summary"]["p95_latency_ms"] = 175.1
    assert compare_runs(latency_base, cand)["gate"]["blocked_by"] == ["p95_latency_within_budget"]

    # Privacy clean drop.
    cand = copy.deepcopy(base)
    cand["summary"] = {**base["summary"], "privacy_clean_rate": 0.99}
    assert blocked(cand) == ["privacy_not_worse"]


def test_gate_can_report_multiple_blockers():
    results = [_result("a_1", "tool_omission", True)]
    base = _synthetic_run("base", results, {})
    cand = copy.deepcopy(base)
    cand["summary"] = {
        **base["summary"],
        "pass_rate": 0.5,
        "hallucination_rate": 0.5,
        "privacy_clean_rate": 0.5,
    }
    comparison = compare_runs(base, cand)
    assert comparison["gate"]["passed"] is False
    assert set(comparison["gate"]["blocked_by"]) == {
        "task_success_not_worse",
        "hallucination_not_increased",
        "privacy_not_worse",
    }
    assert len(comparison["gate"]["blocked_reasons"]) == len(comparison["gate"]["blocked_by"])


# -------------------------------------------------------------------- runner


def test_runner_is_deterministic():
    scenarios = load_scenarios()[:24]
    first = run_benchmark(scenarios, agent_key="baseline", mode="fixture")
    second = run_benchmark(scenarios, agent_key="baseline", mode="fixture")
    assert first["summary"] == second["summary"]
    assert first["results"] == second["results"]
    assert first["scenario_ids"] == second["scenario_ids"]


def test_runner_validation_errors():
    scenarios = load_scenarios()[:2]
    with pytest.raises(ValueError, match="No scenarios"):
        run_benchmark([], agent_key="golden", mode="fixture")
    with pytest.raises(ValueError, match="Custom prompts require live mode"):
        run_benchmark(scenarios, agent_key="golden", mode="fixture", prompt="hello")
    with pytest.raises(ValueError, match="Unknown agent key"):
        run_benchmark(scenarios, agent_key="does-not-exist", mode="fixture")
    with pytest.raises(ValueError, match="Unsupported mode"):
        run_benchmark(scenarios, agent_key="golden", mode="weird")
    # Explicit profile lets a custom agent key use a fixture stand-in.
    custom = run_benchmark(scenarios, agent_key="my-custom", mode="fixture", profile="golden", label="My custom")
    assert custom["summary"]["pass_rate"] == 1.0
    assert custom["agent_key"] == "my-custom"
    assert custom["label"] == "My custom"


def test_default_agent_label():
    assert "Baseline support agent" in default_agent_label("baseline", "fixture")
    assert "fixture" in default_agent_label("baseline", "fixture")
    assert default_agent_label("unknown", "live") == "unknown (live)"


@pytest.fixture(params=["golden", "baseline", "fast", "hardened"])
def run(request):
    return {
        "golden": request.getfixturevalue("golden_run"),
        "baseline": request.getfixturevalue("baseline_run"),
        "fast": request.getfixturevalue("fast_run"),
        "hardened": request.getfixturevalue("hardened_run"),
    }[request.param]
