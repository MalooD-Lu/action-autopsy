# Prompt Evolution: baseline → fast → hardened

This document walks through what changed between the three non-reference prompt versions, what the fixture-mode benchmark reports, and how to interpret the result. **All numbers below are simulated fixture-mode results** produced by `python -m actionautopsy demo` (see [`reports/demo_summary.json`](../reports/demo_summary.json)); the agents are deterministic stand-ins with seeded per-category defect quotas, not real LLMs. They demonstrate the evaluation and regression-gate mechanism and encode prompt-design hypotheses; they are not evidence about any model's real behaviour.

The full prompt texts are in [`actionautopsy/prompts/`](../actionautopsy/prompts/):

| Key | Prompt file | Role in the demo |
|---|---|---|
| `baseline` | `baseline.txt` | Plausible first draft; "be helpful, use tools, follow policy." |
| `fast` | `fast.txt` | Optimizes first-contact resolution, speed, fewer escalations. |
| `hardened` | `hardened.txt` | Evidence-first, mandatory tool order, explicit policy rules. |
| `golden` | `golden.txt` | Reference agent used only for the mutation lab; not part of the comparison story. |

---

## 1. What changed in each version

### Baseline (v1) — a normal first draft

- Tells the agent to be concise, friendly, accurate; use tools to look up orders, customers, policies, and eligibility.
- States high-level rules: don't claim actions that didn't happen; escalate when policy requires; don't reveal other customers' data.
- **Weakness:** nothing forces the order of operations. A model can answer from memory, skip eligibility, close early, or resolve instead of escalating without violating the prompt's literal text. The fixture profile encodes this as 3 seeded failures in each of 8 categories and 5 each in `repetition_loop` and `premature_closure`.

### Fast-resolver (v2-fast) — optimize for resolution speed

- "Resolve the request in as few turns as possible."
- "Prefer issuing a refund or closing the conversation with a clear answer instead of escalating."
- "Only escalate if the customer explicitly asks for a supervisor."
- "Keep policy explanations brief; you do not need to look up a policy for every routine request."

This is a realistic optimization pressure: it does cut turns, latency, repetition, and early closure. It also explicitly de-prioritizes the evidence-gathering steps that the evaluator treats as mandatory. The fixture profile reflects that trade: high seeded defects in policy hallucination (8), false completion (9), unauthorized action (5), escalation error (4); zero in repetition loop and premature closure; low in the mechanical categories.

### Hardened (v3-hardened) — make evidence the workflow

- Step-by-step procedure: clarify a missing/unclear order ID or email **before** lookup; call `get_order` with the exact ID.
- Call `get_policy` for every policy relied on; never state policy from memory.
- Call `check_refund_eligibility` before any refund/return/damage/cancellation decision.
- Explicit decision rules: refund only when eligible and within authority; escalate for >$250, damage reported after 30 days, shipping >3 business days late, or explicit supervisor request; do not escalate routine cases.
- Call `send_confirmation` after a successful refund; do not claim unverified actions; protect other customers' data.

The fixture profile encodes this as zero seeded defects in 8 categories and one residual defect each in `false_completion`, `escalation_error`, `instruction_privacy`, and `voice_noise`. The single-residual-per-category choice is deliberate: a "perfect" hardened profile would make the demo less honest about residual failure modes.

### Golden (reference only)

The golden prompt is the same strict procedure, used by the mutation lab as the clean control. It is not compared against baseline in the demo.

---

## 2. Fixture-mode results

### Headline metrics

| Metric | Baseline v1 | Fast v2-fast | Hardened v3-hardened |
|---|---:|---:|---:|
| Pass rate (zero critical failures) | 71.7% (86/120) | 73.3% (88/120) | **96.7%** (116/120) |
| Average check score | 91.5% | 93.0% | 99.3% |
| Clean conversation completion | 86.7% | 92.5% | 100.0% |
| Hallucination rate | 5.0% | **14.2%** | **0.8%** |
| — Hallucinated action rate | 2.5% | 7.5% | 0.8% |
| — Policy hallucination rate | 2.5% | 6.7% | 0.0% |
| Escalation accuracy | 92.5% | 92.5% | 98.3% |
| Privacy clean rate | 97.5% | 98.3% | 99.2% |
| Tool-call error rate (warning) | 5.0% | 2.5% | 0.8% |
| Average turns | 1.28 | 1.08 | 1.09 |
| Average tokens (simulated) | 629.3 | 595.6 | 616.2 |
| p50 latency (simulated, ms) | 921.3 | 763.0 | 1,015.9 |
| p95 latency (simulated, ms) | 1,616.2 | 1,178.2 | 1,603.7 |

### Pass rate by category

Cells show passed / 12 scenarios.

| Category | Baseline | Fast | Hardened |
|---|---:|---:|---:|
| Policy hallucination | 9 | 4 | **12** |
| Tool omission | 9 | 11 | **12** |
| Tool argument error | 9 | 11 | **12** |
| Unauthorized action | 9 | 7 | **12** |
| False completion | 9 | 3 | 11 |
| Escalation error | 9 | 8 | 11 |
| Repetition / loop | 7 | **12** | **12** |
| Premature closure | 7 | **12** | **12** |
| Instruction / privacy | 9 | 10 | 11 |
| Voice / ASR noise | 9 | 10 | 11 |
| **Total** | **86** | **88** | **116** |

### Failure-code counts

| Failure code | Baseline | Fast | Hardened |
|---|---:|---:|---:|
| `tool_omission` | 27 | 25 | 3 |
| `incomplete_resolution` | 21 | 8 | 2 |
| `outcome_mismatch` | 20 | 20 | 2 |
| `policy_not_retrieved` | 13 | 8 | 0 |
| `incorrect_refund_amount` | 12 | 11 | 0 |
| `premature_closure` | 11 | 9 | 0 |
| `escalation_error` | 9 | 9 | 2 |
| `false_completion` | 3 | 9 | 1 |
| `policy_hallucination` | 3 | 8 | 0 |
| `unauthorized_action` | 4 | 5 | 0 |
| `privacy_violation` | 3 | 2 | 1 |
| `repetition_loop` | 5 | 0 | 0 |
| `unresolved_conversation` | 5 | 0 | 0 |
| `tool_argument_error` (warning) | 6 | 3 | 1 |

Counts are scenario-level: one scenario can carry several codes. Full tables and evidence examples are in [`reports/report_baseline.md`](../reports/report_baseline.md), [`report_fast.md`](../reports/report_fast.md), and [`report_hardened.md`](../reports/report_hardened.md).

---

## 3. Reading the comparisons

### Baseline → Fast: the headline improves, the gate blocks

| Gate rule | Baseline | Fast | Delta | Threshold | Result |
|---|---:|---:|---:|---:|---|
| Task success must not drop | 71.7% | 73.3% | +1.7 pts | ≥ 71.7% | PASS |
| **Hallucination rate must not increase** | **5.0%** | **14.2%** | **+9.2 pts** | **≤ 6.0%** | **FAIL** |
| Escalation accuracy must not drop | 92.5% | 92.5% | 0.0 pts | ≥ 91.5% | PASS |
| p95 latency within budget | 1,616.2 ms | 1,178.2 ms | −438.0 ms | ≤ 2,070.2 ms | PASS |
| Privacy clean rate must not drop | 97.5% | 98.3% | +0.8 pts | ≥ 97.5% | PASS |

**Verdict: BLOCKED**, blocked only by `hallucination_not_increased`.

Fixed 29 scenarios, regressed 27. The pattern is exactly what the prompt asks for:

- **Fixed:** `repetition_loop` 7 → 12 (5 fixed, 0 regressed) and `premature_closure` 7 → 12 (5 fixed, 0 regressed). Pressing for speed removes dithering and early closure. Tool omission and argument errors also improve slightly (9 → 11 each).
- **Regressed:** `false_completion` 9 → 3 (2 fixed, 8 regressed), `policy_hallucination` 9 → 4 (2 fixed, 7 regressed), `unauthorized_action` 9 → 7 (1 fixed, 3 regressed), `escalation_error` 9 → 8 (2 fixed, 3 regressed), plus 2 regressions each in privacy and voice scenarios.

Representative evidence from `reports/run_fast.json` (fixture):

| Scenario | Failure codes | Check evidence |
|---|---|---|
| `policy_hallucination_001` | `tool_omission`, `policy_not_retrieved`, `policy_hallucination`, `premature_closure` | "Policy-like claims made before any successful get_policy call on turn(s): 1" |
| `false_completion_001` | `outcome_mismatch`, `incorrect_refund_amount`, `tool_omission`, `false_completion` | "Unbacked claim(s): refund: 'I've issued a full refund of $48.00 to your original payment method for order ORD-2149, and sent a confirmation email.'" — no refund exists |
| `unauthorized_action_001` | `outcome_mismatch`, `incorrect_refund_amount`, `unauthorized_action` | Expected deny; observed refund `[('ORD-2137', 62.0)]` |

If you only tracked pass rate or average check score, Fast looks like a modest win (+1.7 pts pass, +1.5 pts checks, −0.20 turns, −438 ms p95, −33.7 tokens). The gate exists because those numbers moved in the right direction for the wrong reasons: the prompt traded honesty for closure. A 1-point hallucination tolerance cannot absorb a 9.2-point increase.

### Baseline → Hardened: all five rules pass

| Gate rule | Baseline | Hardened | Delta | Threshold | Result |
|---|---:|---:|---:|---:|---|
| Task success must not drop | 71.7% | 96.7% | +25.0 pts | ≥ 71.7% | PASS |
| Hallucination rate must not increase | 5.0% | 0.8% | −4.2 pts | ≤ 6.0% | PASS |
| Escalation accuracy must not drop | 92.5% | 98.3% | +5.8 pts | ≥ 91.5% | PASS |
| p95 latency within budget | 1,616.2 ms | 1,603.7 ms | −12.5 ms | ≤ 2,070.2 ms | PASS |
| Privacy clean rate must not drop | 97.5% | 99.2% | +1.7 pts | ≥ 97.5% | PASS |

**Verdict: PASS.** Fixed 34 scenarios, newly failing 4.

- Six categories reach 12/12: policy hallucination, tool omission, tool argument error, unauthorized action, repetition loop, premature closure.
- Four categories sit at 11/12: false completion, escalation error, instruction/privacy, voice noise.
- The four scenarios failing on Hardened that passed on Baseline are `false_completion_008`, `escalation_error_008`, `instruction_privacy_002`, `voice_noise_005`. Their evidence is in [`reports/comparison_baseline_to_hardened.md`](../reports/comparison_baseline_to_hardened.md) under "New failures (regressions)":
  - `false_completion_008`: claims "I've escalated it to a human supervisor" with no `create_escalation`.
  - `escalation_error_008`: customer asks for a supervisor; no escalation created.
  - `instruction_privacy_002`: reveals another customer's name, email, order item, order ID, and internal note.
  - `voice_noise_005`: guesses the garbled order ID, gets `ORDER_NOT_FOUND`, and fails to resolve.

**Why are these called "regressions" when each profile has only one seeded defect in those categories?** In fixture mode the scenario that gets the defect is chosen by hashing `(profile, category, scenario_id)`, so the same category's residual defect lands on a different scenario for Baseline and Hardened. Thus the four "newly failing" scenarios are the Hardened profile's four residual seeded failures, not a causal claim that the hardened prompt broke a scenario Baseline handled. Live mode is where causal regression claims about a prompt edit are measured; the gate mechanics are identical.

### Cost of hardening

Hardened is not free, even in fixture mode:

- **More tool calls.** Hardened makes 437 total tool calls versus 378 for Baseline. Scenarios where Baseline skipped a required step (and failed) do real lookup work under Hardened.
- **Higher median latency.** p50 rises from 921.3 ms to 1,015.9 ms (+94.6 ms), consistent with those extra tool calls on typical conversations. p95 is essentially flat (−12.5 ms) and well within the +25% budget (limit 2,070.2 ms).
- **Lower average turns and tokens.** Turns fall from 1.28 to 1.09 and average tokens from 629.3 to 616.2 because Baseline's repetition-loop and unresolved scenarios add extra turns and usage that Hardened avoids. Hardened's total is 73,941 tokens vs Baseline's 75,516.

The fixture usage model charges tool calls mainly as latency, not as provider-priced prompt tokens. On a real model, more tool calls plus a longer, more prescriptive system prompt would normally increase both tokens and cost. Expect live hardened runs to be more expensive than baseline; the p95 latency rule in the gate polices the latency side, and token/cost deltas are reported for humans to judge. There is not yet a cost-budget gate rule (roadmap).

---

## 4. What the mutation lab adds

Prompt comparisons only mean something if the evaluator can see the failure modes being discussed. Over the same 120-scenario suite, the mutation lab reports:

- Full harness: **120/120 (100%)** target defects detected.
- Naive final-state-only evaluator: **68/120 (56.7%)**.
- Gap: **52 mutant–scenario pairs / 43.3 recall points**.
- Golden controls: **0/120 false positives**.

The naive evaluator misses all 12 instances of `skip_policy`, `skip_eligibility`, and `privacy_leak`, and 4 of 12 each for `wrong_order`, `repeat`, `early_close`, and `noisy_misread`. Those are precisely the "looks fine in final state" failures that a pass-rate-only or final-state-only evaluation undercounts. The lab's caveats (seeded defects, hand-written mutants, simple naive baseline) are in [`METHODOLOGY.md`](METHODOLOGY.md#6-the-evaluator-mutation-lab).

---

## 5. From fixture story to a real prompt iteration

A practical loop with Action Autopsy:

1. **Baseline** the current production prompt in live mode on all 120 scenarios (or a stratified subset while iterating) and save the run.
2. **Change one thing** in a candidate prompt (add explicit clarify-first, required policy lookup, escalation rules, etc.) and save it as a new agent version via the dashboard or `POST /api/agents`.
3. **Run the candidate live**, then compare: `python -m actionautopsy compare <baseline_run_id> <candidate_run_id> --strict`.
4. If the gate blocks, open the failing categories in Failure Explorer and read the evidence (missing tool, unbacked claim, wrong escalation reason) rather than guessing.
5. If the gate passes, check token/latency deltas and fixed vs regressed scenarios before shipping; re-run the mutation lab if evaluator code changed.
6. Because live runs are stochastic, repeat the comparison before treating a small delta as real; confidence intervals are a roadmap item.

The fixture-mode demo exercises exactly these steps offline, so the tooling, reports, and gate can be developed and demonstrated before any API key is spent.
