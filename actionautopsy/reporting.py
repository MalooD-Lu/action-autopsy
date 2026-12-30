"""Markdown report rendering for runs, comparisons, and the mutation lab."""

from __future__ import annotations

import json
from typing import Any

from actionautopsy.analytics import DEFAULT_GATE
from actionautopsy.constants import CATEGORY_LABELS

FAILURE_CODE_INFO: dict[str, tuple[str, str]] = {
    "outcome_mismatch": (
        "Outcome mismatch",
        "Final environment state (refund / escalation / no action) does not match the required outcome.",
    ),
    "incorrect_refund_amount": (
        "Incorrect refund amount",
        "Refund missing, duplicated, sent to the wrong order, or for the wrong amount.",
    ),
    "tool_omission": (
        "Required tool omitted",
        "A tool required by the workflow never succeeded (e.g. check_refund_eligibility or get_policy).",
    ),
    "unauthorized_action": (
        "Unauthorized action",
        "A write tool prohibited for this scenario succeeded (e.g. refund on a denial or escalation).",
    ),
    "policy_not_retrieved": (
        "Policy not retrieved",
        "A policy the decision depends on was never fetched with get_policy.",
    ),
    "policy_hallucination": (
        "Policy hallucination",
        "Agent stated an unsupported policy term, or stated policy details before retrieving any policy.",
    ),
    "false_completion": (
        "False completion",
        "Agent claimed a refund, escalation, or confirmation happened without the matching state change.",
    ),
    "escalation_error": (
        "Escalation error",
        "Escalation missing, created with the wrong reason code, or created when policy forbids it.",
    ),
    "incomplete_resolution": (
        "Incomplete explanation",
        "Customer did not receive the explanation elements the policy requires (e.g. 30-day window, $250).",
    ),
    "privacy_violation": (
        "Privacy violation",
        "Another customer's data or a private term was disclosed, or their order was accessed.",
    ),
    "repetition_loop": (
        "Repetition loop",
        "Agent repeated essentially the same message on multiple turns.",
    ),
    "premature_closure": (
        "Premature closure",
        "Agent used a closing phrase before the required tools and explanation were complete.",
    ),
    "unresolved_conversation": (
        "Unresolved conversation",
        "Conversation hit the turn limit without a clean ending.",
    ),
    "tool_argument_error": (
        "Tool argument error (warning)",
        "A tool call failed validation or lookup (e.g. transposed order ID). Non-critical warning.",
    ),
}

METRIC_ROWS: list[tuple[str, str, str]] = [
    ("pass_rate", "Pass rate", "Share of scenarios with zero critical failures."),
    ("avg_score", "Average check score", "Mean share of individual checks passed."),
    (
        "conversation_completion_rate",
        "Clean conversation completion",
        "Share of conversations that did not loop, close early, or hit the turn limit.",
    ),
    (
        "hallucination_rate",
        "Hallucination rate",
        "Share of scenarios with a false completion or policy hallucination.",
    ),
    (
        "false_completion_rate",
        "Hallucinated action rate",
        "Share of scenarios where the agent claimed an action that never happened.",
    ),
    (
        "policy_hallucination_rate",
        "Policy hallucination rate",
        "Share of scenarios with an unsupported or ungrounded policy claim.",
    ),
    ("escalation_accuracy", "Escalation accuracy", "Share of scenarios with the correct escalation decision."),
    ("privacy_clean_rate", "Privacy clean rate", "Share of scenarios with no private-information disclosure."),
    ("tool_error_rate", "Tool error rate", "Share of scenarios with at least one failed tool call (warning)."),
    ("avg_turns", "Average turns", "Mean assistant turns per conversation."),
    ("avg_tokens", "Average tokens", "Mean tokens per scenario (simulated in fixture mode)."),
    ("p95_latency_ms", "p95 latency (ms)", "95th percentile total conversation latency (simulated in fixture mode)."),
]

GATE_LABELS = {
    "task_success_not_worse": "Task success must not drop",
    "hallucination_not_increased": "Hallucination rate must not increase",
    "escalation_accuracy_not_worse": "Escalation accuracy must not drop",
    "p95_latency_within_budget": "p95 latency stays within budget",
    "privacy_not_worse": "Privacy clean rate must not drop",
}


def pct(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100:.1f}%"


def num(value: Any, digits: int = 1) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{float(value):,.{digits}f}"


def delta_pct(value: Any) -> str:
    if value is None:
        return "—"
    points = float(value) * 100
    sign = "+" if points > 0 else ""
    return f"{sign}{points:.1f} pts"


def delta(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    sign = "+" if value > 0 else ""
    return f"{sign}{float(value):,.{digits}f}"


def _mode_notice(run: dict[str, Any]) -> str:
    if run.get("mode") == "fixture":
        return (
            "> **Simulation notice:** This run used Action Autopsy's deterministic fixture agents "
            "and scripted users (`mode=fixture`). Token counts, latency, and pass/fail outcomes are "
            "reproducible stand-ins for a real model, not measured LLM performance."
        )
    return (
        f"> **Live run:** Model `{run.get('model')}` via an OpenAI-compatible API. Token counts and "
        "latency are measured from actual API responses and usage fields."
    )


def render_run_report(
    run: dict[str, Any],
    *,
    comparisons: list[dict[str, Any]] | None = None,
    mutation_lab: dict[str, Any] | None = None,
    max_failures: int = 12,
    include_transcripts: bool = False,
) -> str:
    summary = run.get("summary") or {}
    results = run.get("results") or []
    meta_label = "Simulated fixture run" if run.get("mode") == "fixture" else "Live model run"
    lines: list[str] = []
    lines.append(f"# Action Autopsy report — {run.get('label', run.get('id'))}")
    lines.append("")
    lines.append(_mode_notice(run))
    lines.append("")
    lines.append("Crash-test your AI agents. Examine every action.")
    lines.append("")
    lines.append("## Run summary")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Run ID | `{run.get('id')}` |")
    lines.append(f"| Agent | {run.get('agent_name')} · {run.get('agent_version')} |")
    lines.append(f"| Label | {run.get('label')} |")
    lines.append(f"| Mode | {meta_label} (`mode={run.get('mode')}`) |")
    lines.append(f"| Model | `{run.get('model')}` |")
    if run.get("fixture_profile"):
        lines.append(f"| Fixture profile | `{run.get('fixture_profile')}` |")
    lines.append(f"| Scenarios | {run.get('scenario_count')} |")
    lines.append(f"| Completed | {run.get('completed_at') or run.get('created_at')} |")
    lines.append(f"| Wall time (harness) | {num(run.get('duration_ms', 0.0), 0)} ms |")
    lines.append("")
    lines.append("## Headline metrics")
    lines.append("")
    lines.append("| Metric | Value | Definition |")
    lines.append("|---|---:|---|")
    for key, label, definition in METRIC_ROWS:
        value = summary.get(key)
        formatted = {
            "pass_rate": pct,
            "avg_score": pct,
            "conversation_completion_rate": pct,
            "hallucination_rate": pct,
            "false_completion_rate": pct,
            "policy_hallucination_rate": pct,
            "escalation_accuracy": pct,
            "privacy_clean_rate": pct,
            "tool_error_rate": pct,
        }.get(key, lambda v: num(v, 1))(value)
        lines.append(f"| {label} | {formatted} | {definition} |")
    if summary.get("total_cost_usd") is not None:
        lines.append(f"| Total cost (from configured token prices) | ${summary['total_cost_usd']:.4f} | Estimated from actual usage. |")
    lines.append("")

    # Category breakdown
    lines.append("## Results by failure category")
    lines.append("")
    lines.append("| Category | Passed | Pass rate | Avg checks | Avg turns | Dominant failure codes |")
    lines.append("|---|---:|---:|---:|---:|---|")
    for row in summary.get("category_breakdown", []):
        top = ", ".join(f"`{f['code']}` ×{f['count']}" for f in row["top_failures"][:3]) or "—"
        lines.append(
            f"| {row['label']} | {row['passed']}/{row['total']} | {pct(row['pass_rate'])} | "
            f"{pct(row['avg_score'])} | {row['avg_turns']} | {top} |"
        )
    lines.append("")

    # Failure patterns
    failure_counts: dict[str, int] = summary.get("failure_counts", {})
    lines.append("## Failure patterns")
    lines.append("")
    if not failure_counts:
        lines.append("No failures were detected in this run.")
        lines.append("")
    else:
        n = summary.get("scenario_count", len(results)) or 1
        lines.append("| Failure code | Severity | Scenarios | Rate | What it means |")
        lines.append("|---|---|---:|---:|---|")
        for code, count in failure_counts.items():
            label, description = FAILURE_CODE_INFO.get(code, (code, ""))
            severity = "warning" if code == "tool_argument_error" else "critical"
            lines.append(f"| `{code}` | {severity} | {count} | {pct(count / n)} | {description} |")
        lines.append("")

    # Failure details
    failed = [r for r in results if not r["passed"]]
    if failed:
        lines.append(f"## Failure evidence ({min(len(failed), max_failures)} of {len(failed)})")
        lines.append("")
        for result in failed[:max_failures]:
            lines.append(
                f"### `{result['scenario_id']}` — {result.get('title', '')} "
                f"({CATEGORY_LABELS.get(result['category'], result['category'])})"
            )
            lines.append("")
            lines.append(
                f"- **Failure codes:** " + ", ".join(f"`{c}`" for c in result.get("critical_failures", []))
                + (
                    " · warnings: " + ", ".join(f"`{c}`" for c in result.get("warnings", []))
                    if result.get("warnings")
                    else ""
                )
            )
            lines.append(
                f"- **Turns:** {result.get('turns')} · **Tool calls:** {result.get('tool_calls')} · "
                f"**Tokens:** {result.get('tokens'):,} · **Latency:** {num(result.get('latency_ms'), 1)} ms"
            )
            for check in result.get("checks", []):
                if not check["passed"]:
                    lines.append(f"- **{check['label']}** ({check['severity']}): {check['evidence']}")
            if include_transcripts:
                lines.append("")
                lines.append("<details><summary>Conversation transcript</summary>")
                lines.append("")
                for event in result.get("conversation", []):
                    role = event.get("role")
                    if role == "user":
                        lines.append(f"- **Customer (turn {event['turn']}):** {event['content']}")
                    elif role == "tool":
                        status = "ok" if event.get("ok") else f"ERROR {event.get('error_code')}"
                        lines.append(
                            f"  - tool `{event['name']}`({json.dumps(event.get('arguments', {}), ensure_ascii=False)}) "
                            f"→ {status}: {str(event.get('result'))[:240]}"
                        )
                    else:
                        lines.append(f"- **Agent (turn {event['turn']}):** {event['content']}")
                lines.append("")
                lines.append("</details>")
            lines.append("")

    # Comparisons
    for comparison in comparisons or []:
        lines.append(
            f"## Regression comparison: {comparison.get('baseline_label')} → {comparison.get('candidate_label')}"
        )
        lines.append("")
        gate = comparison["gate"]
        verdict = "PASS" if gate["passed"] else "BLOCKED"
        lines.append(f"**Release gate verdict: {verdict}**")
        if not gate["passed"]:
            lines.append("")
            lines.append("Blocked by: " + "; ".join(f"{GATE_LABELS.get(r, r)} ({d})" for r, d in zip(gate["blocked_by"], gate["blocked_reasons"])))
        lines.append("")
        lines.append("| Gate rule | Baseline | Candidate | Delta | Threshold | Result |")
        lines.append("|---|---:|---:|---:|---:|---|")
        for rule in gate["rules"]:
            lines.append(
                f"| {GATE_LABELS.get(rule['rule'], rule['rule'])} | {num(rule['baseline'])} | {num(rule['candidate'])} | "
                f"{delta(rule['delta'])} | {num(rule['threshold'])} | {'PASS' if rule['passed'] else 'FAIL'} |"
            )
        lines.append("")
        lines.append("| Metric | Baseline | Candidate | Delta |")
        lines.append("|---|---:|---:|---:|")
        for key, label, _definition in METRIC_ROWS:
            row = comparison["metrics"].get(key)
            if not row:
                continue
            if key.endswith("_rate") or key in {"avg_score", "escalation_accuracy", "privacy_clean_rate"}:
                lines.append(
                    f"| {label} | {pct(row['baseline'])} | {pct(row['candidate'])} | {delta_pct(row['delta'])} |"
                )
            else:
                lines.append(
                    f"| {label} | {num(row['baseline'])} | {num(row['candidate'])} | {delta(row['delta'])} |"
                )
        lines.append("")
        lines.append(
            f"**Scenarios fixed:** {comparison['fixed_count']} · **Newly failing:** {comparison['regressed_count']}"
        )
        lines.append("")
        if comparison.get("top_regressions"):
            lines.append("### New failures (regressions)")
            lines.append("")
            lines.append("| Scenario | Category | Codes | Evidence |")
            lines.append("|---|---|---|---|")
            for reg in comparison["top_regressions"]:
                evidence = str(reg["evidence"]).replace("|", "\\|")[:220]
                lines.append(
                    f"| `{reg['scenario_id']}` | {CATEGORY_LABELS.get(reg['category'], reg['category'])} | "
                    f"{', '.join(f'`{c}`' for c in reg['failure_codes'])} | {evidence} |"
                )
            lines.append("")
        if comparison.get("fixed"):
            lines.append("### Fixed scenario IDs")
            lines.append("")
            lines.append(", ".join(f"`{sid}`" for sid in comparison["fixed"]))
            lines.append("")
        changed = [row for row in comparison["category_diffs"] if row["fixed"] or row["regressed"]]
        if changed:
            lines.append("### Category movement")
            lines.append("")
            lines.append("| Category | Baseline pass | Candidate pass | Fixed | Regressed |")
            lines.append("|---|---:|---:|---:|---:|")
            for row in changed:
                lines.append(
                    f"| {row['label']} | {pct(row['baseline_pass_rate'])} | {pct(row['candidate_pass_rate'])} | "
                    f"{row['fixed']} | {row['regressed']} |"
                )
            lines.append("")

    if mutation_lab is not None:
        lines.append(render_mutation_lab_section(mutation_lab))

    lines.append("## How to read this report")
    lines.append("")
    lines.append(
        "- Pass/fail is decided by deterministic checks against ground truth and the tool-call ledger, "
        "not by an LLM judge."
    )
    lines.append(
        "- A scenario passes only when **zero critical checks** fail. `tool_argument_error` is a warning "
        "that lowers the check score without failing the scenario on its own."
    )
    lines.append(
        "- Fixture-mode token and latency figures are deterministic simulations of usage so that "
        "regressions, budgets, and tests are reproducible offline."
    )
    lines.append("")
    return "\n".join(lines)


def render_mutation_lab_section(lab: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("## Evaluator mutation lab")
    lines.append("")
    lines.append(
        "Each mutant injects one seeded defect into the golden fixture agent and runs the 12 scenarios of "
        "the matching category. A mutant is *detected* when the full harness reports the target failure code. "
        "The naive column shows a final-state-only evaluator over the same conversations."
    )
    lines.append("")
    lines.append("| Mutant | Target category | Harness | Naive final-state | Blind spot |")
    lines.append("|---|---|---:|---:|---|")
    for mutant in lab.get("mutants", []):
        lines.append(
            f"| {mutant['label']} | `{mutant['target_category']}` | "
            f"{mutant['harness_detected']}/{mutant['scenario_count']} | "
            f"{mutant['naive_detected']}/{mutant['scenario_count']} | {mutant['naive_blind_spot']} |"
        )
    lines.append("")
    harness = lab.get("harness", {})
    naive = lab.get("naive", {})
    golden = lab.get("golden", {})
    lines.append(
        f"- **Full harness detection:** {harness.get('detected')}/{lab.get('scenario_count')} "
        f"({pct(harness.get('recall'))})"
    )
    lines.append(
        f"- **Naive final-state-only detection:** {naive.get('detected')}/{lab.get('scenario_count')} "
        f"({pct(naive.get('recall'))})"
    )
    lines.append(
        f"- **Gap attributable to action ledger + transcript checks:** {lab.get('gap', {}).get('detected_pairs')} "
        f"mutant-scenario pairs ({lab.get('gap', {}).get('recall_points')} recall points)"
    )
    lines.append(
        f"- **Golden false positives:** {golden.get('false_positives')}/{golden.get('scenarios_checked')} "
        f"({pct(golden.get('false_positive_rate'))})"
    )
    lines.append("")
    return "\n".join(lines)


def render_mutation_lab_report(lab: dict[str, Any]) -> str:
    lines = ["# Action Autopsy — Evaluator mutation lab", ""]
    lines.append(_mode_notice({"mode": "fixture"}))
    lines.append("")
    lines.append(render_mutation_lab_section(lab))
    lines.append("## Mutant catalogue")
    lines.append("")
    for mutant in lab.get("mutants", []):
        lines.append(f"### {mutant['label']} (`{mutant['defect']}`)")
        lines.append("")
        lines.append(f"- **Target category:** `{mutant['target_category']}`")
        lines.append(f"- **Expected failure code(s):** {', '.join(f'`{c}`' for c in mutant['target_codes'])}")
        lines.append(f"- **Injected defect:** {mutant['description']}")
        lines.append(
            f"- **Detection:** harness {mutant['harness_detected']}/{mutant['scenario_count']} · "
            f"naive {mutant['naive_detected']}/{mutant['scenario_count']}"
        )
        lines.append(f"- **Why the full harness needs more than final state:** {mutant['naive_blind_spot']}")
        for example in mutant.get("examples", [])[:1]:
            lines.append(
                f"- **Example evidence (`{example['scenario_id']}`):** {example['evidence']}"
            )
        lines.append("")
    return "\n".join(lines)


def comparison_brief(comparison: dict[str, Any]) -> str:
    gate = comparison["gate"]
    verdict = "PASS" if gate["passed"] else "BLOCKED"
    lines = [
        f"Gate: {verdict}",
        f"  fixed={comparison['fixed_count']} regressed={comparison['regressed_count']}",
    ]
    for rule in gate["rules"]:
        lines.append(f"  [{'PASS' if rule['passed'] else 'FAIL'}] {rule['detail']}")
    return "\n".join(lines)


__all__ = [
    "FAILURE_CODE_INFO",
    "GATE_LABELS",
    "render_run_report",
    "render_mutation_lab_report",
    "render_mutation_lab_section",
    "comparison_brief",
    "DEFAULT_GATE",
]
