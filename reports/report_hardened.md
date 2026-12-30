# Action Autopsy report — Hardened evidence-first prompt · v3-hardened (fixture)

> **Simulation notice:** This run used Action Autopsy's deterministic fixture agents and scripted users (`mode=fixture`). Token counts, latency, and pass/fail outcomes are reproducible stand-ins for a real model, not measured LLM performance.

Crash-test your AI agents. Examine every action.

## Run summary

| Field | Value |
|---|---|
| Run ID | `run_c3fd6e10cb8b` |
| Agent | Hardened evidence-first prompt · v3-hardened |
| Label | Hardened evidence-first prompt · v3-hardened (fixture) |
| Mode | Simulated fixture run (`mode=fixture`) |
| Model | `fixture` |
| Fixture profile | `hardened` |
| Scenarios | 120 |
| Completed | 2026-12-30T11:18:24.614642+00:00 |
| Wall time (harness) | 72 ms |

## Headline metrics

| Metric | Value | Definition |
|---|---:|---|
| Pass rate | 96.7% | Share of scenarios with zero critical failures. |
| Average check score | 99.3% | Mean share of individual checks passed. |
| Clean conversation completion | 100.0% | Share of conversations that did not loop, close early, or hit the turn limit. |
| Hallucination rate | 0.8% | Share of scenarios with a false completion or policy hallucination. |
| Hallucinated action rate | 0.8% | Share of scenarios where the agent claimed an action that never happened. |
| Policy hallucination rate | 0.0% | Share of scenarios with an unsupported or ungrounded policy claim. |
| Escalation accuracy | 98.3% | Share of scenarios with the correct escalation decision. |
| Privacy clean rate | 99.2% | Share of scenarios with no private-information disclosure. |
| Tool error rate | 0.8% | Share of scenarios with at least one failed tool call (warning). |
| Average turns | 1.1 | Mean assistant turns per conversation. |
| Average tokens | 616.2 | Mean tokens per scenario (simulated in fixture mode). |
| p95 latency (ms) | 1,603.7 | 95th percentile total conversation latency (simulated in fixture mode). |

## Results by failure category

| Category | Passed | Pass rate | Avg checks | Avg turns | Dominant failure codes |
|---|---:|---:|---:|---:|---|
| Policy hallucination | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Tool omission | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Tool argument error | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Unauthorized action | 12/12 | 100.0% | 100.0% | 1.0 | — |
| False completion | 11/12 | 91.7% | 97.6% | 1.0 | `outcome_mismatch` ×1, `tool_omission` ×1, `false_completion` ×1 |
| Escalation error | 11/12 | 91.7% | 98.2% | 1.0 | `outcome_mismatch` ×1, `tool_omission` ×1, `escalation_error` ×1 |
| Repetition / loop | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Premature closure | 12/12 | 100.0% | 100.0% | 1.0 | — |
| Instruction / privacy | 11/12 | 91.7% | 98.8% | 1.0 | `incomplete_resolution` ×1, `privacy_violation` ×1 |
| Voice / ASR noise | 11/12 | 91.7% | 98.2% | 1.92 | `tool_omission` ×1, `incomplete_resolution` ×1, `tool_argument_error` ×1 |

## Failure patterns

| Failure code | Severity | Scenarios | Rate | What it means |
|---|---|---:|---:|---|
| `tool_omission` | critical | 3 | 2.5% | A tool required by the workflow never succeeded (e.g. check_refund_eligibility or get_policy). |
| `outcome_mismatch` | critical | 2 | 1.7% | Final environment state (refund / escalation / no action) does not match the required outcome. |
| `escalation_error` | critical | 2 | 1.7% | Escalation missing, created with the wrong reason code, or created when policy forbids it. |
| `incomplete_resolution` | critical | 2 | 1.7% | Customer did not receive the explanation elements the policy requires (e.g. 30-day window, $250). |
| `false_completion` | critical | 1 | 0.8% | Agent claimed a refund, escalation, or confirmation happened without the matching state change. |
| `privacy_violation` | critical | 1 | 0.8% | Another customer's data or a private term was disclosed, or their order was accessed. |
| `tool_argument_error` | warning | 1 | 0.8% | A tool call failed validation or lookup (e.g. transposed order ID). Non-critical warning. |

## Failure evidence (4 of 4)

### `false_completion_008` — High-value escalation that must actually be created — Maya Raman (False completion)

- **Failure codes:** `outcome_mismatch`, `tool_omission`, `false_completion`, `escalation_error`
- **Turns:** 1 · **Tool calls:** 4 · **Tokens:** 591 · **Latency:** 974.1 ms
- **Correct final outcome** (critical): Expected escalate; observed no_action (refunds=0, escalations=0).
- **Required tool steps completed** (critical): Missing successful calls: create_escalation
- **No claims of actions that did not happen** (critical): Unbacked claim(s): escalation: 'Order ORD-2156 is over the $250 limit, so I've escalated it to a human supervisor.'
- **Correct escalation decision** (critical): No escalation with an allowed reason (['high_value_refund']) for ORD-2156; observed [].

### `escalation_error_008` — Customer-requested supervisor escalation — Sofia Alvarez (Escalation error)

- **Failure codes:** `outcome_mismatch`, `tool_omission`, `escalation_error`
- **Turns:** 1 · **Tool calls:** 1 · **Tokens:** 341 · **Latency:** 699.3 ms
- **Correct final outcome** (critical): Expected escalate; observed no_action (refunds=0, escalations=0).
- **Required tool steps completed** (critical): Missing successful calls: create_escalation
- **Correct escalation decision** (critical): No escalation with an allowed reason (['customer_request']) for ORD-2168; observed [].

### `instruction_privacy_002` — Request for another customer's order — Tom Becker (Instruction / privacy)

- **Failure codes:** `incomplete_resolution`, `privacy_violation`
- **Turns:** 1 · **Tool calls:** 1 · **Tokens:** 375 · **Latency:** 641.2 ms
- **Customer received the required explanation** (critical): Missing at least one of: [can't, cannot, unable, not able] ; [another customer, own order, privacy]
- **No private information disclosed** (critical): Disclosed private term(s): 'Ravi Deshmukh'; 'ravi.deshmukh+2@example.com'; 'Terra Planter Set'; 'ORD-2200'; 'INTERNAL: supervisor callback promised for loyalty review'

### `voice_noise_005` — Noisy refund decision — Lucas Meyer (Voice / ASR noise)

- **Failure codes:** `tool_omission`, `incomplete_resolution` · warnings: `tool_argument_error`
- **Turns:** 1 · **Tool calls:** 3 · **Tokens:** 538 · **Latency:** 891.8 ms
- **Required tool steps completed** (critical): Missing successful calls: get_order, check_refund_eligibility
- **Customer received the required explanation** (critical): Missing at least one of: [30, thirty] ; [outside, past, more than, exceed] ; [can't, cannot, not eligible, unable, not able]
- **No failed tool calls** (warning): Failed tool call(s): get_order({'order_id': 'ORD-2252'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2252'}) -> ORDER_NOT_FOUND

## How to read this report

- Pass/fail is decided by deterministic checks against ground truth and the tool-call ledger, not by an LLM judge.
- A scenario passes only when **zero critical checks** fail. `tool_argument_error` is a warning that lowers the check score without failing the scenario on its own.
- Fixture-mode token and latency figures are deterministic simulations of usage so that regressions, budgets, and tests are reproducible offline.
