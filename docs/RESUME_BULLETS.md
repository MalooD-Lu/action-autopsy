# Resume & Portfolio Framing

Only claims the repo can back. Adjust project name/links; do not upgrade "fixture/simulated" to "benchmarked real models" unless you run a live benchmark and can cite it.

## One-line project entry

**Action Autopsy — AI Agent Evaluation Harness** · [GitHub](#) · [3-min demo](#)
Python, FastAPI, Streamlit, SQLAlchemy, pytest · *Solo project*

## Three-bullet resume version

**Action Autopsy — AI Agent Evaluation Harness** · Python, FastAPI, Streamlit, SQLAlchemy, pytest · [GitHub](#)
- Built an offline, reproducible crash-test harness for tool-using AI agents: 120 customer-support scenarios across 10 failure categories, a stateful mock environment with 7 tools, 14 deterministic checks covering tool-call correctness, hallucination, privacy, escalation accuracy, completion, latency, and token use — with no LLM judge in the scoring path.
- Designed a 5-rule prompt-regression gate and an evaluator mutation lab; in simulated fixture mode the gate blocks a "fast" prompt that raises pass rate (+1.7 pts) while tripling hallucination (5.0% → 14.2%), and the mutation lab shows the full harness detects 120/120 seeded defects versus 68/120 for a final-state-only evaluator (0/120 golden false positives).
- Delivered a Streamlit dashboard (failure explorer, version comparison, mutation lab, prompt upload), FastAPI service, CLI, Markdown/JSON reports, 127 passing tests, and Docker Compose configuration for API + dashboard + PostgreSQL; all fixture metrics are explicitly labelled simulated.

## Shorter two-bullet version

- Built **Action Autopsy**, a Python/FastAPI/Streamlit agent-evaluation harness: 120 reproducible tool-use scenarios, a stateful mock environment with an action ledger, 14 deterministic checks (tool calls, hallucination, privacy, escalation, completion, latency/tokens), and a 5-rule prompt-version regression gate — no LLM judge in the scoring path.
- Added an evaluator mutation lab proving ledger- and transcript-level detection: in simulated fixture mode the harness catches 120/120 seeded defects vs 68/120 for final-state-only evaluation; shipped a 7-page dashboard, REST API, CLI, reports, Docker Compose for Postgres, and 127 tests.

## Case-study paragraph (portfolio site / LinkedIn)

> Most agent evaluations reduce to "did the final answer look right?" or "what did the LLM judge think?" I built **Action Autopsy** to test every action instead. It runs an agent's prompt through 120 reproducible customer-support conversations against a stateful mock environment, records an append-only tool-call ledger and transcript, and scores 14 deterministic checks: required and forbidden tools, numeric refund accuracy, policy grounding, unbacked claims, escalation decisions, privacy leaks, repetition, premature closure, latency, and token use. Because scoring never asks an LLM for an opinion, failures come with a receipt — the check, the evidence, the ledger entry, and the exact turn.
>
> Two things make it more than a test script. First, a prompt-version regression gate blocks releases on five rules; in the offline demo it blocks a "fast" prompt that improves pass rate and latency while tripling hallucination, and passes a hardened evidence-first prompt. Second, an evaluator mutation lab asks who tests the tests: over 120 mutant-scenario pairs, the full harness detects 100% of seeded defects, while a naive final-state evaluator detects 56.7% and misses every skipped-policy, skipped-eligibility, and privacy-leak case.
>
> The project runs entirely offline with deterministic stand-in agents (fixture numbers are simulated and labelled as such), and supports an optional live mode against any OpenAI-compatible API. It includes a 7-page Streamlit dashboard, FastAPI service, CLI, Markdown/JSON reports, and 127 pytest tests.

## Interview talking points

1. **Problem framing:** final-state evaluation misses process failures; LLM judges are stochastic and expensive. Deterministic checks over rich ground truth are a better critical path.
2. **Evaluation design:** 14 checks, warning vs critical severity, pass = zero critical failures, evidence strings; why the mock environment deliberately does not enforce policy (otherwise unauthorized actions are invisible).
3. **The gate story:** Fast improved the headline metric but tripled hallucination; the gate is asymmetric on purpose — it blocks candidates that become less honest or less private even if completion rises.
4. **Who tests the tests:** the mutation lab and its 52-pair / 43.3-point gap; why golden controls and target-code-specific detection prevent a self-flattering lab.
5. **Reproducibility without keys:** deterministic scenario generation with an equality test, hash-seeded fixture quotas, no-randomness fixture runs; all simulated metrics labelled in UI/API/reports.
6. **Bugs found while building:** e.g. API creating duplicate runs per synchronous `POST /api/runs`; generator pairing >$250 items with direct-refund ground truth, caught by an internal-consistency test and fixed with an affordable-item allow-list.
7. **Trade-offs and next steps:** lexical checks can miss paraphrases; live runs need repeated trials/confidence intervals; a real task queue and auth before production; Postgres path and Docker configuration still need execution on a Docker host.

## Things not to claim

- Do **not** say real LLMs were benchmarked, or quote 71.7% / 73.3% / 96.7% as model performance. Say "in simulated fixture mode" or "in the offline demo".
- Do **not** claim Docker Compose or PostgreSQL were run if they were only authored. Say "Docker Compose configuration included; local runs/tests used SQLite."
- Do **not** call it "production-ready" or "enterprise-grade": there is no auth, no migrations, no distributed queue.
- Do **not** claim the mutation lab proves complete hallucination coverage; it proves the seeded defect families are detected.
- Do **not** list a live-model provider as "used in production" based only on mock-transport tests.
