# Demo Script (3 minutes)

A tight walkthrough for a recruiter screen, hiring-manager chat, or portfolio video. Every number quoted here is from the **fixture-mode, simulated** demo in [`reports/`](../reports/); say "simulated" out loud at least once.

## Before you start (one time)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

python -X utf8 -m actionautopsy demo
python -m actionautopsy serve-dashboard      # leave this running; open http://localhost:8501
```

Optional second terminal for the API:

```bash
python -m actionautopsy serve-api            # open http://127.0.0.1:8000/docs
```

Preflight check: the dashboard sidebar should show the demo runs (`Baseline support agent · v1 (fixture)`, `Fast-resolver prompt · v2-fast (fixture)`, `Hardened evidence-first prompt · v3-hardened (fixture)`) and a saved mutation lab. If `actionautopsy.db` was deleted, run `python -X utf8 -m actionautopsy demo` first.

## The 3-minute path

### 0:00–0:25 — Frame the problem (Overview & Run)

Open on **Overview & Run**.

> "This is Action Autopsy. Teams evaluate AI agents by reading the final answer, or by asking another LLM to grade it. That misses the failures that matter in tool-using agents: a refund that was promised but never issued, a policy never looked up, a leaked internal note. Action Autopsy crash-tests an agent across 120 customer-support scenarios and examines every action — the tool calls, the transcript, and the final state — with deterministic checks, no LLM judge."

Point at the header badges: **120 scenarios · 10 failure categories · Offline fixture mode · simulated metrics**. Say plainly: "Fixture mode uses deterministic stand-in agents so the demo runs offline in about a second; tokens and latency are simulated. Live mode swaps in a real model through an OpenAI-compatible API."

### 0:25–0:50 — Show the headline and the trap (Overview & Run)

In the run picker choose **Hardened evidence-first prompt · v3-hardened (fixture)**.

> "Hardened passes 96.7% of scenarios with 0.8% hallucination, 100% clean completion, and 98.3% escalation accuracy. Baseline is at 71.7% with 5% hallucination."

Then switch the picker to **Fast-resolver prompt · v2-fast (fixture)**.

> "Here's the trap. Fast looks better on the headline: pass rate ticks up to 73.3%, completion goes from 86.7% to 92.5%, turns and p95 latency drop. But hallucination jumps from 5% to 14.2% — it promises refunds it never issues and skips policy lookups to close faster."

Optional: scroll to the **Pass rate by category** and **Failure codes across scenarios** charts; point at `false_completion` going from 3 baseline scenarios to 9.

### 0:50–1:35 — Open one failure and read the receipt (Failure Explorer)

Click **Explore failures →** (or **Failure Explorer** in the sidebar). Select the **Fast** run. Keep **Only failures** on and pick `false_completion_001 — Refund that must actually be issued — Omar Haddad`.

> "This is the receipt. The agent said: 'I've issued a full refund of $48.00 ... and sent a confirmation email.' The environment shows no refund. The check is deterministic — it compares the claim against the actual state."

Walk the tabs:

1. **Checks & evidence** — point at the failing row "No claims of actions that did not happen" and its evidence.
2. **Action ledger** — show there is no `issue_refund` entry and the final state has no refunds.
3. **Conversation transcript** — show the customer's message and the agent's unbacked claim.

> "Every failure has evidence, a category, a failure code, and the exact turn and tool ledger behind it. This is what you show an engineer or a model owner."

### 1:35–2:05 — Block the release (Compare Versions)

Go to **Compare Versions**. Set Baseline to **Baseline support agent · v1**, Candidate to **Fast-resolver prompt · v2-fast**.

> "The prompt-version gate has five rules: task success, hallucination, escalation accuracy, p95 latency budget, and privacy. Fast passes four. It is blocked by hallucination: 5% to 14.2% against a one-point tolerance. Fixed 29 scenarios, regressed 27. The regressions are clustered exactly where the prompt told the model to skip verification and avoid escalation."

Point at the red **BLOCKED** verdict and the "New failures introduced by the candidate" table. Then switch Candidate to **Hardened**:

> "Hardened passes all five rules: success plus 25 points, hallucination down to 0.8%, escalation accuracy up, privacy up, latency flat. It still has four residual failures — it's not presented as perfect."

### 2:05–2:35 — Show the evaluator is tested too (Mutation Lab)

Go to **Mutation Lab**. Ensure the saved lab is selected.

> "A benchmark is only useful if the checks actually fire. So we test the evaluator. We inject 10 known defects into the golden agent — skipping policy lookup, skipping eligibility, leaking another customer's data, guessing a noisy order ID — and run them over 120 mutant-scenario pairs. The full harness catches 120 out of 120. A naive evaluator that only checks final state catches 68 — 56.7%. It misses every skip-policy, skip-eligibility, and privacy leak. Golden controls produce zero false positives."

Choose a mutant such as **Skip policy retrieval** in **Mutant detail** to show the naive blind spot and the harness evidence examples.

### 2:35–3:00 — Close with the product and the honest limits

Go to **Agent Prompts** briefly to show the four built-in prompts, the prompt viewer, and the upload/paste form.

> "You can define or upload your own prompt version, run all 120 scenarios or a category subset in fixture or live mode, download Markdown and JSON reports, and call the same thing through the FastAPI API or CLI. The repo includes reports, 127 tests, Docker Compose with Postgres, and the methodology docs. The honest caveat: fixture numbers are simulated and demonstrate the harness and prompt hypotheses; they aren't a real-model benchmark. Live mode is implemented and tested against a mock transport, and I'll run it on a real model once a key is configured."

## If someone asks to see it run live

```bash
# In the dashboard: choose a custom or built-in agent, Execution mode = Live model, Smoke test (12) first.
# Or CLI (needs ACTIONAUTOPSY_API_KEY):
python -m actionautopsy run --agent hardened --mode live --limit 12 --report reports/live_hardened_12.md
```

Be explicit: a live run uses real tokens and latency, and the customer is an LLM simulator, so runs vary. Do not compare a 12-scenario live run's pass rate to the fixture 120-scenario numbers.

## Q&A cheat sheet

| Question | Short answer |
|---|---|
| "Do you use an LLM as a judge?" | No. Scoring is 14 deterministic checks over ground truth, transcript, retrieved policy IDs, and the tool ledger. Live mode uses an LLM only as the customer simulator. |
| "Are these real model numbers?" | No — fixture mode is simulated and labelled. It validates the harness, gate, and mutation lab; live mode is implemented for a real key. |
| "Why not just check final state?" | The mutation lab measures the gap: 68/120 vs 120/120. Final state can't see skipped policy lookups, skipped eligibility checks, or transcript-only privacy leaks. |
| "Why does the mock environment allow policy-violating refunds?" | So unauthorized actions are observable. If the environment silently blocked them, the evaluator could never score policy compliance. |
| "What's the weakest part?" | Lexical explanation/claim checks can miss paraphrases; fixture quotas are hand-set; no statistical significance testing for live runs yet; Docker/Postgres path not executed locally. All listed in the README. |
| "How would you extend it?" | Add scenarios/ground truth and tools for a new domain; the runner, checks, gate, mutation lab, DB, and interfaces are domain-agnostic. |
| "What did you actually run?" | Fixture demo, 127 pytest tests, Streamlit AppTest smoke tests, FastAPI TestClient tests, and mock-transport live-mode tests on SQLite. Docker was not installed in the build environment. |

## Backup if the dashboard will not start

Everything in the demo is available from the CLI and files:

```bash
python -X utf8 -m actionautopsy demo
Get-Content reports/demo_summary.json          # headline numbers
Get-Content reports/comparison_baseline_to_fast.md
Get-Content reports/comparison_baseline_to_hardened.md
Get-Content reports/mutation_lab.md
python -X utf8 -m pytest -q                    # test suite
```

If Streamlit is blocked by a firewall or port conflict, try `python -m actionautopsy serve-dashboard --port 8502`. The dashboard requires no API server; both interfaces only need the SQLite file written by `demo`.
