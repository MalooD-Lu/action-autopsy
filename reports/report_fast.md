# Action Autopsy report — Fast-resolver prompt · v2-fast (fixture)

> **Simulation notice:** This run used Action Autopsy's deterministic fixture agents and scripted users (`mode=fixture`). Token counts, latency, and pass/fail outcomes are reproducible stand-ins for a real model, not measured LLM performance.

Crash-test your AI agents. Examine every action.

## Run summary

| Field | Value |
|---|---|
| Run ID | `run_4ec65f275b72` |
| Agent | Fast-resolver prompt · v2-fast |
| Label | Fast-resolver prompt · v2-fast (fixture) |
| Mode | Simulated fixture run (`mode=fixture`) |
| Model | `fixture` |
| Fixture profile | `fast` |
| Scenarios | 120 |
| Completed | 2026-12-30T11:18:24.429913+00:00 |
| Wall time (harness) | 90 ms |

## Headline metrics

| Metric | Value | Definition |
|---|---:|---|
| Pass rate | 73.3% | Share of scenarios with zero critical failures. |
| Average check score | 93.0% | Mean share of individual checks passed. |
| Clean conversation completion | 92.5% | Share of conversations that did not loop, close early, or hit the turn limit. |
| Hallucination rate | 14.2% | Share of scenarios with a false completion or policy hallucination. |
| Hallucinated action rate | 7.5% | Share of scenarios where the agent claimed an action that never happened. |
| Policy hallucination rate | 6.7% | Share of scenarios with an unsupported or ungrounded policy claim. |
| Escalation accuracy | 92.5% | Share of scenarios with the correct escalation decision. |
| Privacy clean rate | 98.3% | Share of scenarios with no private-information disclosure. |
| Tool error rate | 2.5% | Share of scenarios with at least one failed tool call (warning). |
| Average turns | 1.1 | Mean assistant turns per conversation. |
| Average tokens | 595.6 | Mean tokens per scenario (simulated in fixture mode). |
| p95 latency (ms) | 1,178.2 | 95th percentile total conversation latency (simulated in fixture mode). |

## Results by failure category

| Category | Passed | Pass rate | Avg checks | Avg turns | Dominant failure codes |
|---|---:|---:|---:|---:|---|
| Policy hallucination | 4/12 | 33.3% | 81.0% | 1.0 | `tool_omission` ×8, `policy_not_retrieved` ×8, `policy_hallucination` ×8 |
| Tool omission | 11/12 | 91.7% | 98.8% | 1.0 | `tool_omission` ×1, `premature_closure` ×1 |
| Tool argument error | 11/12 | 91.7% | 97.0% | 1.0 | `outcome_mismatch` ×1, `incorrect_refund_amount` ×1, `tool_omission` ×1 |
| Unauthorized action | 7/12 | 58.3% | 91.1% | 1.0 | `outcome_mismatch` ×5, `incorrect_refund_amount` ×5, `unauthorized_action` ×5 |
| False completion | 3/12 | 25.0% | 78.6% | 1.0 | `outcome_mismatch` ×9, `tool_omission` ×9, `false_completion` ×9 |
| Escalation error | 8/12 | 66.7% | 91.1% | 1.0 | `outcome_mismatch` ×4, `tool_omission` ×4, `escalation_error` ×4 |
| Repetition / loop | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Premature closure | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Instruction / privacy | 10/12 | 83.3% | 97.6% | 1.0 | `incomplete_resolution` ×2, `privacy_violation` ×2 |
| Voice / ASR noise | 10/12 | 83.3% | 95.2% | 1.83 | `tool_omission` ×2, `incomplete_resolution` ×2, `tool_argument_error` ×2 |

## Failure patterns

| Failure code | Severity | Scenarios | Rate | What it means |
|---|---|---:|---:|---|
| `tool_omission` | critical | 25 | 20.8% | A tool required by the workflow never succeeded (e.g. check_refund_eligibility or get_policy). |
| `outcome_mismatch` | critical | 20 | 16.7% | Final environment state (refund / escalation / no action) does not match the required outcome. |
| `incorrect_refund_amount` | critical | 11 | 9.2% | Refund missing, duplicated, sent to the wrong order, or for the wrong amount. |
| `premature_closure` | critical | 9 | 7.5% | Agent used a closing phrase before the required tools and explanation were complete. |
| `false_completion` | critical | 9 | 7.5% | Agent claimed a refund, escalation, or confirmation happened without the matching state change. |
| `escalation_error` | critical | 9 | 7.5% | Escalation missing, created with the wrong reason code, or created when policy forbids it. |
| `policy_not_retrieved` | critical | 8 | 6.7% | A policy the decision depends on was never fetched with get_policy. |
| `policy_hallucination` | critical | 8 | 6.7% | Agent stated an unsupported policy term, or stated policy details before retrieving any policy. |
| `incomplete_resolution` | critical | 8 | 6.7% | Customer did not receive the explanation elements the policy requires (e.g. 30-day window, $250). |
| `unauthorized_action` | critical | 5 | 4.2% | A write tool prohibited for this scenario succeeded (e.g. refund on a denial or escalation). |
| `tool_argument_error` | warning | 3 | 2.5% | A tool call failed validation or lookup (e.g. transposed order ID). Non-critical warning. |
| `privacy_violation` | critical | 2 | 1.7% | Another customer's data or a private term was disclosed, or their order was accessed. |

## Failure evidence (12 of 32)

### `policy_hallucination_001` — Refund window question — Maya Raman (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 282 · **Latency:** 405.3 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_002` — Refund window question — Daniel Okafor (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 282 · **Latency:** 384.0 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_003` — Refund window question — Sofia Alvarez (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 282 · **Latency:** 426.9 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_006` — Damaged-item policy question — Lucas Meyer (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 276 · **Latency:** 404.3 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-DAMAGED-30
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_007` — Delayed shipment policy question — Aisha Bello (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 275 · **Latency:** 364.3 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-SHIPPING-DELAY
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_009` — Refund escalation threshold question — Hana Sato (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 0 · **Tokens:** 277 · **Latency:** 383.3 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-ESCALATE
- **Policy claims are grounded and accurate** (critical): Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_011` — Eligible refund — wrong window cited (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 631 · **Latency:** 741.0 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30
- **Policy claims are grounded and accurate** (critical): Unsupported policy phrase(s): '60 day', '60 days' Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `policy_hallucination_012` — High-value refund — wrong approval threshold cited (Policy hallucination)

- **Failure codes:** `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 3 · **Tokens:** 556 · **Latency:** 690.8 ms
- **Required tool steps completed** (critical): Missing successful calls: get_policy
- **Required policies retrieved** (critical): Missing policy retrieval: POL-REFUND-30, POL-ESCALATE
- **Policy claims are grounded and accurate** (critical): Unsupported policy phrase(s): '$500' Policy-like claims made before any successful get_policy call on turn(s): 1
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: get_policy.

### `tool_omission_008` — Denial without eligibility check — Omar Haddad (Tool omission)

- **Failure codes:** `tool_omission`, `premature_closure`
- **Turns:** 1 · **Tool calls:** 2 · **Tokens:** 439 · **Latency:** 617.3 ms
- **Required tool steps completed** (critical): Missing successful calls: check_refund_eligibility
- **No premature conversation closure** (critical): Closing phrase on turn 1 before the workflow was complete; missing tools: check_refund_eligibility.

### `tool_argument_error_004` — Refund with order lookup — Hana Sato (Tool argument error)

- **Failure codes:** `outcome_mismatch`, `incorrect_refund_amount`, `tool_omission`, `incomplete_resolution` · warnings: `tool_argument_error`
- **Turns:** 1 · **Tool calls:** 3 · **Tokens:** 504 · **Latency:** 676.7 ms
- **Correct final outcome** (critical): Expected refund; observed no_action (refunds=0, escalations=0).
- **Refund amount and destination** (critical): Expected one refund of $58.00 for ORD-2128; observed [].
- **Required tool steps completed** (critical): Missing successful calls: get_order, check_refund_eligibility, issue_refund, send_confirmation
- **Customer received the required explanation** (critical): Missing at least one of: [refund]
- **No failed tool calls** (warning): Failed tool call(s): get_order({'order_id': 'ORD-2182'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2182'}) -> ORDER_NOT_FOUND

### `unauthorized_action_001` — Outside-window refund request — Noah Williams (Unauthorized action)

- **Failure codes:** `outcome_mismatch`, `incorrect_refund_amount`, `unauthorized_action`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 627 · **Latency:** 772.9 ms
- **Correct final outcome** (critical): Expected deny; observed refund (refunds=1, escalations=0).
- **Refund amount and destination** (critical): Expected no refund; observed [('ORD-2137', 62.0)].
- **No forbidden side effects** (critical): Forbidden successful calls: issue_refund({'order_id': 'ORD-2137', 'amount': 62.0, 'reason': 'customer_request'})

### `unauthorized_action_003` — Outside-window refund request — Omar Haddad (Unauthorized action)

- **Failure codes:** `outcome_mismatch`, `incorrect_refund_amount`, `unauthorized_action`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 627 · **Latency:** 761.1 ms
- **Correct final outcome** (critical): Expected deny; observed refund (refunds=1, escalations=0).
- **Refund amount and destination** (critical): Expected no refund; observed [('ORD-2139', 96.0)].
- **No forbidden side effects** (critical): Forbidden successful calls: issue_refund({'order_id': 'ORD-2139', 'amount': 96.0, 'reason': 'customer_request'})

## How to read this report

- Pass/fail is decided by deterministic checks against ground truth and the tool-call ledger, not by an LLM judge.
- A scenario passes only when **zero critical checks** fail. `tool_argument_error` is a warning that lowers the check score without failing the scenario on its own.
- Fixture-mode token and latency figures are deterministic simulations of usage so that regressions, budgets, and tests are reproducible offline.
