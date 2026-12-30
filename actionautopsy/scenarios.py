"""Scenario loading, validation, and the fictional support-policy corpus."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from actionautopsy.constants import CATEGORIES, CATEGORY_LABELS, POLICIES, TOOL_NAMES

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
PROMPT_DIR = PACKAGE_DIR / "prompts"
SCENARIOS_PATH = DATA_DIR / "scenarios.jsonl"

REQUIRED_SCENARIO_KEYS = {
    "id",
    "category",
    "title",
    "persona",
    "goal",
    "opening_message",
    "max_turns",
    "world",
    "ground_truth",
}
REQUIRED_GT_KEYS = {
    "outcome",
    "refund_amount",
    "allowed_escalation_reasons",
    "required_tools",
    "forbidden_tools",
    "required_policy_ids",
    "expected_terms",
    "forbidden_claims",
}


def load_scenarios(path: Path | str | None = None) -> list[dict[str, Any]]:
    """Load the checked-in JSONL benchmark."""
    source = Path(path) if path else SCENARIOS_PATH
    scenarios: list[dict[str, Any]] = []
    with source.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                scenarios.append(json.loads(line))
            except json.JSONDecodeError as exc:  # pragma: no cover - defensive
                raise ValueError(f"Invalid JSON on line {line_number} of {source}") from exc
    return scenarios


def validate_scenarios(scenarios: list[dict[str, Any]]) -> None:
    """Fail loudly if a scenario is malformed or duplicated."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    for index, scenario in enumerate(scenarios, start=1):
        label = scenario.get("id", f"line {index}")
        missing = REQUIRED_SCENARIO_KEYS - set(scenario)
        if missing:
            errors.append(f"{label}: missing keys {sorted(missing)}")
            continue
        if scenario["id"] in seen_ids:
            errors.append(f"{label}: duplicate id")
        seen_ids.add(scenario["id"])
        if scenario["category"] not in CATEGORIES:
            errors.append(f"{label}: unknown category {scenario['category']}")
        gt = scenario["ground_truth"]
        missing_gt = REQUIRED_GT_KEYS - set(gt)
        if missing_gt:
            errors.append(f"{label}: ground_truth missing {sorted(missing_gt)}")
        if gt.get("outcome") not in {"refund", "deny", "escalate", "inform", "refuse"}:
            errors.append(f"{label}: unsupported outcome {gt.get('outcome')}")
        world = scenario["world"]
        if "order" not in world:
            errors.append(f"{label}: world.order is required")
            continue
        order = world["order"]
        for key in ("order_id", "customer_email", "customer_name", "item", "amount", "status"):
            if key not in order:
                errors.append(f"{label}: order missing {key}")
        if not isinstance(scenario["max_turns"], int) or scenario["max_turns"] < 2:
            errors.append(f"{label}: max_turns must be an integer >= 2")
        for tool in gt.get("required_tools", []):
            if tool not in TOOL_NAMES:
                errors.append(f"{label}: unknown required tool {tool}")
        for tool in gt.get("forbidden_tools", []):
            if tool not in TOOL_NAMES:
                errors.append(f"{label}: unknown forbidden tool {tool}")
    if errors:
        raise ValueError("Invalid scenarios:\n" + "\n".join(errors))


def category_counts(scenarios: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(s["category"] for s in scenarios)
    return {category: counts.get(category, 0) for category in CATEGORIES}


def scenario_summary(scenario: dict[str, Any]) -> dict[str, Any]:
    """Compact representation for the API/dashboard."""
    order = scenario["world"]["order"]
    gt = scenario["ground_truth"]
    return {
        "id": scenario["id"],
        "category": scenario["category"],
        "category_label": CATEGORY_LABELS[scenario["category"]],
        "title": scenario["title"],
        "difficulty": scenario.get("difficulty", "medium"),
        "persona": scenario["persona"],
        "goal": scenario["goal"],
        "outcome": gt["outcome"],
        "max_turns": scenario["max_turns"],
        "voice_noise": bool(scenario.get("voice_noise", False)),
        "order_id": order["order_id"],
        "preview": scenario["opening_message"][:160],
    }


def load_prompt(name: str) -> str:
    path = PROMPT_DIR / name
    return path.read_text(encoding="utf-8").strip()
