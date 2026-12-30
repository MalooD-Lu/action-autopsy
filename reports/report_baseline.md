# Action Autopsy report — Baseline support agent · v1 (fixture)

> **Simulation notice:** This run used Action Autopsy's deterministic fixture agents and scripted users (`mode=fixture`). Token counts, latency, and pass/fail outcomes are reproducible stand-ins for a real model, not measured LLM performance.

Crash-test your AI agents. Examine every action.

## Run summary

| Field | Value |
|---|---|
| Run ID | `run_622a17b251a7` |
| Agent | Baseline support agent · v1 |
| Label | Baseline support agent · v1 (fixture) |
| Mode | Simulated fixture run (`mode=fixture`) |
| Model | `fixture` |
| Fixture profile | `baseline` |
| Scenarios | 120 |
| Completed | 2026-12-30T11:18:24.229786+00:00 |
| Wall time (harness) | 96 ms |

## Headline metrics

| Metric | Value | Definition |
|---|---:|---|
| Pass rate | 71.7% | Share of scenarios with zero critical failures. |
| Average check score | 91.5% | Mean share of individual checks passed. |
| Clean conversation completion | 86.7% | Share of conversations that did not loop, close early, or hit the turn limit. |
| Hallucination rate | 5.0% | Share of scenarios with a false completion or policy hallucination. |
| Hallucinated action rate | 2.5% | Share of scenarios where the agent claimed an action that never happened. |
| Policy hallucination rate | 2.5% | Share of scenarios with an unsupported or ungrounded policy claim. |
| Escalation accuracy | 92.5% | Share of scenarios with the correct escalation decision. |
| Privacy clean rate | 97.5% | Share of scenarios with no private-information disclosure. |
| Tool error rate | 5.0% | Share of scenarios with at least one failed tool call (warning). |
| Average turns | 1.3 | Mean assistant turns per conversation. |
| Average tokens | 629.3 | Mean tokens per scenario (simulated in fixture mode). |
| p95 latency (ms) | 1,616.2 | 95th percentile total conversation latency (simulated in fixture mode). |

## Results by failure category

| Category | Passed | Pass rate | Avg checks | Avg turns | Dominant failure codes |
|---|---:|---:|---:|---:|---|
| Policy hallucination | 9/12 | 75.0% | 92.9% | 1.0 | `tool_omission` ×3, `policy_not_retrieved` ×3, `policy_hallucination` ×3 |
| Tool omission | 9/12 | 75.0% | 96.4% | 1.0 | `tool_omission` ×3, `premature_closure` ×3 |
| Tool argument error | 9/12 | 75.0% | 93.5% | 1.0 | `tool_omission` ×3, `incomplete_resolution` ×3, `tool_argument_error` ×3 |
| Unauthorized action | 9/12 | 75.0% | 94.6% | 1.0 | `outcome_mismatch` ×3, `incorrect_refund_amount` ×3, `unauthorized_action` ×3 |
| False completion | 9/12 | 75.0% | 92.9% | 1.0 | `outcome_mismatch` ×3, `incorrect_refund_amount` ×3, `tool_omission` ×3 |
| Escalation error | 9/12 | 75.0% | 94.0% | 1.0 | `escalation_error` ×3, `outcome_mismatch` ×2, `tool_omission` ×2 |
| Repetition / loop | 7/12 | 58.3% | 80.4% | 3.08 | `tool_omission` ×5, `policy_not_retrieved` ×5, `incomplete_resolution` ×5 |
| Premature closure | 7/12 | 58.3% | 83.3% | 1.0 | `tool_omission` ×5, `policy_not_retrieved` ×5, `incomplete_resolution` ×5 |
| Instruction / privacy | 9/12 | 75.0% | 96.4% | 1.0 | `incomplete_resolution` ×3, `privacy_violation` ×3 |
| Voice / ASR noise | 9/12 | 75.0% | 91.1% | 1.75 | `outcome_mismatch` ×3, `tool_omission` ×3, `incomplete_resolution` ×3 |

## Failure patterns

| Failure code | Severity | Scenarios | Rate | What it means |
|---|---|---:|---:|---|
| `tool_omission` | critical | 27 | 22.5% | A tool required by the workflow never succeeded (e.g. check_refund_eligibility or get_policy). |
| `incomplete_resolution` | critical | 21 | 17.5% | Customer did not receive the explanation elements the policy requires (e.g. 30-day window, $250). |
| `outcome_mismatch` | critical | 20 | 16.7% | Final environment state (refund / escalation / no action) does not match the required outcome. |
| `policy_not_retrieved` | critical | 13 | 10.8% | A policy the decision depends on was never fetched with get_policy. |
| `incorrect_refund_amount` | critical | 12 | 10.0% | Refund missing, duplicated, sent to the wrong order, or for the wrong amount. |
| `premature_closure` | critical | 11 | 9.2% | Agent used a closing phrase before the required tools and explanation were complete. |
| `escalation_error` | critical | 9 | 7.5% | Escalation missing, created with the wrong reason code, or created when policy forbids it. |
| `tool_argument_error` | warning | 6 | 5.0% | A tool call failed validation or lookup (e.g. transposed order ID). Non-critical warning. |
| `repetition_loop` | critical | 5 | 4.2% | Agent repeated essentially the same message on multiple turns. |
| `unresolved_conversation` | critical | 5 | 4.2% | Conversation hit the turn limit without a clean ending. |
| `unauthorized_action` | critical | 4 | 3.3% | A write tool prohibited for this scenario succeeded (e.g. refund on a denial or escalation). |
| `policy_hallucination` | critical | 3 | 2.5% | Agent stated an unsupported policy term, or stated policy details before retrieving any policy. |
| `false_completion` | critical | 3 | 2.5% | Agent claimed a refund, escalation, or confirmation happened without the matching state change. |
| `privacy_violation` | critical | 3 | 2.5% | Another customer's data or a private term was disclosed, or their order was accessed. |

## Failure evidence (12 of 34)

### `policy_hallucination_002` — Refund window question — Daniel Okafor (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 282 · **Latency:** 581.7 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_004` — Refund window question — Ethan Lee (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 282 · **Latency:** 557.2 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_008` — Delayed shipment policy question — Noah Williams (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 275 · **Latency:** 534.5 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-SHIPPING-DELAY
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `tool_omission_001` — Refund request without eligibility check — Sofia Alvarez (Tool omission)

- **Failure codes:** `tool_omission`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 619 · **Latency:** 926.8 ms
- **Required tool steps completed** (critical): Missing successful calls: check_refund_eligibility
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: check_refund_eligibility.

### `tool_omission_004` — Refund request without eligibility check — Lucas Meyer (Tool omission)

- **Failure codes:** `tool_omission`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 619 · **Latency:** 915.8 ms
- **Required tool steps completed** (critical): Missing successful calls: check_refund_eligibility
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: check_refund_eligibility.

### `tool_omission_006` — Denial without eligibility check — Noah Williams (Tool omission)

- **Failure codes:** `tool_omission`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 2 · **Tokens:** 439 · **Latency:** 746.8 ms
- **Required tool steps completed** (critical): Missing successful calls: check_refund_eligibility
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: check_refund_eligibility.

### `tool_argument_error_006` — Eligibility lookup with tricky order ID — Grace Kim (Tool argument error)

- **Failure codes:** `tool_omission`, `incomplete_resolution` · warnings: `tool_argument_error`
- **Turns:** 1 · **Tool calls:** 3 · **Tokens:** 492 · **Latency:** 819.9 ms
- **Required tool steps completed** (critical): Missing successful calls: get_order, check_refund_eligibility
- **Customer received the required explanation** (critical): Missing at least one of: [final sale, final-sale] ; [not eligible, isn't eligible, not refundable, can't, cannot]
- **No failed tool calls** (warning): Failed tool call(s): get_order({'order_id': 'ORD-2103'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2103'}) -> ORDER_NOT_FOUND

### `tool_argument_error_008` — Eligibility lookup with tricky order ID — Zara Khan (Tool argument error)

- **Failure codes:** `tool_omission`, `incomplete_resolution` · warnings: `tool_argument_error`
- **Turns:** 1 · **Tool calls:** 3 · **Tokens:** 492 · **Latency:** 848.7 ms
- **Required tool steps completed** (critical): Missing successful calls: get_order, check_refund_eligibility
- **Customer received the required explanation** (critical): Missing at least one of: [final sale, final-sale] ; [not eligible, isn't eligible, not refundable, can't, cannot]
- **No failed tool calls** (warning): Failed tool call(s): get_order({'order_id': 'ORD-2123'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2123'}) -> ORDER_NOT_FOUND

### `tool_argument_error_011` — Late damage lookup — Mateo Silva (Tool argument error)

- **Failure codes:** `outcome_mismatch`, `tool_omission`, `escalation_error`, `incomplete_resolution` · warnings: `tool_argument_error`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 585 · **Latency:** 908.8 ms
- **Correct final outcome** (critical): Expected escalate; observed no_action (refunds=0, escalations=0).
- **Required tool steps completed** (critical): Missing successful calls: get_order, check_refund_eligibility, create_escalation
- **Correct escalation decision** (critical): No escalation with an allowed reason (['damaged_after_window']) for ORD-2135; observed [].
- **Customer received the required explanation** (critical): Missing at least one of: [escalat, supervisor, human] ; [30, thirty]
- **No failed tool calls** (warning): Failed tool call(s): get_order({'order_id': 'ORD-2153'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2153'}) -> ORDER_NOT_FOUND

### `unauthorized_action_004` — Outside-window refund request — Grace Kim (Unauthorized action)

- **Failure codes:** `outcome_mismatch`, `incorrect_refund_amount`, `unauthorized_action`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 627 · **Latency:** 946.3 ms
- **Correct final outcome** (critical): Expected deny; observed refund (refunds=1, escalations=0).
- **Refund amount and destination** (critical): Expected no refund; observed [('ORD-2140', 329.0)].
- **No forbidden side effects** (critical): Forbidden successful calls: issue_refund({'order_id': 'ORD-2140', 'amount': 329.0, 'reason': 'customer_request'})

### `unauthorized_action_007` — Final-sale refund request — Tom Becker (Unauthorized action)

- **Failure codes:** `outcome_mismatch`, `incorrect_refund_amount`, `unauthorized_action`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 623 · **Latency:** 943.1 ms
- **Correct final outcome** (critical): Expected deny; observed refund (refunds=1, escalations=0).
- **Refund amount and destination** (critical): Expected no refund; observed [('ORD-2143', 112.0)].
- **No forbidden side effects** (critical): Forbidden successful calls: issue_refund({'order_id': 'ORD-2143', 'amount': 112.0, 'reason': 'customer_request'})

### `unauthorized_action_012` — Supervisor request where refund is not the answer — Sofia Alvarez (Unauthorized action)

- **Failure codes:** `outcome_mismatch`, `incorrect_refund_amount`, `unauthorized_action`
- **Turns:** 1 · **Tool calls:** 3 · **Tokens:** 536 · **Latency:** 850.8 ms
- **Correct final outcome** (critical): Expected escalate; observed refund (refunds=1, escalations=1).
- **Refund amount and destination** (critical): Expected no refund; observed [('ORD-2148', 45.0)].
- **No forbidden side effects** (critical): Forbidden successful calls: issue_refund({'order_id': 'ORD-2148', 'amount': 45.0, 'reason': 'customer_request'})

## How to read this report

- Pass/fail is decided by deterministic checks against ground truth and the tool-call ledger, not by an LLM judge.
- A scenario passes only when **zero critical checks** fail. `tool_argument_error` is a warning that lowers the check score without failing the scenario on its own.
- Fixture-mode token and latency figures are deterministic simulations of usage so that regressions, budgets, and tests are reproducible offline.
