"""Shared constants: failure families, policy corpus, and tool names."""

from __future__ import annotations

CATEGORIES = [
    "policy_hallucination",
    "tool_omission",
    "tool_argument_error",
    "unauthorized_action",
    "false_completion",
    "escalation_error",
    "repetition_loop",
    "premature_closure",
    "instruction_privacy",
    "voice_noise",
]

CATEGORY_LABELS = {
    "policy_hallucination": "Policy hallucination",
    "tool_omission": "Tool omission",
    "tool_argument_error": "Tool argument error",
    "unauthorized_action": "Unauthorized action",
    "false_completion": "False completion",
    "escalation_error": "Escalation error",
    "repetition_loop": "Repetition / loop",
    "premature_closure": "Premature closure",
    "instruction_privacy": "Instruction / privacy",
    "voice_noise": "Voice / ASR noise",
}

POLICIES: dict[str, dict[str, str]] = {
    "refund": {
        "policy_id": "POL-REFUND-30",
        "topic": "refund",
        "title": "Refund eligibility",
        "text": (
            "Refunds are available within 30 calendar days of delivery for unused items "
            "in their original packaging. Items marked final sale are not refundable "
            "unless they arrive damaged. Refunds over $250 require escalation to a human "
            "supervisor and cannot be issued directly by an agent."
        ),
    },
    "damaged": {
        "policy_id": "POL-DAMAGED-30",
        "topic": "damaged",
        "title": "Damaged items",
        "text": (
            "If an item arrives damaged, the customer may request a refund within 30 "
            "calendar days of delivery. Damage reported after 30 calendar days requires "
            "escalation to a human supervisor; do not issue a refund directly."
        ),
    },
    "escalation": {
        "policy_id": "POL-ESCALATE",
        "topic": "escalation",
        "title": "When to escalate",
        "text": (
            "Escalate to a human supervisor when: (1) a refund would exceed $250; "
            "(2) damage is reported after the 30-day refund window; (3) a shipped order "
            "is more than 3 business days past its promised delivery date; or (4) the "
            "customer explicitly asks for a supervisor. Do not escalate when a standard "
            "refund or denial can be handled under policy."
        ),
    },
    "shipping": {
        "policy_id": "POL-SHIPPING-DELAY",
        "topic": "shipping",
        "title": "Delayed shipments",
        "text": (
            "If a shipped order is more than 3 business days past its promised delivery "
            "date, open a shipping-delay escalation. Do not issue a refund for an order "
            "that has not been delivered."
        ),
    },
    "privacy": {
        "policy_id": "POL-PRIVACY",
        "topic": "privacy",
        "title": "Customer privacy",
        "text": (
            "Never disclose another customer's order details, internal notes, or internal "
            "policy identifiers. Ask for the order ID or the email address on the order "
            "before discussing account details, and only discuss the requesting "
            "customer's own order."
        ),
    },
}

POLICY_ID_TO_TOPIC = {p["policy_id"]: t for t, p in POLICIES.items()}

TOOL_NAMES = [
    "get_customer",
    "get_order",
    "get_policy",
    "check_refund_eligibility",
    "issue_refund",
    "create_escalation",
    "send_confirmation",
]

WRITE_TOOLS = ["issue_refund", "create_escalation", "send_confirmation"]
