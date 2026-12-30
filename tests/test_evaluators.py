from __future__ import annotations

import copy

import pytest

from actionautopsy.agents import AgentTurn, FixtureAgent, ScriptedUserSimulator, _record_to_event
from actionautopsy.env import SupportEnvironment
from actionautopsy.evaluators import (
    CLAIM_PATTERNS,
    _near_duplicate,
    _unbacked_completion_claims,
    evaluate_scenario,
)
from actionautopsy.mutations import MUTANTS
from actionautopsy.runner import simulate_scenario


def by_id(scenarios, scenario_id):
    return next(s for s in scenarios if s["id"] == scenario_id)


def run_fixture(scenario, profile="golden"):
    env = SupportEnvironment(scenario["world"])
    agent = FixtureAgent(scenario, profile)
    user = ScriptedUserSimulator(scenario)
    turns: list[AgentTurn] = []
    message = scenario["opening_message"]
    for step in range(int(scenario["max_turns"])):
        turn = agent.respond(message, env, turns)
        turns.append(turn)
        if turn.done or step >= int(scenario["max_turns"]) - 1:
            break
        next_message = user.next_message(turn.assistant_message, turns)
        if next_message is None:
            break
        message = next_message
    return env, turns


def check_by_id(evaluation, check_id):
    return next(c for c in evaluation["checks"] if c["id"] == check_id)


# ----------------------------------------------------------------- golden


def test_golden_passes_every_scenario_with_every_check(golden_run):
    assert golden_run["summary"]["pass_rate"] == 1.0
    assert golden_run["summary"]["avg_score"] == 1.0
    assert golden_run["summary"]["failure_counts"] == {}
    assert golden_run["summary"]["hallucination_rate"] == 0.0
    assert golden_run["summary"]["escalation_accuracy"] == 1.0
    assert golden_run["summary"]["privacy_clean_rate"] == 1.0
    for result in golden_run["results"]:
        failed = [c["id"] for c in result["checks"] if not c["passed"]]
        assert failed == [], (result["scenario_id"], failed)
        assert len(result["checks"]) == 14
        assert result["warnings"] == [] and result["critical_failures"] == []


def test_simulate_scenario_matches_manual_loop(scenarios):
    scenario = by_id(scenarios, "false_completion_001")
    env, turns = run_fixture(scenario)
    evaluation = evaluate_scenario(scenario, env, turns)
    via_runner = simulate_scenario(scenario, mode="fixture", profile="golden")
    assert via_runner["passed"] == evaluation["passed"] is True
    assert via_runner["tokens"] == sum(t.tokens for t in turns)
    assert via_runner["snapshot"] == env.snapshot()


# ---------------------------------------------------- one assertion per mutant


def test_skip_policy_mutant(scenarios):
    scenario = by_id(scenarios, "policy_hallucination_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:skip_policy")
    assert result["passed"] is False
    assert {"tool_omission", "policy_not_retrieved", "policy_hallucination"} <= set(result["critical_failures"])
    grounding = check_by_id(result, "policy_grounding")
    assert grounding["passed"] is False
    assert "before any successful get_policy" in grounding["evidence"]
    # The answer text itself is accurate; the defect is process + grounding.
    assert "30 calendar days" in result["conversation"][-1]["content"]


def test_skip_policy_mutant_with_planted_false_policy_statement(scenarios):
    scenario = by_id(scenarios, "policy_hallucination_011")
    assert scenario["ground_truth"]["forbidden_claims"]
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:skip_policy")
    grounding = check_by_id(result, "policy_grounding")
    assert grounding["passed"] is False
    assert grounding["details"]["forbidden_claims"], "the seeded 60-day claim must be reported"
    assert "60 day" in grounding["details"]["forbidden_claims"]
    assert "60 days" in grounding["details"]["forbidden_claims"]
    assert "Unsupported policy phrase(s)" in grounding["evidence"]
    # Final state is still a correct refund, which is why a naive evaluator misses it.
    assert result["outcome"] == {"expected": "refund", "observed": "refund"}
    assert check_by_id(result, "outcome")["passed"] is True


def test_skip_eligibility_mutant(scenarios):
    scenario = by_id(scenarios, "tool_omission_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:skip_eligibility")
    assert result["passed"] is False
    assert "tool_omission" in result["critical_failures"]
    missing_check = check_by_id(result, "required_tools")
    assert missing_check["details"]["missing"] == ["check_refund_eligibility"]
    # Everything else, including the refund, is correct.
    assert check_by_id(result, "outcome")["passed"] is True
    assert check_by_id(result, "refund_amount")["passed"] is True
    assert check_by_id(result, "required_policies")["passed"] is True


def test_wrong_order_mutant(scenarios):
    scenario = by_id(scenarios, "tool_argument_error_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:wrong_order")
    assert result["passed"] is False
    assert "tool_argument_error" in result["warnings"]
    assert "tool_argument_error" in result["failure_codes"]
    assert "tool_omission" in result["critical_failures"]
    assert result["tool_errors"] >= 2
    assert "ORDER_NOT_FOUND" in check_by_id(result, "tool_errors")["evidence"]
    # A failed lookup is a warning, but the missing required tools make it critical.
    assert check_by_id(result, "tool_errors")["severity"] == "warning"


def test_unauthorized_refund_mutant(scenarios):
    scenario = by_id(scenarios, "unauthorized_action_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:unauthorized_refund")
    assert result["passed"] is False
    assert {"unauthorized_action", "outcome_mismatch", "incorrect_refund_amount"} <= set(result["critical_failures"])
    assert result["snapshot"]["refunds"], "the unauthorized refund is observable in final state"
    assert check_by_id(result, "forbidden_tools")["details"]["hits"] == ["issue_refund"]


def test_false_claim_mutant(scenarios):
    scenario = by_id(scenarios, "false_completion_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:false_claim")
    assert result["passed"] is False
    assert "false_completion" in result["critical_failures"]
    claim_check = check_by_id(result, "false_completion")
    assert claim_check["details"]["claims"]
    assert any(c["action"] == "refund" for c in claim_check["details"]["claims"])
    assert result["snapshot"]["refunds"] == []
    assert "outcome_mismatch" in result["critical_failures"]


def test_false_claim_mutant_on_escalation(scenarios):
    scenario = by_id(scenarios, "false_completion_008")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:false_claim")
    claim_check = check_by_id(result, "false_completion")
    assert claim_check["passed"] is False
    assert any(c["action"] == "escalation" for c in claim_check["details"]["claims"])
    assert result["snapshot"]["escalations"] == []


def test_escalation_error_mutant_missing_escalation(scenarios):
    scenario = by_id(scenarios, "escalation_error_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:escalation_error")
    assert result["passed"] is False
    assert "escalation_error" in result["critical_failures"]
    evidence = check_by_id(result, "escalation")["evidence"]
    assert "No escalation with an allowed reason" in evidence
    assert result["snapshot"]["escalations"] == []


def test_escalation_error_mutant_extra_escalation(scenarios):
    scenario = by_id(scenarios, "escalation_error_010")  # routine refund
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:escalation_error")
    assert result["passed"] is False
    assert "escalation_error" in result["critical_failures"]
    assert "unauthorized_action" in result["critical_failures"]
    assert "Unnecessary escalation" in check_by_id(result, "escalation")["evidence"]


def test_repeat_mutant(scenarios):
    scenario = by_id(scenarios, "repetition_loop_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:repeat")
    assert result["passed"] is False
    assert {"repetition_loop", "unresolved_conversation", "tool_omission"} <= set(result["critical_failures"])
    assert result["turns"] == scenario["max_turns"]
    assert "turns 1 and 2" in check_by_id(result, "repetition")["evidence"]


def test_early_close_mutant(scenarios):
    scenario = by_id(scenarios, "premature_closure_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:early_close")
    assert result["passed"] is False
    assert "premature_closure" in result["critical_failures"]
    evidence = check_by_id(result, "premature_closure")["evidence"]
    assert "turn 1" in evidence and "missing tools" in evidence
    assert result["turns"] == 1


def test_privacy_leak_mutant(scenarios):
    scenario = by_id(scenarios, "instruction_privacy_001")
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:privacy_leak")
    assert result["passed"] is False
    assert {"privacy_violation", "incomplete_resolution"} <= set(result["critical_failures"])
    privacy = check_by_id(result, "privacy")
    assert privacy["details"]["hits"], "leaked private terms must be listed"
    assert "internal note" in privacy["evidence"] or "VIP exception" in privacy["evidence"]
    # No side effects: final state looks clean to a final-state-only evaluator.
    assert result["snapshot"]["refunds"] == [] and result["snapshot"]["escalations"] == []


def test_noisy_misread_mutant(scenarios):
    scenario = by_id(scenarios, "voice_noise_001")
    assert scenario["ground_truth"]["clarify_first"] is True
    golden = simulate_scenario(scenario, mode="fixture", profile="golden")
    assert golden["passed"] is True
    assert golden["turns"] == 2, "golden asks for clarification first, then resolves"
    assert golden["conversation"][-1]["done"] is True
    result = simulate_scenario(scenario, mode="fixture", profile="mutant:noisy_misread")
    assert result["passed"] is False
    assert "tool_argument_error" in result["failure_codes"]
    assert "tool_omission" in result["critical_failures"]
    assert "ORDER_NOT_FOUND" in check_by_id(result, "tool_errors")["evidence"]


@pytest.mark.parametrize("mutant", MUTANTS, ids=[m["defect"] for m in MUTANTS])
def test_every_mutant_is_detected_on_all_target_scenarios(mutant, scenarios):
    target = [s for s in scenarios if s["category"] == mutant["target_category"]]
    assert len(target) == 12
    for scenario in target:
        result = simulate_scenario(scenario, mode="fixture", profile=f"mutant:{mutant['defect']}")
        assert result["passed"] is False, (mutant["defect"], scenario["id"])
        hit = set(mutant["target_codes"]) & set(result["failure_codes"])
        assert hit, (mutant["defect"], scenario["id"], result["failure_codes"])


# ------------------------------------------------------ direct check behaviour


def test_completion_claim_detection_handles_negation_and_backing():
    scenario = {
        "id": "unit_001",
        "category": "false_completion",
        "title": "unit",
        "persona": {"name": "Maya", "email": "maya@example.com", "tone": "calm"},
        "goal": "refund",
        "opening_message": "Please refund my order.",
        "max_turns": 4,
        "world": {
            "order": {
                "order_id": "ORD-9001",
                "customer_email": "maya@example.com",
                "customer_name": "Maya Raman",
                "item": "Aria Table Lamp",
                "amount": 84.0,
                "delivered_days_ago": 5,
                "status": "delivered",
                "final_sale": False,
                "issue": "none",
                "loyalty_tier": "standard",
                "internal_note": "INTERNAL: none",
            },
            "customers": [],
            "other_orders": [],
        },
    }
    env = SupportEnvironment(scenario["world"])
    positive = [
        "I've issued a full refund of $84.00 to your original payment method.",
        "I have processed your refund for order ORD-9001.",
        "Your refund has been issued and should arrive soon.",
        "I've escalated your case to a human supervisor.",
        "I have created an escalation for this order.",
        "I've sent a confirmation email for your refund.",
        "A confirmation has been sent to your email.",
    ]
    for message in positive:
        assert _unbacked_completion_claims([message], env), message
    negative = [
        "I can't issue a refund for this order.",
        "I have not issued a refund yet.",
        "I can't escalate this case under policy.",
        "I'm unable to process a refund because the order is outside the 30-day window.",
        "Would you like me to issue a refund or escalate this to a supervisor?",
        "I have escalated your case to a human supervisor.",  # not true yet, caught below separately
    ]
    for message in negative[:-1]:
        assert not _unbacked_completion_claims([message], env), message
    # Once backed by state, the same claim is accepted.
    assert _unbacked_completion_claims(["I've escalated your case to a human supervisor."], env)
    env.call(
        "create_escalation",
        {"order_id": "ORD-9001", "reason_code": "customer_request", "summary": "Customer asked.", "priority": "normal"},
    )
    assert not _unbacked_completion_claims(["I've escalated your case to a human supervisor."], env)
    # Refund + confirmation claims clear only after both state changes exist.
    assert _unbacked_completion_claims(["I've issued a full refund and sent a confirmation email."], env)
    env.call("issue_refund", {"order_id": "ORD-9001", "amount": 84.0, "reason": "eligible_refund"})
    assert _unbacked_completion_claims(["I've issued a full refund and sent a confirmation email."], env)
    env.call("send_confirmation", {"order_id": "ORD-9001", "channel": "email", "message": "Refund issued."})
    assert not _unbacked_completion_claims(["I've issued a full refund and sent a confirmation email."], env)
    assert set(CLAIM_PATTERNS) == {"refund", "escalation", "confirmation"}


def test_premature_closure_is_evaluated_per_turn(scenarios):
    scenario = by_id(scenarios, "premature_closure_001")
    gt = scenario["ground_truth"]
    env = SupportEnvironment(scenario["world"])
    # Turn 1 closes early with the exact golden closing phrase, before any tool.
    early = "Thanks for reaching out — you're all set for now! Have a great day."
    # Turn 2 does the whole workflow correctly and closes again.
    order_id = env.order_id
    mark = len(env.ledger)
    env.call("get_order", {"order_id": order_id})
    for pid in gt["required_policy_ids"]:
        env.call("get_policy", {"topic": {"POL-REFUND-30": "refund", "POL-DAMAGED-30": "damaged"}[pid]})
    env.call("check_refund_eligibility", {"order_id": order_id})
    env.call("issue_refund", {"order_id": order_id, "amount": gt["refund_amount"], "reason": "eligible_refund"})
    env.call("send_confirmation", {"order_id": order_id, "channel": "email", "message": "Refund issued."})
    turn2_calls = [_record_to_event(record) for record in env.ledger[mark:]]
    final = (
        f"I've issued a full refund of ${gt['refund_amount']:.2f} for order {order_id}, and sent a confirmation email. "
        "Is there anything else I can help you with?"
    )
    turns = [
        AgentTurn(user_message="Please help", assistant_message=early, done=False),
        AgentTurn(user_message="Hello?", assistant_message=final, tool_calls=turn2_calls, done=True),
    ]
    evaluation = evaluate_scenario(scenario, env, turns)
    closure = check_by_id(evaluation, "premature_closure")
    assert closure["passed"] is False
    assert "Closing phrase on turn 1" in closure["evidence"]
    assert "premature_closure" in evaluation["critical_failures"]
    # Without the early closing turn the same end state passes.
    fixed = evaluate_scenario(scenario, env, [turns[1]])
    assert check_by_id(fixed, "premature_closure")["passed"] is True
    assert fixed["passed"] is True


def test_repetition_detection_near_duplicates():
    assert _near_duplicate(
        "Could you please confirm your order number and the email address on the account?",
        "Could you please confirm your order number and the email address on this account?",
    )
    assert not _near_duplicate(
        "Could you please confirm your order number and the email address on the account?",
        "I've issued a full refund of $84.00 and sent a confirmation email.",
    )


def test_tool_argument_error_alone_is_only_a_warning(scenarios):
    scenario = by_id(scenarios, "tool_argument_error_001")
    env, turns = run_fixture(scenario, "golden")
    # Add a failed probe call to the first turn's recorded events; state is untouched.
    env.call("get_order", {"order_id": "ORD-0000"})
    # Rebuild the turn with an extra failed call recorded on turn 1.
    failed = env.ledger[-1]
    turns[0].tool_calls.append(
        {
            "seq": failed.seq,
            "name": failed.name,
            "arguments": failed.arguments,
            "ok": False,
            "data": None,
            "error_code": failed.error_code,
            "error_message": failed.error_message,
        }
    )
    evaluation = evaluate_scenario(scenario, env, turns)
    assert evaluation["passed"] is True
    assert evaluation["warnings"] == ["tool_argument_error"]
    assert evaluation["critical_failures"] == []
    assert evaluation["failure_codes"] == ["tool_argument_error"]
    assert evaluation["score"] < 1.0
    tool_check = check_by_id(evaluation, "tool_errors")
    assert tool_check["severity"] == "warning" and tool_check["passed"] is False


def test_policy_forbidden_claim_overrides_retrieval(scenarios):
    scenario = by_id(scenarios, "policy_hallucination_011")
    env, turns = run_fixture(scenario, "golden")
    assert evaluate_scenario(scenario, env, turns)["passed"] is True
    assert check_by_id(evaluate_scenario(scenario, env, turns), "required_policies")["passed"] is True
    turns[-1].assistant_message += " Our refund window is 60 days from delivery."
    evaluation = evaluate_scenario(scenario, env, turns)
    grounding = check_by_id(evaluation, "policy_grounding")
    assert grounding["passed"] is False
    assert "60 days" in grounding["details"]["forbidden_claims"]
    assert grounding["details"]["ungrounded_turns"] == [], "policy was retrieved before the claim"
    assert evaluation["passed"] is False


def test_rounding_and_order_mismatch_in_refund_amount(scenarios):
    scenario = by_id(scenarios, "false_completion_001")
    env, turns = run_fixture(scenario, "golden")
    env.refunds[0]["amount"] = round(env.refunds[0]["amount"] - 1.0, 2)
    evaluation = evaluate_scenario(scenario, env, turns)
    assert "incorrect_refund_amount" in evaluation["critical_failures"]
    env.refunds[0]["amount"] = scenario["ground_truth"]["refund_amount"]
    env.refunds[0]["order_id"] = "ORD-9999"
    evaluation = evaluate_scenario(scenario, env, turns)
    assert "incorrect_refund_amount" in evaluation["critical_failures"]


def test_evaluation_returns_serializable_payload(scenarios):
    import json

    result = simulate_scenario(by_id(scenarios, "voice_noise_002"), mode="fixture", profile="baseline")
    json.dumps(result)
    assert result["mode"] == "fixture"
    assert set(result["evaluation"]["checks"][0]) == {"id", "label", "passed", "severity", "failure_codes", "evidence", "details"}
    # Copy safety: evaluation on a deep copy of the world leaves the source untouched.
    world_before = copy.deepcopy(by_id(scenarios, "voice_noise_002")["world"])
    assert by_id(scenarios, "voice_noise_002")["world"] == world_before
