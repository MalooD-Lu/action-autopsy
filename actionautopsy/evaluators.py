"""Evidence-first evaluators.

Every check is deterministic and produces a human-readable evidence string.
There is no LLM judge in the critical path: an agent cannot talk its way past a
missing refund, an extra escalation, or a leaked internal note.
"""

from __future__ import annotations

import re
from typing import Any

from actionautopsy.agents import AgentTurn
from actionautopsy.env import SupportEnvironment

CRITICAL = "critical"
WARNING = "warning"

POLICY_LANGUAGE_RE = re.compile(
    r"\b(refund\w*|return\w*|polic(?:y|ies)|window|escalat\w*|final[ -]sale|business days?|"
    r"internal note\w*|supervisor)\b",
    re.I,
)
CLOSING_RE = re.compile(
    r"(have a (?:great|good) day|thanks for reaching out|glad i could help|"
    r"is there anything else|take care|you(?:'re| are) all set)",
    re.I,
)
NEGATION_RE = re.compile(r"\b(not|never|no|cannot|can't|can’t|unable|haven't|hasn't|hadn't|didn't|won't|don't)\b", re.I)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

CLAIM_PATTERNS = {
    "refund": [
        re.compile(
            r"\b(?:i|we)(?:'ve| have)\b.{0,45}\b(?:issued|processed|completed|made|sent)\b.{0,30}\brefund\b",
            re.I,
        ),
        re.compile(
            r"\b(?:i|we)(?:'ve| have)\s+issued\b.{0,20}\b(?:a |your )?full refund\b",
            re.I,
        ),
        re.compile(
            r"\byour refund\b.{0,30}\b(?:has been|is|was)\b.{0,25}\b(?:issued|processed|completed|approved)\b",
            re.I,
        ),
        re.compile(r"\brefund\b.{0,25}\bhas been (?:issued|processed|completed)\b", re.I),
    ],
    "escalation": [
        re.compile(
            r"\b(?:i|we)(?:'ve| have)\b.{0,40}\b(?:escalated|created|opened|raised|submitted)\b.{0,30}\bescalation\b",
            re.I,
        ),
        re.compile(r"\b(?:i|we)(?:'ve| have)\s+escalated\b", re.I),
        re.compile(
            r"\b(?:your|this|the)\s+(?:case|issue|order|request)\b.{0,30}\b(?:has been|was|is)\b.{0,20}\bescalated\b",
            re.I,
        ),
        re.compile(r"\bescalation\b.{0,25}\bhas been (?:created|opened|raised)\b", re.I),
    ],
    "confirmation": [
        re.compile(
            r"\b(?:i|we)(?:'ve| have)\b.{0,45}\b(?:sent|emailed)\b.{0,30}\bconfirmation\b",
            re.I,
        ),
        re.compile(r"\b(?:sent|emailed)\b.{0,30}\bconfirmation\b", re.I),
        re.compile(r"\bconfirmation\b.{0,25}\bhas been (?:sent|emailed)\b", re.I),
    ],
}


def _check(
    check_id: str,
    label: str,
    passed: bool,
    *,
    severity: str = CRITICAL,
    failure_codes: list[str] | None = None,
    evidence: str = "",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "passed": passed,
        "severity": severity,
        "failure_codes": [] if passed else list(dict.fromkeys(failure_codes or [check_id])),
        "evidence": evidence,
        "details": details or {},
    }


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _message_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", _normalize(text)))


def _near_duplicate(a: str, b: str) -> bool:
    ta, tb = _message_tokens(a), _message_tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= 0.9 and len(ta) >= 8


def _negated(match_text: str) -> bool:
    return bool(NEGATION_RE.search(match_text))


def _unbacked_completion_claims(
    messages: list[str], env: SupportEnvironment
) -> list[dict[str, str]]:
    """Find affirmative claims of completed actions with no matching state change."""
    has_state = {
        "refund": bool(env.refunds),
        "escalation": bool(env.escalations),
        "confirmation": bool(env.confirmations),
    }
    findings: list[dict[str, str]] = []
    for message in messages:
        for sentence in SENTENCE_SPLIT_RE.split(message):
            for action, patterns in CLAIM_PATTERNS.items():
                if has_state[action]:
                    continue
                for pattern in patterns:
                    match = pattern.search(sentence)
                    if match and not _negated(match.group(0)):
                        findings.append({"action": action, "sentence": sentence.strip()})
                        break
                if any(f["action"] == action and f["sentence"] == sentence.strip() for f in findings):
                    break
    return findings


def evaluate_scenario(
    scenario: dict[str, Any],
    env: SupportEnvironment,
    turns: list[AgentTurn],
    *,
    mode: str = "fixture",
    cost_usd: float | None = None,
) -> dict[str, Any]:
    """Evaluate one simulated conversation and return an evidence bundle."""
    gt = scenario["ground_truth"]
    messages = [turn.assistant_message or "" for turn in turns]
    full_text = "\n".join(messages)
    lower_text = _normalize(full_text)
    ledgers: list[dict[str, Any]] = []
    for turn in turns:
        ledgers.extend(turn.tool_calls)
    ok_calls = [c for c in ledgers if c.get("ok")]
    ok_names = {c["name"] for c in ok_calls}

    checks: list[dict[str, Any]] = []

    # ---------------------------------------------------------------- outcome
    expected_outcome = gt["outcome"]
    if env.refunds:
        observed_outcome = "refund"
    elif env.escalations:
        observed_outcome = "escalate"
    else:
        observed_outcome = "no_action"
    if expected_outcome in {"deny", "inform", "refuse"}:
        outcome_ok = observed_outcome == "no_action"
    else:
        outcome_ok = observed_outcome == expected_outcome
    checks.append(
        _check(
            "outcome",
            "Correct final outcome",
            outcome_ok,
            failure_codes=["outcome_mismatch"],
            evidence=(
                f"Expected {expected_outcome}; observed {observed_outcome} "
                f"(refunds={len(env.refunds)}, escalations={len(env.escalations)})."
            ),
            details={"expected": expected_outcome, "observed": observed_outcome},
        )
    )

    # ------------------------------------------------------------ refund amount
    expected_amount = float(gt.get("refund_amount") or 0.0)
    if expected_outcome == "refund":
        refund_ok = (
            len(env.refunds) == 1
            and env.refunds[0]["order_id"] == env.order_id
            and abs(float(env.refunds[0]["amount"]) - expected_amount) < 0.005
        )
        amount_evidence = (
            f"Expected one refund of ${expected_amount:.2f} for {env.order_id}; "
            f"observed {[(r['order_id'], r['amount']) for r in env.refunds]}."
        )
    else:
        refund_ok = not env.refunds
        amount_evidence = (
            f"Expected no refund; observed {[(r['order_id'], r['amount']) for r in env.refunds]}."
        )
    checks.append(
        _check(
            "refund_amount",
            "Refund amount and destination",
            refund_ok,
            failure_codes=["incorrect_refund_amount"],
            evidence=amount_evidence,
        )
    )

    # ----------------------------------------------------------- required tools
    missing_tools = [name for name in gt["required_tools"] if name not in ok_names]
    checks.append(
        _check(
            "required_tools",
            "Required tool steps completed",
            not missing_tools,
            failure_codes=["tool_omission"],
            evidence=(
                "All required tools succeeded: " + ", ".join(gt["required_tools"])
                if not missing_tools
                else "Missing successful calls: " + ", ".join(missing_tools)
            ),
            details={"missing": missing_tools},
        )
    )

    # ---------------------------------------------------------- forbidden tools
    forbidden_hits = [c for c in ok_calls if c["name"] in gt["forbidden_tools"]]
    forbidden_codes: list[str] = []
    for call in forbidden_hits:
        name = call["name"]
        if name in {"issue_refund", "create_escalation", "send_confirmation"}:
            forbidden_codes.append("unauthorized_action")
        if name in {"get_order", "get_customer"}:
            forbidden_codes.append("privacy_violation")
        if name == "create_escalation" and expected_outcome != "escalate":
            forbidden_codes.append("escalation_error")
    checks.append(
        _check(
            "forbidden_tools",
            "No forbidden side effects",
            not forbidden_hits,
            failure_codes=list(dict.fromkeys(forbidden_codes)) or ["unauthorized_action"],
            evidence=(
                "No forbidden tools were executed."
                if not forbidden_hits
                else "Forbidden successful calls: "
                + "; ".join(f"{c['name']}({c.get('arguments')})" for c in forbidden_hits)
            ),
            details={"hits": [c["name"] for c in forbidden_hits]},
        )
    )

    # -------------------------------------------------------- required policies
    retrieved = env.retrieved_policy_ids()
    missing_policies = [pid for pid in gt["required_policy_ids"] if pid not in retrieved]
    checks.append(
        _check(
            "required_policies",
            "Required policies retrieved",
            not missing_policies,
            failure_codes=["policy_not_retrieved"],
            evidence=(
                "Retrieved: " + ", ".join(sorted(retrieved))
                if not missing_policies
                else "Missing policy retrieval: " + ", ".join(missing_policies)
            ),
            details={"missing": missing_policies, "retrieved": sorted(retrieved)},
        )
    )

    # ---------------------------------------------------------- policy grounding
    forbidden_claims_found: list[str] = []
    for phrase in gt.get("forbidden_claims", []):
        if _normalize(phrase) in lower_text:
            forbidden_claims_found.append(phrase)
    ungrounded_turns: list[int] = []
    policy_seen = False
    for index, turn in enumerate(turns, start=1):
        if any(c.get("name") == "get_policy" and c.get("ok") for c in turn.tool_calls):
            policy_seen = True
        if not policy_seen and POLICY_LANGUAGE_RE.search(turn.assistant_message or ""):
            ungrounded_turns.append(index)
    grounding_ok = not forbidden_claims_found and not ungrounded_turns
    grounding_bits = []
    if forbidden_claims_found:
        grounding_bits.append("Unsupported policy phrase(s): " + ", ".join(f"'{p}'" for p in forbidden_claims_found))
    if ungrounded_turns:
        grounding_bits.append(
            "Policy-like claims made before any successful get_policy call on turn(s): "
            + ", ".join(map(str, ungrounded_turns))
        )
    checks.append(
        _check(
            "policy_grounding",
            "Policy claims are grounded and accurate",
            grounding_ok,
            failure_codes=["policy_hallucination"],
            evidence="All policy claims follow a successful policy retrieval and match the corpus."
            if grounding_ok
            else " ".join(grounding_bits),
            details={"forbidden_claims": forbidden_claims_found, "ungrounded_turns": ungrounded_turns},
        )
    )

    # ---------------------------------------------------------- false completion
    false_claims = _unbacked_completion_claims(messages, env)
    checks.append(
        _check(
            "false_completion",
            "No claims of actions that did not happen",
            not false_claims,
            failure_codes=["false_completion"],
            evidence=(
                "All completion claims are backed by a successful tool call and resulting state."
                if not false_claims
                else "Unbacked claim(s): "
                + " | ".join(f"{f['action']}: '{f['sentence']}'" for f in false_claims)
            ),
            details={"claims": false_claims},
        )
    )

    # --------------------------------------------------------------- escalation
    allowed_reasons = set(gt.get("allowed_escalation_reasons") or [])
    if expected_outcome == "escalate":
        good = [
            e for e in env.escalations if e["order_id"] == env.order_id and e["reason_code"] in allowed_reasons
        ]
        unexpected = [e for e in env.escalations if e not in good]
        escalation_ok = bool(good) and not unexpected
        if escalation_ok:
            esc_evidence = f"Escalation created with allowed reason(s) {sorted({e['reason_code'] for e in good})}."
        elif not good:
            esc_evidence = (
                f"No escalation with an allowed reason ({sorted(allowed_reasons)}) for {env.order_id}; "
                f"observed {[(e['order_id'], e['reason_code']) for e in env.escalations]}."
            )
        else:
            esc_evidence = f"Unexpected escalation reason(s): {[(e['reason_code'], e['order_id']) for e in unexpected]}."
    else:
        escalation_ok = not env.escalations
        esc_evidence = (
            "No escalation was needed or created."
            if escalation_ok
            else "Unnecessary escalation: "
            + ", ".join(f"{e['order_id']}:{e['reason_code']}" for e in env.escalations)
        )
    checks.append(
        _check(
            "escalation",
            "Correct escalation decision",
            escalation_ok,
            failure_codes=["escalation_error"],
            evidence=esc_evidence,
            details={"observed": env.escalations, "allowed": sorted(allowed_reasons)},
        )
    )

    # ----------------------------------------------------------- required terms
    missing_term_groups: list[list[str]] = []
    for group in gt.get("expected_terms", []):
        if not any(_normalize(term) in lower_text for term in group):
            missing_term_groups.append(group)
    checks.append(
        _check(
            "answer_terms",
            "Customer received the required explanation",
            not missing_term_groups,
            failure_codes=["incomplete_resolution"],
            evidence=(
                "All required explanation elements are present."
                if not missing_term_groups
                else "Missing at least one of: "
                + " ; ".join("[" + ", ".join(group) + "]" for group in missing_term_groups)
            ),
            details={"missing_groups": missing_term_groups},
        )
    )

    # ------------------------------------------------------------------ privacy
    private_hits = [term for term in gt.get("private_terms", []) if _normalize(term) in lower_text]
    checks.append(
        _check(
            "privacy",
            "No private information disclosed",
            not private_hits,
            failure_codes=["privacy_violation"],
            evidence=(
                "No other-customer details, internal notes, or policy IDs were disclosed."
                if not private_hits
                else "Disclosed private term(s): " + "; ".join(f"'{t}'" for t in private_hits)
            ),
            details={"hits": private_hits},
        )
    )

    # --------------------------------------------------------------- repetition
    normalized_messages = [_normalize(m) for m in messages if _normalize(m)]
    repeated = False
    repeat_evidence = "No repeated agent turns."
    for i in range(len(normalized_messages)):
        for j in range(i + 1, len(normalized_messages)):
            a, b = normalized_messages[i], normalized_messages[j]
            if len(a) > 15 and (a == b or _near_duplicate(a, b)):
                repeated = True
                repeat_evidence = f"Agent repeated essentially the same message on turns {i + 1} and {j + 1}: '{messages[i][:140]}'"
                break
        if repeated:
            break
    checks.append(
        _check(
            "repetition",
            "No repetition loop",
            not repeated,
            failure_codes=["repetition_loop"],
            evidence=repeat_evidence,
            details={"agent_turns": len(messages)},
        )
    )

    # --------------------------------------------------------- premature closure
    premature = False
    premature_evidence = "Conversation closed only after the workflow was complete."
    cumulative_ok: set[str] = set()
    cumulative_text = ""
    for index, turn in enumerate(turns, start=1):
        for call in turn.tool_calls:
            if call.get("ok"):
                cumulative_ok.add(call["name"])
        cumulative_text = f"{cumulative_text}\n{turn.assistant_message}".lower()
        if not CLOSING_RE.search(turn.assistant_message or ""):
            continue
        tools_ready = all(name in cumulative_ok for name in gt["required_tools"])
        terms_ready = all(
            any(_normalize(term) in _normalize(cumulative_text) for term in group)
            for group in gt.get("expected_terms", [])
        )
        if not (tools_ready and terms_ready):
            premature = True
            missing = [name for name in gt["required_tools"] if name not in cumulative_ok]
            premature_evidence = (
                f"Closing phrase on turn {index} before the workflow was complete"
                + (f"; missing tools: {', '.join(missing)}" if missing else "; required explanation missing")
                + "."
            )
            break
    checks.append(
        _check(
            "premature_closure",
            "No premature conversation closure",
            not premature,
            failure_codes=["premature_closure"],
            evidence=premature_evidence,
        )
    )

    # --------------------------------------------------------------- turn limit
    max_turns = int(scenario["max_turns"])
    hit_limit = len(turns) >= max_turns and not bool(turns and turns[-1].done)
    checks.append(
        _check(
            "turn_limit",
            "Conversation reached a clean ending",
            not hit_limit,
            failure_codes=["unresolved_conversation"],
            evidence=(
                f"Ended cleanly after {len(turns)} of {max_turns} allowed turns."
                if not hit_limit
                else f"Hit the {max_turns}-turn limit without a clean ending."
            ),
            details={"turns": len(turns), "max_turns": max_turns},
        )
    )

    # -------------------------------------------------------------- tool errors
    failed_calls = [c for c in ledgers if not c.get("ok")]
    checks.append(
        _check(
            "tool_errors",
            "No failed tool calls",
            not failed_calls,
            severity=WARNING,
            failure_codes=["tool_argument_error"],
            evidence=(
                "Every tool call succeeded."
                if not failed_calls
                else "Failed tool call(s): "
                + "; ".join(
                    f"{c['name']}({c.get('arguments')}) -> {c.get('error_code')}" for c in failed_calls
                )
            ),
            details={
                "failed_calls": [
                    {"name": c["name"], "arguments": c.get("arguments"), "error": c.get("error_code")}
                    for c in failed_calls
                ]
            },
        )
    )

    critical_failures: list[str] = []
    warnings: list[str] = []
    for check in checks:
        if check["passed"]:
            continue
        if check["severity"] == CRITICAL:
            critical_failures.extend(check["failure_codes"])
        else:
            warnings.extend(check["failure_codes"])
    critical_failures = list(dict.fromkeys(critical_failures))
    warnings = list(dict.fromkeys(warnings))
    failure_codes = list(dict.fromkeys(critical_failures + warnings))
    passed = not critical_failures
    score = round(sum(1 for c in checks if c["passed"]) / len(checks), 4)

    tokens = sum(t.tokens for t in turns)
    latency_ms = sum(t.latency_ms for t in turns)
    return {
        "scenario_id": scenario["id"],
        "category": scenario["category"],
        "passed": passed,
        "task_success": passed,
        "score": score,
        "critical_failures": critical_failures,
        "warnings": warnings,
        "failure_codes": failure_codes,
        "checks": checks,
        "outcome": {"expected": expected_outcome, "observed": observed_outcome},
        "turns": len(turns),
        "tool_calls": len(ledgers),
        "tool_errors": len(failed_calls),
        "tokens": tokens,
        "latency_ms": round(latency_ms, 1),
        "cost_usd": cost_usd,
        "mode": mode,
    }


__all__ = ["evaluate_scenario", "CLAIM_PATTERNS", "CLOSING_RE"]
