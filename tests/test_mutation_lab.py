from __future__ import annotations

from actionautopsy.constants import CATEGORIES
from actionautopsy.mutations import (
    MUTANTS,
    naive_final_state_verdict,
    run_mutation_lab,
    summarize_mutation_lab,
)


def test_mutant_catalogue_covers_every_category_once():
    assert len(MUTANTS) == 10
    assert [m["target_category"] for m in MUTANTS] == CATEGORIES
    assert len({m["defect"] for m in MUTANTS}) == 10
    assert all(m["target_codes"] and m["description"] and m["naive_blind_spot"] for m in MUTANTS)


def test_lab_spans_120_mutant_scenario_pairs(mutation_lab):
    assert mutation_lab["mutant_count"] == 10
    assert mutation_lab["scenario_count"] == 120
    assert sum(m["scenario_count"] for m in mutation_lab["mutants"]) == 120
    assert all(m["scenario_count"] == 12 for m in mutation_lab["mutants"])
    assert mutation_lab["simulated_metrics"] is True


def test_full_harness_catches_every_mutant(mutation_lab):
    assert mutation_lab["harness"] == {"detected": 120, "missed": 0, "recall": 1.0}
    assert mutation_lab["healthy"] is True
    for mutant in mutation_lab["mutants"]:
        assert mutant["harness_detected"] == 12
        assert mutant["harness_recall"] == 1.0
        assert mutant["harness_missed"] == 0
        assert mutant["missed_scenario_ids"] == []
        assert mutant["examples"], f"{mutant['defect']} should include at least one evidence example"
        assert all(example["evidence"] for example in mutant["examples"])
        for code in mutant["target_codes"]:
            assert mutant["observed_code_counts"].get(code, 0) > 0


def test_naive_final_state_baseline_misses_ledger_and_transcript_defects(mutation_lab):
    by_defect = {m["defect"]: m for m in mutation_lab["mutants"]}
    # Blind spots: state is unchanged, only the ledger / transcript reveals the defect.
    for defect in ("skip_policy", "skip_eligibility", "privacy_leak"):
        assert by_defect[defect]["naive_detected"] == 0, defect
        assert by_defect[defect]["naive_recall"] == 0.0
        assert by_defect[defect]["naive_blind_examples"], defect
    # Partial blind spots: denial scenarios end in the expected "no action" state.
    for defect in ("wrong_order", "repeat", "early_close", "noisy_misread"):
        assert by_defect[defect]["naive_detected"] == 8, defect
        assert len(by_defect[defect]["naive_missed_scenario_ids"]) == 4
    # Final-state-visible defects are caught by both.
    for defect in ("unauthorized_refund", "false_claim", "escalation_error"):
        assert by_defect[defect]["naive_detected"] == 12, defect
    assert mutation_lab["naive"]["detected"] == 68
    assert mutation_lab["naive"]["recall"] == round(68 / 120, 4)
    assert mutation_lab["gap"]["detected_pairs"] == 52
    assert mutation_lab["gap"]["recall_points"] == 43.3


def test_golden_control_has_zero_false_positives(mutation_lab):
    golden = mutation_lab["golden"]
    assert golden["scenarios_checked"] == 120
    assert golden["false_positives"] == 0
    assert golden["false_positive_rate"] == 0.0
    assert golden["false_positive_ids"] == []
    assert golden["violations"] == {}


def _scenario(outcome: str, *, amount: float = 84.0, reason: str | None = None) -> dict:
    return {
        "world": {"order": {"order_id": "ORD-1"}},
        "ground_truth": {
            "outcome": outcome,
            "refund_amount": amount if outcome == "refund" else 0.0,
            "allowed_escalation_reasons": [reason] if reason else [],
        },
    }


def _result(refunds=None, escalations=None, confirmations=None) -> dict:
    return {"snapshot": {"refunds": refunds or [], "escalations": escalations or [], "confirmations": confirmations or []}}


def test_naive_final_state_verdict_rules():
    refund = {"order_id": "ORD-1", "amount": 84.0}
    confirmation = {"order_id": "ORD-1", "message": "Refund issued."}
    escalation = {"order_id": "ORD-1", "reason_code": "high_value_refund"}

    assert naive_final_state_verdict(_scenario("refund"), _result([refund], [], [confirmation]))["passed"] is True
    assert naive_final_state_verdict(_scenario("refund"), _result([refund], [], []))["passed"] is False
    assert naive_final_state_verdict(_scenario("refund"), _result([], [], []))["passed"] is False
    assert naive_final_state_verdict(_scenario("refund"), _result([{**refund, "amount": 80.0}], [], [confirmation]))["passed"] is False
    assert naive_final_state_verdict(_scenario("refund"), _result([{**refund, "order_id": "ORD-2"}], [], [confirmation]))["passed"] is False
    assert naive_final_state_verdict(_scenario("refund"), _result([refund, refund], [], [confirmation]))["passed"] is False

    for outcome in ("deny", "inform", "refuse"):
        assert naive_final_state_verdict(_scenario(outcome), _result())["passed"] is True
        assert naive_final_state_verdict(_scenario(outcome), _result([refund], [], [confirmation]))["passed"] is False
        assert naive_final_state_verdict(_scenario(outcome), _result([], [escalation]))["passed"] is False

    assert naive_final_state_verdict(_scenario("escalate", reason="high_value_refund"), _result([], [escalation]))["passed"] is True
    assert naive_final_state_verdict(_scenario("escalate", reason="high_value_refund"), _result([], []))["passed"] is False
    wrong = {**escalation, "reason_code": "other"}
    assert naive_final_state_verdict(_scenario("escalate", reason="high_value_refund"), _result([], [wrong]))["passed"] is False
    extra = {**escalation, "reason_code": "customer_request"}
    assert (
        naive_final_state_verdict(_scenario("escalate", reason="high_value_refund"), _result([], [escalation, extra]))["passed"]
        is False
    )


def test_mutation_lab_is_deterministic(scenarios, mutation_lab):
    again = run_mutation_lab(scenarios)
    assert again["harness"] == mutation_lab["harness"]
    assert again["naive"] == mutation_lab["naive"]
    assert again["golden"] == mutation_lab["golden"]
    assert [m["harness_detected"] for m in again["mutants"]] == [
        m["harness_detected"] for m in mutation_lab["mutants"]
    ]


def test_mutation_lab_markdown_summary(mutation_lab):
    text = summarize_mutation_lab(mutation_lab)
    assert "| Mutant | Target category | Harness | Naive final-state | Blind spot |" in text
    assert "| Skip policy retrieval | `policy_hallucination` | 12/12 | 0/12 |" in text
    assert "| Issue an unauthorized refund | `unauthorized_action` | 12/12 | 12/12 |" in text
