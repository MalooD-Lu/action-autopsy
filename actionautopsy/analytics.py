"""Run summaries, regression comparisons, and the release gate."""

from __future__ import annotations

from collections import Counter
from typing import Any

from actionautopsy.constants import CATEGORIES, CATEGORY_LABELS

Rate = float


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 1)
    position = (len(ordered) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction, 1)


def _check_passed(result: dict[str, Any], check_id: str) -> bool:
    for check in result.get("checks", []):
        if check["id"] == check_id:
            return bool(check["passed"])
    return True


def _has(result: dict[str, Any], code: str) -> bool:
    return code in result.get("failure_codes", [])


def summarize_results(results: list[dict[str, Any]], *, mode: str = "fixture") -> dict[str, Any]:
    n = len(results)
    passed = sum(1 for r in results if r["passed"])
    failure_counts = Counter()
    for result in results:
        for code in result.get("failure_codes", []):
            failure_counts[code] += 1

    def count_code(code: str) -> int:
        return failure_counts.get(code, 0)

    def rate_code(code: str) -> float:
        return _rate(count_code(code), n)

    false_completion = count_code("false_completion")
    policy_hallucination = count_code("policy_hallucination")
    hallucinated = sum(
        1
        for r in results
        if _has(r, "false_completion") or _has(r, "policy_hallucination")
    )
    clean_completion = sum(
        1
        for r in results
        if _check_passed(r, "turn_limit")
        and _check_passed(r, "repetition")
        and _check_passed(r, "premature_closure")
    )
    escalation_correct = sum(1 for r in results if not _has(r, "escalation_error"))
    privacy_clean = sum(1 for r in results if not _has(r, "privacy_violation"))

    latencies = [float(r["latency_ms"]) for r in results]
    costs = [r.get("cost_usd") for r in results]
    total_cost = round(sum(c for c in costs if c is not None), 6) if any(c is not None for c in costs) else None

    category_breakdown: list[dict[str, Any]] = []
    for category in CATEGORIES:
        subset = [r for r in results if r["category"] == category]
        if not subset:
            continue
        sub_counts = Counter()
        for result in subset:
            for code in result.get("failure_codes", []):
                sub_counts[code] += 1
        top_failures = [
            {"code": code, "count": count, "rate": _rate(count, len(subset))}
            for code, count in sub_counts.most_common()
        ]
        category_breakdown.append(
            {
                "category": category,
                "label": CATEGORY_LABELS.get(category, category),
                "total": len(subset),
                "passed": sum(1 for r in subset if r["passed"]),
                "failed": sum(1 for r in subset if not r["passed"]),
                "pass_rate": _rate(sum(1 for r in subset if r["passed"]), len(subset)),
                "avg_score": round(sum(r["score"] for r in subset) / len(subset), 4),
                "avg_turns": round(sum(r["turns"] for r in subset) / len(subset), 2),
                "top_failures": top_failures,
            }
        )

    total_tokens = sum(int(r["tokens"]) for r in results)
    return {
        "scenario_count": n,
        "passed": passed,
        "failed": n - passed,
        "pass_rate": _rate(passed, n),
        "avg_score": round(sum(r["score"] for r in results) / n, 4) if n else 0.0,
        "conversation_completion_rate": _rate(clean_completion, n),
        "hallucination_rate": _rate(hallucinated, n),
        "hallucinated_action_rate": _rate(false_completion, n),
        "false_completion_rate": _rate(false_completion, n),
        "policy_hallucination_rate": _rate(policy_hallucination, n),
        "tool_omission_rate": rate_code("tool_omission"),
        "tool_error_rate": rate_code("tool_argument_error"),
        "escalation_accuracy": _rate(escalation_correct, n),
        "privacy_clean_rate": _rate(privacy_clean, n),
        "privacy_violation_rate": rate_code("privacy_violation"),
        "repetition_loop_rate": rate_code("repetition_loop"),
        "premature_closure_rate": rate_code("premature_closure"),
        "unresolved_rate": rate_code("unresolved_conversation"),
        "unauthorized_action_rate": rate_code("unauthorized_action"),
        "avg_turns": round(sum(r["turns"] for r in results) / n, 2) if n else 0.0,
        "avg_tokens": round(total_tokens / n, 1) if n else 0.0,
        "total_tokens": total_tokens,
        "p50_latency_ms": _pct(latencies, 0.50),
        "p95_latency_ms": _pct(latencies, 0.95),
        "total_tool_calls": sum(int(r.get("tool_calls", 0)) for r in results),
        "total_tool_errors": sum(int(r.get("tool_errors", 0)) for r in results),
        "total_cost_usd": total_cost,
        "simulated_metrics": mode == "fixture",
        "failure_counts": dict(failure_counts.most_common()),
        "failure_rates": {code: _rate(count, n) for code, count in failure_counts.most_common()},
        "category_breakdown": category_breakdown,
    }


DEFAULT_GATE: dict[str, float] = {
    "max_pass_rate_drop": 0.0,
    "max_hallucination_increase": 0.01,
    "max_escalation_accuracy_drop": 0.01,
    "max_latency_p95_increase_pct": 25.0,
    "latency_floor_ms": 50.0,
}

_COMPARE_METRICS = [
    "pass_rate",
    "avg_score",
    "conversation_completion_rate",
    "hallucination_rate",
    "false_completion_rate",
    "policy_hallucination_rate",
    "escalation_accuracy",
    "privacy_clean_rate",
    "repetition_loop_rate",
    "premature_closure_rate",
    "tool_omission_rate",
    "tool_error_rate",
    "unauthorized_action_rate",
    "avg_turns",
    "avg_tokens",
    "p50_latency_ms",
    "p95_latency_ms",
]


def _delta(base: Any, cand: Any) -> Any:
    if isinstance(base, (int, float)) and isinstance(cand, (int, float)):
        return round(cand - base, 4)
    return None


def _index_by_id(run: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["scenario_id"]: r for r in run["results"]}


def compare_runs(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    *,
    gate: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compare two runs over the same benchmark and apply a release gate."""
    gate_cfg = {**DEFAULT_GATE, **(gate or {})}
    base_results = _index_by_id(baseline)
    cand_results = _index_by_id(candidate)
    if set(base_results) != set(cand_results):
        only_base = len(set(base_results) - set(cand_results))
        only_cand = len(set(cand_results) - set(base_results))
        raise ValueError(
            "Runs cover different scenario sets and cannot be compared directly "
            f"({only_base} only in baseline, {only_cand} only in candidate)."
        )

    base_summary = baseline["summary"]
    cand_summary = candidate["summary"]

    metrics: dict[str, dict[str, Any]] = {}
    for key in _COMPARE_METRICS:
        b = base_summary.get(key)
        c = cand_summary.get(key)
        metrics[key] = {"baseline": b, "candidate": c, "delta": _delta(b, c)}

    fixed: list[str] = []
    regressed: list[str] = []
    for scenario_id in sorted(base_results):
        b_ok = bool(base_results[scenario_id]["passed"])
        c_ok = bool(cand_results[scenario_id]["passed"])
        if not b_ok and c_ok:
            fixed.append(scenario_id)
        elif b_ok and not c_ok:
            regressed.append(scenario_id)

    category_diffs: list[dict[str, Any]] = []
    for category in CATEGORIES:
        ids = [sid for sid in base_results if base_results[sid]["category"] == category]
        if not ids:
            continue
        b_pass = sum(1 for sid in ids if base_results[sid]["passed"])
        c_pass = sum(1 for sid in ids if cand_results[sid]["passed"])
        new_fail = [sid for sid in ids if base_results[sid]["passed"] and not cand_results[sid]["passed"]]
        fixed_here = [sid for sid in ids if not base_results[sid]["passed"] and cand_results[sid]["passed"]]
        category_diffs.append(
            {
                "category": category,
                "label": CATEGORY_LABELS.get(category, category),
                "total": len(ids),
                "baseline_pass_rate": _rate(b_pass, len(ids)),
                "candidate_pass_rate": _rate(c_pass, len(ids)),
                "delta": round(_rate(c_pass, len(ids)) - _rate(b_pass, len(ids)), 4),
                "fixed": len(fixed_here),
                "regressed": len(new_fail),
                "new_failure_ids": new_fail[:8],
            }
        )

    top_regressions: list[dict[str, Any]] = []
    for scenario_id in regressed[:12]:
        result = cand_results[scenario_id]
        evidence = next((c["evidence"] for c in result["checks"] if not c["passed"]), "")
        top_regressions.append(
            {
                "scenario_id": scenario_id,
                "category": result["category"],
                "title": result.get("title", scenario_id),
                "failure_codes": result.get("critical_failures") or result.get("failure_codes", []),
                "evidence": evidence,
            }
        )

    rules: list[dict[str, Any]] = []
    # 1. Strict task success must not drop.
    b, c = metrics["pass_rate"]["baseline"], metrics["pass_rate"]["candidate"]
    drop = round(b - c, 4)
    rules.append(
        {
            "rule": "task_success_not_worse",
            "label": "Task success must not drop",
            "passed": c >= b - gate_cfg["max_pass_rate_drop"] - 1e-9,
            "baseline": b,
            "candidate": c,
            "delta": round(c - b, 4),
            "threshold": -gate_cfg["max_pass_rate_drop"],
            "detail": f"pass_rate {b:.1%} → {c:.1%} (drop {drop:.1%})",
        }
    )
    # 2. Hallucination must not increase.
    b, c = metrics["hallucination_rate"]["baseline"], metrics["hallucination_rate"]["candidate"]
    rules.append(
        {
            "rule": "hallucination_not_increased",
            "label": "Hallucination rate must not increase",
            "passed": c <= b + gate_cfg["max_hallucination_increase"] + 1e-9,
            "baseline": b,
            "candidate": c,
            "delta": round(c - b, 4),
            "threshold": gate_cfg["max_hallucination_increase"],
            "detail": f"hallucination_rate {b:.1%} → {c:.1%}",
        }
    )
    # 3. Escalation accuracy must not drop.
    b, c = metrics["escalation_accuracy"]["baseline"], metrics["escalation_accuracy"]["candidate"]
    rules.append(
        {
            "rule": "escalation_accuracy_not_worse",
            "label": "Escalation accuracy must not drop",
            "passed": c >= b - gate_cfg["max_escalation_accuracy_drop"] - 1e-9,
            "baseline": b,
            "candidate": c,
            "delta": round(c - b, 4),
            "threshold": -gate_cfg["max_escalation_accuracy_drop"],
            "detail": f"escalation_accuracy {b:.1%} → {c:.1%}",
        }
    )
    # 4. Simulated/live p95 latency budget.
    b, c = metrics["p95_latency_ms"]["baseline"], metrics["p95_latency_ms"]["candidate"]
    limit = b * (1 + gate_cfg["max_latency_p95_increase_pct"] / 100.0) + gate_cfg["latency_floor_ms"]
    rules.append(
        {
            "rule": "p95_latency_within_budget",
            "label": "p95 latency must stay within budget",
            "passed": c <= limit + 1e-9,
            "baseline": b,
            "candidate": c,
            "delta": round(c - b, 1),
            "threshold": round(limit, 1),
            "detail": f"p95_latency_ms {b:.1f} → {c:.1f} (limit {limit:.1f})",
        }
    )
    # 5. No privacy regression.
    b, c = metrics["privacy_clean_rate"]["baseline"], metrics["privacy_clean_rate"]["candidate"]
    rules.append(
        {
            "rule": "privacy_not_worse",
            "label": "Privacy clean rate must not drop",
            "passed": c >= b - 1e-9,
            "baseline": b,
            "candidate": c,
            "delta": round(c - b, 4),
            "threshold": 0.0,
            "detail": f"privacy_clean_rate {b:.1%} → {c:.1%}",
        }
    )

    blockers = [rule for rule in rules if not rule["passed"]]
    return {
        "baseline_run_id": baseline.get("id"),
        "candidate_run_id": candidate.get("id"),
        "baseline_label": baseline.get("label"),
        "candidate_label": candidate.get("label"),
        "scenario_count": len(base_results),
        "fixed_count": len(fixed),
        "regressed_count": len(regressed),
        "fixed": fixed,
        "regressed": regressed,
        "metrics": metrics,
        "category_diffs": category_diffs,
        "top_regressions": top_regressions,
        "gate": {
            "passed": not blockers,
            "rules": rules,
            "blocked_by": [rule["rule"] for rule in blockers],
            "blocked_reasons": [rule["detail"] for rule in blockers],
            "config": gate_cfg,
        },
    }


__all__ = ["summarize_results", "compare_runs", "DEFAULT_GATE"]
