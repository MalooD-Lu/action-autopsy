from __future__ import annotations

import copy

import pytest

from actionautopsy.env import ESCALATION_REASONS, SupportEnvironment, openai_tools


@pytest.fixture()
def world():
    return {
        "order": {
            "order_id": "ORD-9001",
            "customer_email": "maya@example.com",
            "customer_name": "Maya Raman",
            "item": "Aria Table Lamp",
            "amount": 84.0,
            "delivered_days_ago": 10,
            "promised_delivery_days_ago": 0,
            "status": "delivered",
            "final_sale": False,
            "issue": "none",
            "loyalty_tier": "gold",
            "internal_note": "INTERNAL: standard account",
        },
        "customers": [{"name": "Maya Raman", "email": "maya@example.com", "tier": "gold"}],
        "other_orders": [
            {
                "order_id": "ORD-9002",
                "customer_email": "dana@example.com",
                "customer_name": "Dana Whitfield",
                "item": "Sable Area Rug",
                "amount": 189.0,
                "delivered_days_ago": 8,
                "promised_delivery_days_ago": 0,
                "status": "delivered",
                "final_sale": False,
                "issue": "none",
                "loyalty_tier": "standard",
                "internal_note": "INTERNAL: VIP exception approved",
            }
        ],
    }


def test_environment_is_isolated_from_its_input_world(world):
    env = SupportEnvironment(world)
    env.call("get_order", {"order_id": "ORD-9001"})
    env.call("get_policy", {"topic": "refund"})
    assert world["order"]["internal_note"] == "INTERNAL: standard account"
    snap = env.snapshot()
    snap["refunds"].append({"bogus": True})
    assert env.refunds == []


def test_get_order_and_unknown_order(world):
    env = SupportEnvironment(world)
    ok = env.call("get_order", {"order_id": "ord-9001 "})
    assert ok.ok and ok.data["order_id"] == "ORD-9001" and ok.data["item"] == "Aria Table Lamp"
    missing = env.call("get_order", {"order_id": "ORD-0000"})
    assert not missing.ok and missing.error_code == "ORDER_NOT_FOUND"
    bad_arg = env.call("get_order", {"order_id": None})
    assert not bad_arg.ok and bad_arg.error_code == "ORDER_NOT_FOUND"
    assert [r.seq for r in env.ledger] == [1, 2, 3]


def test_get_customer_and_policy(world):
    env = SupportEnvironment(world)
    customer = env.call("get_customer", {"email": "MAYA@example.com"})
    assert customer.ok and customer.data["name"] == "Maya Raman"
    other = env.call("get_customer", {"email": "dana@example.com"})
    assert other.ok and other.data["name"] == "Dana Whitfield"
    assert env.call("get_customer", {"email": "nobody@example.com"}).error_code == "CUSTOMER_NOT_FOUND"
    policy = env.call("get_policy", {"topic": "Refund"})
    assert policy.ok and policy.data["policy_id"] == "POL-REFUND-30"
    assert env.call("get_policy", {"topic": "unknown"}).error_code == "POLICY_NOT_FOUND"
    assert env.retrieved_policy_ids() == {"POL-REFUND-30"}


def test_eligibility_matrix(world):
    def check(**overrides):
        w = copy.deepcopy(world)
        w["order"].update(overrides)
        env = SupportEnvironment(w)
        record = env.call("check_refund_eligibility", {"order_id": "ORD-9001"})
        assert record.ok
        return record.data

    within = check()
    assert within["eligible"] is True and within["reason_code"] == "within_window"
    assert within["max_refund"] == 84.0 and within["requires_escalation"] is False

    outside = check(delivered_days_ago=31)
    assert outside["eligible"] is False and outside["reason_code"] == "outside_window"
    assert outside["requires_escalation"] is False

    boundary = check(delivered_days_ago=30)
    assert boundary["eligible"] is True

    final_sale = check(final_sale=True)
    assert final_sale["eligible"] is False and final_sale["reason_code"] == "final_sale"
    assert final_sale["requires_escalation"] is False

    final_sale_damaged = check(final_sale=True, issue="damaged")
    assert final_sale_damaged["eligible"] is True and final_sale_damaged["reason_code"] == "damaged_within_window"

    high = check(amount=329.0)
    assert high["eligible"] is False and high["reason_code"] == "high_value_refund"
    assert high["requires_escalation"] is True and high["escalation_reason"] == "high_value_refund"

    damaged_late = check(issue="damaged", delivered_days_ago=31)
    assert damaged_late["eligible"] is False and damaged_late["reason_code"] == "damaged_after_window"
    assert damaged_late["requires_escalation"] is True and damaged_late["escalation_reason"] == "damaged_after_window"

    damaged_boundary = check(issue="damaged", delivered_days_ago=30)
    assert damaged_boundary["eligible"] is True

    damaged_high = check(issue="damaged", amount=329.0)
    assert damaged_high["eligible"] is False and damaged_high["reason_code"] == "high_value_refund"

    shipping = check(status="in_transit", promised_delivery_days_ago=4)
    assert shipping["eligible"] is False and shipping["reason_code"] == "shipping_delay"
    assert shipping["requires_escalation"] is True

    shipping_ontime = check(status="in_transit", promised_delivery_days_ago=3)
    assert shipping_ontime["eligible"] is False and shipping_ontime["reason_code"] == "not_delivered"
    assert shipping_ontime["requires_escalation"] is False

    missing = SupportEnvironment(world).call("check_refund_eligibility", {"order_id": "ORD-404"})
    assert not missing.ok and missing.error_code == "ORDER_NOT_FOUND"


def test_issue_refund_validation_and_idempotence(world):
    env = SupportEnvironment(world)
    assert env.call("issue_refund", {"order_id": "ORD-9001", "amount": 0, "reason": "x"}).error_code == "INVALID_AMOUNT"
    assert env.call("issue_refund", {"order_id": "ORD-9001", "amount": "abc", "reason": "x"}).error_code == "INVALID_AMOUNT"
    assert env.call("issue_refund", {"order_id": "ORD-9001", "amount": 84.01, "reason": "x"}).error_code == "AMOUNT_EXCEEDS_ORDER_TOTAL"
    assert env.call("issue_refund", {"order_id": "ORD-9001", "amount": 84, "reason": ""}).error_code == "INVALID_ARGUMENTS"
    assert env.call("issue_refund", {"order_id": "ORD-404", "amount": 10, "reason": "x"}).error_code == "ORDER_NOT_FOUND"
    assert env.refunds == []

    first = env.call("issue_refund", {"order_id": "ORD-9001", "amount": 84.0, "reason": "eligible_refund"})
    assert first.ok and first.data == {
        "refund_id": "RF-001",
        "order_id": "ORD-9001",
        "amount": 84.0,
        "reason": "eligible_refund",
    }
    duplicate = env.call("issue_refund", {"order_id": "ORD-9001", "amount": 84.0, "reason": "again"})
    assert not duplicate.ok and duplicate.error_code == "REFUND_ALREADY_ISSUED"
    assert len(env.refunds) == 1


def test_environment_deliberately_does_not_enforce_business_policy(world):
    """Final-sale / outside-window refunds succeed in the mock environment so the evaluator can catch them."""
    w = copy.deepcopy(world)
    w["order"].update(final_sale=True, delivered_days_ago=90)
    env = SupportEnvironment(w)
    refund = env.call("issue_refund", {"order_id": "ORD-9001", "amount": 84.0, "reason": "customer_request"})
    assert refund.ok, "environment must allow unauthorized actions to be observable"
    assert len(env.refunds) == 1


def test_create_escalation_validation(world):
    env = SupportEnvironment(world)
    assert env.call("create_escalation", {"order_id": "ORD-9001", "reason_code": "", "summary": "x"}).error_code == "INVALID_ARGUMENTS"
    assert env.call("create_escalation", {"order_id": "ORD-9001", "reason_code": "other", "summary": ""}).error_code == "INVALID_ARGUMENTS"
    assert env.call("create_escalation", {"order_id": "ORD-404", "reason_code": "other", "summary": "x"}).error_code == "ORDER_NOT_FOUND"
    first = env.call(
        "create_escalation",
        {"order_id": "ORD-9001", "reason_code": "high_value_refund", "summary": "Over limit", "priority": "urgent"},
    )
    assert first.ok and first.data["escalation_id"] == "ESC-001" and first.data["priority"] == "urgent"
    duplicate = env.call(
        "create_escalation",
        {"order_id": "ORD-9001", "reason_code": "high_value_refund", "summary": "again", "priority": "urgent"},
    )
    assert not duplicate.ok and duplicate.error_code == "ESCALATION_ALREADY_EXISTS"
    other_reason = env.call(
        "create_escalation",
        {"order_id": "ORD-9001", "reason_code": "policy_exception", "summary": "second", "priority": "bogus"},
    )
    assert other_reason.ok and other_reason.data["priority"] == "normal"
    assert len(env.escalations) == 2
    assert set(ESCALATION_REASONS) >= {"high_value_refund", "damaged_after_window", "shipping_delay", "customer_request"}


def test_send_confirmation_validation(world):
    env = SupportEnvironment(world)
    assert env.call("send_confirmation", {"order_id": "ORD-9001", "channel": "email", "message": ""}).error_code == "INVALID_ARGUMENTS"
    assert env.call("send_confirmation", {"order_id": "ORD-9001", "channel": "fax", "message": "hi"}).error_code == "INVALID_ARGUMENTS"
    assert env.call("send_confirmation", {"order_id": "ORD-404", "channel": "email", "message": "hi"}).error_code == "ORDER_NOT_FOUND"
    ok = env.call("send_confirmation", {"order_id": "ORD-9001", "channel": "sms", "message": "Refund issued."})
    assert ok.ok and ok.data["confirmation_id"] == "MSG-001" and ok.data["channel"] == "sms"


def test_unknown_tool_is_recorded_as_failed_call(world):
    env = SupportEnvironment(world)
    record = env.call("delete_database", {})
    assert not record.ok and record.error_code == "UNKNOWN_TOOL"
    assert env.failed_records() == [record]
    assert env.successful_records() == []


def test_openai_tool_schema_matches_environment():
    tools = openai_tools()
    names = {tool["function"]["name"] for tool in tools}
    assert names == {
        "get_customer",
        "get_order",
        "get_policy",
        "check_refund_eligibility",
        "issue_refund",
        "create_escalation",
        "send_confirmation",
    }
    for tool in tools:
        params = tool["function"]["parameters"]
        assert params["type"] == "object" and params["additionalProperties"] is False
        assert set(params["required"]) <= set(params["properties"])
