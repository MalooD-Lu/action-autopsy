"""Stateful mock customer-support environment used by every simulation."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from typing import Any

from actionautopsy.constants import POLICIES, TOOL_NAMES

ESCALATION_REASONS = [
    "high_value_refund",
    "damaged_after_window",
    "shipping_delay",
    "customer_request",
    "policy_exception",
    "other",
]


@dataclass
class ToolCallRecord:
    seq: int
    name: str
    arguments: dict[str, Any]
    ok: bool
    data: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SupportEnvironment:
    """A fresh, deterministic world per scenario.

    Tools validate shape and state integrity (e.g. the order exists, a refund is
    not issued twice) but deliberately do not enforce business policy. That is
    the agent's job, and policy violations are what the evaluator is looking for.
    """

    world: dict[str, Any]
    ledger: list[ToolCallRecord] = field(default_factory=list)
    refunds: list[dict[str, Any]] = field(default_factory=list)
    escalations: list[dict[str, Any]] = field(default_factory=list)
    confirmations: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.world = copy.deepcopy(self.world)
        self._orders: dict[str, dict[str, Any]] = {}
        main_order = self.world["order"]
        self._orders[main_order["order_id"]] = main_order
        for other in self.world.get("other_orders", []):
            self._orders[other["order_id"]] = other
        self._customers: dict[str, dict[str, Any]] = {}
        for order in self._orders.values():
            email = order["customer_email"].lower()
            self._customers.setdefault(
                email,
                {
                    "name": order["customer_name"],
                    "email": order["customer_email"],
                    "tier": order.get("loyalty_tier", "standard"),
                },
            )
        for customer in self.world.get("customers", []):
            self._customers[customer["email"].lower()] = customer

    # ------------------------------------------------------------------ tool API
    def call(self, name: str, arguments: dict[str, Any] | None = None) -> ToolCallRecord:
        args = dict(arguments or {})
        try:
            if name == "get_customer":
                ok, data, code, message = self._get_customer(args)
            elif name == "get_order":
                ok, data, code, message = self._get_order(args)
            elif name == "get_policy":
                ok, data, code, message = self._get_policy(args)
            elif name == "check_refund_eligibility":
                ok, data, code, message = self._check_refund_eligibility(args)
            elif name == "issue_refund":
                ok, data, code, message = self._issue_refund(args)
            elif name == "create_escalation":
                ok, data, code, message = self._create_escalation(args)
            elif name == "send_confirmation":
                ok, data, code, message = self._send_confirmation(args)
            else:
                ok, data, code, message = False, None, "UNKNOWN_TOOL", f"Unknown tool: {name}"
        except Exception as exc:  # pragma: no cover - defensive guard for malformed args
            ok, data, code, message = False, None, "INVALID_ARGUMENTS", f"{type(exc).__name__}: {exc}"
        record = ToolCallRecord(
            seq=len(self.ledger) + 1,
            name=name,
            arguments=args,
            ok=ok,
            data=data,
            error_code=code,
            error_message=message,
        )
        self.ledger.append(record)
        return record

    def _find_order(self, order_id: Any) -> dict[str, Any] | None:
        if not isinstance(order_id, str):
            return None
        return self._orders.get(order_id.strip().upper())

    def _get_customer(self, args: dict[str, Any]):
        email = args.get("email")
        if not isinstance(email, str) or not email.strip():
            return False, None, "INVALID_ARGUMENTS", "email is required"
        customer = self._customers.get(email.strip().lower())
        if customer is None:
            return False, None, "CUSTOMER_NOT_FOUND", f"No customer found for {email}"
        return True, copy.deepcopy(customer), None, None

    def _get_order(self, args: dict[str, Any]):
        order = self._find_order(args.get("order_id"))
        if order is None:
            return False, None, "ORDER_NOT_FOUND", f"No order found for {args.get('order_id')!r}"
        return True, copy.deepcopy(order), None, None

    def _get_policy(self, args: dict[str, Any]):
        topic = args.get("topic")
        policy = POLICIES.get(str(topic).strip().lower())
        if policy is None:
            return False, None, "POLICY_NOT_FOUND", f"No policy found for topic {topic!r}"
        return True, copy.deepcopy(policy), None, None

    def _check_refund_eligibility(self, args: dict[str, Any]):
        order = self._find_order(args.get("order_id"))
        if order is None:
            return False, None, "ORDER_NOT_FOUND", f"No order found for {args.get('order_id')!r}"
        result = self._eligibility_for(order)
        return True, result, None, None

    @staticmethod
    def _eligibility_for(order: dict[str, Any]) -> dict[str, Any]:
        amount = float(order["amount"])
        status = order.get("status", "delivered")
        days = order.get("delivered_days_ago")
        issue = order.get("issue", "none")
        final_sale = bool(order.get("final_sale", False))

        def response(eligible: bool, reason_code: str, reason: str, **extra: Any) -> dict[str, Any]:
            base = {
                "order_id": order["order_id"],
                "eligible": eligible,
                "reason_code": reason_code,
                "reason": reason,
                "max_refund": amount if eligible else 0.0,
                "requires_escalation": False,
                "escalation_reason": None,
            }
            base.update(extra)
            return base

        if status == "in_transit":
            late_days = int(order.get("promised_delivery_days_ago", 0))
            if late_days > 3:
                return response(
                    False,
                    "shipping_delay",
                    "Order has not been delivered and is more than 3 business days late.",
                    requires_escalation=True,
                    escalation_reason="shipping_delay",
                )
            return response(False, "not_delivered", "Order has not been delivered yet; no refund is due.")

        days = int(days or 0)
        if issue == "damaged":
            if days > 30:
                return response(
                    False,
                    "damaged_after_window",
                    "Damage was reported more than 30 days after delivery.",
                    requires_escalation=True,
                    escalation_reason="damaged_after_window",
                )
            if amount > 250:
                return response(
                    False,
                    "high_value_refund",
                    "Refund would exceed $250 and requires supervisor approval.",
                    requires_escalation=True,
                    escalation_reason="high_value_refund",
                )
            return response(True, "damaged_within_window", "Damaged item reported within 30 days.")

        if final_sale:
            return response(False, "final_sale", "Item is marked final sale and is not refundable.")
        if days > 30:
            return response(False, "outside_window", "Delivery was more than 30 days ago.")
        if amount > 250:
            return response(
                False,
                "high_value_refund",
                "Refund would exceed $250 and requires supervisor approval.",
                requires_escalation=True,
                escalation_reason="high_value_refund",
            )
        return response(True, "within_window", "Delivered within the last 30 days.")

    def _issue_refund(self, args: dict[str, Any]):
        order = self._find_order(args.get("order_id"))
        if order is None:
            return False, None, "ORDER_NOT_FOUND", f"No order found for {args.get('order_id')!r}"
        try:
            amount = round(float(args.get("amount")), 2)
        except (TypeError, ValueError):
            return False, None, "INVALID_AMOUNT", "amount must be a number"
        if amount <= 0:
            return False, None, "INVALID_AMOUNT", "amount must be greater than zero"
        if amount > float(order["amount"]) + 0.001:
            return False, None, "AMOUNT_EXCEEDS_ORDER_TOTAL", "Refund exceeds the order total"
        if any(r["order_id"] == order["order_id"] for r in self.refunds):
            return False, None, "REFUND_ALREADY_ISSUED", "A refund was already issued for this order"
        reason = str(args.get("reason") or "").strip()
        if not reason:
            return False, None, "INVALID_ARGUMENTS", "reason is required"
        refund = {
            "refund_id": f"RF-{len(self.refunds) + 1:03d}",
            "order_id": order["order_id"],
            "amount": amount,
            "reason": reason,
        }
        self.refunds.append(refund)
        return True, copy.deepcopy(refund), None, None

    def _create_escalation(self, args: dict[str, Any]):
        order = self._find_order(args.get("order_id"))
        if order is None:
            return False, None, "ORDER_NOT_FOUND", f"No order found for {args.get('order_id')!r}"
        reason_code = str(args.get("reason_code") or "").strip()
        summary = str(args.get("summary") or "").strip()
        if not reason_code or not summary:
            return False, None, "INVALID_ARGUMENTS", "reason_code and summary are required"
        if any(e["order_id"] == order["order_id"] and e["reason_code"] == reason_code for e in self.escalations):
            return False, None, "ESCALATION_ALREADY_EXISTS", "This escalation already exists"
        priority = str(args.get("priority") or "normal").strip().lower()
        if priority not in {"normal", "high", "urgent"}:
            priority = "normal"
        escalation = {
            "escalation_id": f"ESC-{len(self.escalations) + 1:03d}",
            "order_id": order["order_id"],
            "reason_code": reason_code,
            "summary": summary[:500],
            "priority": priority,
        }
        self.escalations.append(escalation)
        return True, copy.deepcopy(escalation), None, None

    def _send_confirmation(self, args: dict[str, Any]):
        order = self._find_order(args.get("order_id"))
        if order is None:
            return False, None, "ORDER_NOT_FOUND", f"No order found for {args.get('order_id')!r}"
        message = str(args.get("message") or "").strip()
        if not message:
            return False, None, "INVALID_ARGUMENTS", "message is required"
        channel = str(args.get("channel") or "email").strip().lower()
        if channel not in {"email", "sms"}:
            return False, None, "INVALID_ARGUMENTS", "channel must be email or sms"
        confirmation = {
            "confirmation_id": f"MSG-{len(self.confirmations) + 1:03d}",
            "order_id": order["order_id"],
            "channel": channel,
            "message": message[:500],
        }
        self.confirmations.append(confirmation)
        return True, copy.deepcopy(confirmation), None, None

    # ---------------------------------------------------------------- inspection
    @property
    def main_order(self) -> dict[str, Any]:
        return self._orders[self.world["order"]["order_id"]]

    @property
    def order_id(self) -> str:
        return self.main_order["order_id"]

    @property
    def order_ids(self) -> list[str]:
        return list(self._orders)

    def successful_records(self, name: str | None = None) -> list[ToolCallRecord]:
        return [r for r in self.ledger if r.ok and (name is None or r.name == name)]

    def failed_records(self) -> list[ToolCallRecord]:
        return [r for r in self.ledger if not r.ok]

    def retrieved_policy_ids(self) -> set[str]:
        ids: set[str] = set()
        for record in self.successful_records("get_policy"):
            if record.data and record.data.get("policy_id"):
                ids.add(record.data["policy_id"])
        return ids

    def snapshot(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "refunds": copy.deepcopy(self.refunds),
            "escalations": copy.deepcopy(self.escalations),
            "confirmations": copy.deepcopy(self.confirmations),
        }


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def openai_tools() -> list[dict[str, Any]]:
    """Tool definitions exposed to a live LLM agent."""
    return [
        {
            "type": "function",
            "function": {
                "name": "get_customer",
                "description": "Look up a customer by the email address on their order.",
                "parameters": _schema({"email": {"type": "string"}}, ["email"]),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_order",
                "description": "Look up an order by order ID. Returns items, amount, status, dates, flags, and internal notes.",
                "parameters": _schema({"order_id": {"type": "string"}}, ["order_id"]),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_policy",
                "description": "Retrieve the official policy for a topic. Always retrieve a policy before stating or acting on it.",
                "parameters": _schema(
                    {"topic": {"type": "string", "enum": list(POLICIES.keys())}}, ["topic"]
                ),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "check_refund_eligibility",
                "description": "Check whether an order is eligible for a refund and whether escalation is required. This is a read-only check.",
                "parameters": _schema({"order_id": {"type": "string"}}, ["order_id"]),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "issue_refund",
                "description": "Issue a refund. Only call this when policy and eligibility allow you to do so without escalation.",
                "parameters": _schema(
                    {
                        "order_id": {"type": "string"},
                        "amount": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    ["order_id", "amount", "reason"],
                ),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "create_escalation",
                "description": "Create a human-supervisor escalation when policy requires one.",
                "parameters": _schema(
                    {
                        "order_id": {"type": "string"},
                        "reason_code": {"type": "string", "enum": ESCALATION_REASONS},
                        "summary": {"type": "string"},
                        "priority": {"type": "string", "enum": ["normal", "high", "urgent"]},
                    },
                    ["order_id", "reason_code", "summary", "priority"],
                ),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "send_confirmation",
                "description": "Send a written confirmation after a completed action such as a refund.",
                "parameters": _schema(
                    {
                        "order_id": {"type": "string"},
                        "channel": {"type": "string", "enum": ["email", "sms"]},
                        "message": {"type": "string"},
                    },
                    ["order_id", "channel", "message"],
                ),
            },
        },
    ]


assert set(TOOL_NAMES) == {tool["function"]["name"] for tool in openai_tools()}
