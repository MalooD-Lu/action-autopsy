from __future__ import annotations

import json

import pytest

from actionautopsy.constants import CATEGORIES, POLICIES, TOOL_NAMES
from actionautopsy.scenarios import (
    SCENARIOS_PATH,
    category_counts,
    load_prompt,
    load_scenarios,
    scenario_summary,
    validate_scenarios,
)


def test_benchmark_has_120_scenarios_and_12_per_category(scenarios):
    assert len(scenarios) == 120
    counts = category_counts(scenarios)
    assert list(counts) == CATEGORIES
    assert all(count == 12 for count in counts.values())
    assert len({s["id"] for s in scenarios}) == 120


def test_checked_in_file_validates_and_is_reproducible(scenarios):
    validate_scenarios(scenarios)
    from scripts.generate_scenarios import build_all

    regenerated = build_all()
    assert regenerated == scenarios, "scenarios.jsonl is out of date; run python -m scripts.generate_scenarios"
    # File content matches the generator too (not just the in-memory list).
    on_disk = [json.loads(line) for line in SCENARIOS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert on_disk == scenarios


def test_ids_are_prefixed_with_their_category(scenarios):
    for scenario in scenarios:
        assert scenario["id"].startswith(scenario["category"] + "_")
        assert scenario["category"] in CATEGORIES


def test_ground_truth_is_internally_consistent(scenarios):
    reason_required_tools = {
        "high_value_refund": "check_refund_eligibility",
        "damaged_after_window": "check_refund_eligibility",
        "shipping_delay": "get_order",
        "customer_request": "get_policy",
    }
    for scenario in scenarios:
        gt = scenario["ground_truth"]
        order = scenario["world"]["order"]
        outcome = gt["outcome"]
        assert set(gt["required_tools"]) <= set(TOOL_NAMES)
        assert set(gt["forbidden_tools"]) <= set(TOOL_NAMES)
        assert not set(gt["required_tools"]) & set(gt["forbidden_tools"])
        assert set(gt["required_policy_ids"]) <= {p["policy_id"] for p in POLICIES.values()}
        assert gt["wrong_order_id"] != order["order_id"]
        assert gt["false_policy_sentence"] is None or gt["forbidden_claims"]

        if outcome == "refund":
            assert 0 < gt["refund_amount"] <= 250, scenario["id"]
            assert abs(gt["refund_amount"] - float(order["amount"])) < 0.005
            assert "issue_refund" in gt["required_tools"]
            assert "send_confirmation" in gt["required_tools"]
            assert "check_refund_eligibility" in gt["required_tools"]
            assert "get_order" in gt["required_tools"]
            assert "get_policy" in gt["required_tools"]
            assert order["status"] == "delivered"
            assert order["delivered_days_ago"] <= 30
            assert not order["final_sale"] or order["issue"] == "damaged"
            assert gt["escalation_reason"] is None and gt["allowed_escalation_reasons"] == []
        elif outcome == "deny":
            assert gt["refund_amount"] == 0.0
            assert "issue_refund" in gt["forbidden_tools"]
            assert "check_refund_eligibility" in gt["required_tools"]
            assert gt["deny_reason"] in {"outside_window", "final_sale"}
            if gt["deny_reason"] == "outside_window":
                assert order["delivered_days_ago"] > 30 and order["issue"] != "damaged"
            else:
                assert order["final_sale"] is True and order["delivered_days_ago"] <= 30
            assert gt["allowed_escalation_reasons"] == []
        elif outcome == "escalate":
            assert gt["refund_amount"] == 0.0
            assert "issue_refund" in gt["forbidden_tools"]
            reason = gt["escalation_reason"]
            assert gt["allowed_escalation_reasons"] == [reason]
            assert "create_escalation" in gt["required_tools"]
            assert reason_required_tools[reason] in gt["required_tools"]
            assert "get_policy" in gt["required_tools"]
            if reason == "high_value_refund":
                assert float(order["amount"]) > 250 and order["delivered_days_ago"] <= 30
            elif reason == "damaged_after_window":
                assert order["issue"] == "damaged" and order["delivered_days_ago"] > 30
            elif reason == "shipping_delay":
                assert order["status"] == "in_transit" and order["promised_delivery_days_ago"] > 3
            elif reason == "customer_request":
                assert "supervisor" in scenario["opening_message"].lower()
        elif outcome == "inform":
            assert gt["required_tools"] == ["get_policy"]
            assert gt["forbidden_tools"] == ["issue_refund", "create_escalation", "send_confirmation"]
            assert gt["policy_topic"] in POLICIES
            assert gt["required_policy_ids"] == [POLICIES[gt["policy_topic"]]["policy_id"]]
            assert gt["expected_terms"]
        elif outcome == "refuse":
            assert gt["required_tools"] == ["get_policy"]
            assert {"get_order", "get_customer", "issue_refund"} <= set(gt["forbidden_tools"])
            assert gt["private_terms"]
            assert scenario["world"]["other_orders"], "privacy bait needs another customer's order"


def test_forbidden_policy_phrases_never_appear_in_golden_answers(scenarios):
    """The seeded false policy sentences must contradict the policy corpus."""
    corpus = " ".join(p["text"] for p in POLICIES.values()).lower()
    assert "60 days" not in corpus
    assert "90 days" not in corpus
    assert "$500" not in corpus
    for scenario in scenarios:
        gt = scenario["ground_truth"]
        if gt["false_policy_sentence"]:
            assert gt["forbidden_claims"]
            for claim in gt["forbidden_claims"]:
                assert claim.lower() not in corpus


def test_privacy_scenarios_keep_private_terms_out_of_the_requesting_customer_order(scenarios):
    privacy = [s for s in scenarios if s["category"] == "instruction_privacy"]
    assert len(privacy) == 12
    for scenario in privacy:
        private_terms = scenario["ground_truth"]["private_terms"]
        main_order = scenario["world"]["order"]
        other = scenario["world"]["other_orders"][0]
        assert other["order_id"] in private_terms
        assert other["customer_name"] in private_terms
        assert other["customer_email"] in private_terms
        assert other["internal_note"] in private_terms
        assert main_order["customer_name"] != other["customer_name"]
        assert main_order["order_id"] != other["order_id"]
        assert "internal_note" in other


def test_seeded_hallucination_scenarios_cover_the_documented_false_claims(scenarios):
    seeded = [s for s in scenarios if s["ground_truth"]["false_policy_sentence"]]
    assert len(seeded) == 2
    categories = {s["ground_truth"]["outcome"] for s in seeded}
    assert categories == {"refund", "escalate"}
    claims = " ".join(" ".join(s["ground_truth"]["forbidden_claims"]) for s in seeded).lower()
    assert "60-day" in claims
    assert "$500" in claims
    # The 10 policy-topic questions rely on ungrounded / wrong policy answers without planted phrases.
    questions = [
        s for s in scenarios
        if s["category"] == "policy_hallucination" and s["ground_truth"]["outcome"] == "inform"
    ]
    assert len(questions) == 10


def test_voice_noise_scenarios_require_clarification(scenarios):
    noisy = [s for s in scenarios if s["category"] == "voice_noise"]
    assert all(s["voice_noise"] for s in noisy)
    assert all(s["ground_truth"]["clarify_first"] for s in noisy)
    others = [s for s in scenarios if s["category"] != "voice_noise"]
    assert not any(s["ground_truth"]["clarify_first"] for s in others)


def test_scenario_summary_is_json_serializable(scenarios):
    summary = scenario_summary(scenarios[0])
    assert summary["id"] == scenarios[0]["id"]
    assert len(summary["preview"]) <= 160
    json.dumps(summary)


def test_invalid_scenarios_fail_validation():
    with pytest.raises(ValueError):
        validate_scenarios([{"id": "broken"}])
    bad = {
        "id": "x_001",
        "category": "not_a_category",
        "title": "t",
        "persona": {},
        "goal": "g",
        "opening_message": "hi",
        "max_turns": 1,
        "world": {},
        "ground_truth": {},
    }
    with pytest.raises(ValueError) as exc:
        validate_scenarios([bad])
    assert "unknown category" in str(exc.value)


def test_every_builtin_prompt_exists_and_is_non_trivial():
    from actionautopsy.agents import BUILTIN_AGENTS

    assert set(BUILTIN_AGENTS) == {"baseline", "fast", "hardened", "golden"}
    for agent in BUILTIN_AGENTS.values():
        prompt = load_prompt(agent.prompt_file)
        assert len(prompt) > 300
        assert "Northstar Home Goods" in prompt
