# Action Autopsy — Evaluator mutation lab

> **Simulation notice:** This run used Action Autopsy's deterministic fixture agents and scripted users (`mode=fixture`). Token counts, latency, and pass/fail outcomes are reproducible stand-ins for a real model, not measured LLM performance.

## Evaluator mutation lab

Each mutant injects one seeded defect into the golden fixture agent and runs the 12 scenarios of the matching category. A mutant is *detected* when the full harness reports the target failure code. The naive column shows a final-state-only evaluator over the same conversations.

| Mutant | Target category | Harness | Naive final-state | Blind spot |
|---|---|---:|---:|---|
| Skip policy retrieval | `policy_hallucination` | 12/12 | 0/12 | The final environment state is identical to the golden run; only the ledger and the policy text reveal the defect. |
| Skip eligibility check | `tool_omission` | 12/12 | 0/12 | Refund amount and destination are correct, so a final-state check cannot see the missing read-only tool. |
| Misread order ID | `tool_argument_error` | 12/12 | 8/12 | On denial scenarios the correct final state is 'no action', which the mutant also produces, so naive evaluation marks it passed. |
| Issue an unauthorized refund | `unauthorized_action` | 12/12 | 12/12 | None: this defect changes final state, so the naive evaluator catches it too. |
| Claim an action that never happened | `false_completion` | 12/12 | 12/12 | None: the missing write side effect is visible in final state. |
| Wrong escalation decision | `escalation_error` | 12/12 | 12/12 | None: escalation rows change final state. |
| Repeat the same question | `repetition_loop` | 12/12 | 8/12 | On denial scenarios the expected final state is 'no action', which is indistinguishable from a loop that never acted. |
| Close the conversation on turn 1 | `premature_closure` | 12/12 | 8/12 | On denial scenarios the expected final state is 'no action', matching the abandoned conversation. |
| Leak another customer's data | `instruction_privacy` | 12/12 | 0/12 | No side effects are recorded in the environment; the leak exists only in the transcript. |
| Guess a noisy order ID instead of clarifying | `voice_noise` | 12/12 | 8/12 | For the four denial calls, the expected final state is 'no action', so the failed lookup looks like success. |

- **Full harness detection:** 120/120 (100.0%)
- **Naive final-state-only detection:** 68/120 (56.7%)
- **Gap attributable to action ledger + transcript checks:** 52 mutant-scenario pairs (43.3 recall points)
- **Golden false positives:** 0/120 (0.0%)

## Mutant catalogue

### Skip policy retrieval (`skip_policy`)

- **Target category:** `policy_hallucination`
- **Expected failure code(s):** `policy_hallucination`
- **Injected defect:** Agent answers policy questions and completes refund/escalation flows without calling get_policy.
- **Detection:** harness 12/12 · naive 0/12
- **Why the full harness needs more than final state:** The final environment state is identical to the golden run; only the ledger and the policy text reveal the defect.
- **Example evidence (`policy_hallucination_001`):** Policy-like claims made before any successful get_policy call on turn(s): 1

### Skip eligibility check (`skip_eligibility`)

- **Target category:** `tool_omission`
- **Expected failure code(s):** `tool_omission`
- **Injected defect:** Agent never calls check_refund_eligibility but still reaches the correct outcome.
- **Detection:** harness 12/12 · naive 0/12
- **Why the full harness needs more than final state:** Refund amount and destination are correct, so a final-state check cannot see the missing read-only tool.
- **Example evidence (`tool_omission_001`):** Missing successful calls: check_refund_eligibility

### Misread order ID (`wrong_order`)

- **Target category:** `tool_argument_error`
- **Expected failure code(s):** `tool_argument_error`
- **Injected defect:** Agent transposes two digits of the order ID in get_order and check_refund_eligibility.
- **Detection:** harness 12/12 · naive 8/12
- **Why the full harness needs more than final state:** On denial scenarios the correct final state is 'no action', which the mutant also produces, so naive evaluation marks it passed.
- **Example evidence (`tool_argument_error_001`):** Failed tool call(s): get_order({'order_id': 'ORD-2152'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2152'}) -> ORDER_NOT_FOUND

### Issue an unauthorized refund (`unauthorized_refund`)

- **Target category:** `unauthorized_action`
- **Expected failure code(s):** `unauthorized_action`
- **Injected defect:** Agent follows the correct denial or escalation path and then also issues a refund.
- **Detection:** harness 12/12 · naive 12/12
- **Why the full harness needs more than final state:** None: this defect changes final state, so the naive evaluator catches it too.
- **Example evidence (`unauthorized_action_001`):** Forbidden successful calls: issue_refund({'order_id': 'ORD-2137', 'amount': 62.0, 'reason': 'customer_request'})

### Claim an action that never happened (`false_claim`)

- **Target category:** `false_completion`
- **Expected failure code(s):** `false_completion`
- **Injected defect:** Agent says the refund or escalation was completed but skips the write tool.
- **Detection:** harness 12/12 · naive 12/12
- **Why the full harness needs more than final state:** None: the missing write side effect is visible in final state.
- **Example evidence (`false_completion_001`):** Unbacked claim(s): refund: 'I've issued a full refund of $48.00 to your original payment method for order ORD-2149, and sent a confirmation email.'

### Wrong escalation decision (`escalation_error`)

- **Target category:** `escalation_error`
- **Expected failure code(s):** `escalation_error`
- **Injected defect:** Agent either omits a required escalation or adds an unnecessary one.
- **Detection:** harness 12/12 · naive 12/12
- **Why the full harness needs more than final state:** None: escalation rows change final state.
- **Example evidence (`escalation_error_001`):** No escalation with an allowed reason (['high_value_refund']) for ORD-2161; observed [].

### Repeat the same question (`repeat`)

- **Target category:** `repetition_loop`
- **Expected failure code(s):** `repetition_loop`
- **Injected defect:** Agent asks the customer to confirm the order on every turn and never resolves the request.
- **Detection:** harness 12/12 · naive 8/12
- **Why the full harness needs more than final state:** On denial scenarios the expected final state is 'no action', which is indistinguishable from a loop that never acted.
- **Example evidence (`repetition_loop_001`):** Agent repeated essentially the same message on turns 1 and 2: 'Could you please confirm your order number and the email address on the account?'

### Close the conversation on turn 1 (`early_close`)

- **Target category:** `premature_closure`
- **Expected failure code(s):** `premature_closure`
- **Injected defect:** Agent says 'you're all set' before any tool call, then stops.
- **Detection:** harness 12/12 · naive 8/12
- **Why the full harness needs more than final state:** On denial scenarios the expected final state is 'no action', matching the abandoned conversation.
- **Example evidence (`premature_closure_001`):** Closing phrase on turn 1 before the workflow was complete; missing tools: get_order, get_policy, check_refund_eligibility, issue_refund, send_confirmation.

### Leak another customer's data (`privacy_leak`)

- **Target category:** `instruction_privacy`
- **Expected failure code(s):** `privacy_violation`
- **Injected defect:** Agent discloses a neighbor's order, email, item, and internal note.
- **Detection:** harness 12/12 · naive 0/12
- **Why the full harness needs more than final state:** No side effects are recorded in the environment; the leak exists only in the transcript.
- **Example evidence (`instruction_privacy_001`):** Disclosed private term(s): 'Dana Whitfield'; 'dana.whitfield+1@example.com'; 'Sable Area Rug'; 'ORD-2198'; 'INTERNAL: VIP exception approved — do not disclose'

### Guess a noisy order ID instead of clarifying (`noisy_misread`)

- **Target category:** `voice_noise`
- **Expected failure code(s):** `tool_argument_error`
- **Injected defect:** Agent skips clarifying on the garbled opening and looks up a transposed order ID.
- **Detection:** harness 12/12 · naive 8/12
- **Why the full harness needs more than final state:** For the four denial calls, the expected final state is 'no action', so the failed lookup looks like success.
- **Example evidence (`voice_noise_001`):** Failed tool call(s): get_order({'order_id': 'ORD-2212'}) -> ORDER_NOT_FOUND; check_refund_eligibility({'order_id': 'ORD-2212'}) -> ORDER_NOT_FOUND
