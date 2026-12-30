# Action Autopsy

**Crash-test your AI agents. Examine every action.**

Action Autopsy is a crash-test simulator for tool-using AI agents. Define an agent prompt, run it through 120 reproducible customer-support conversations against a stateful mock environment, and get a deterministic verdict on **every action** — not just the final answer. When a run fails, you get a receipt: the exact check, the evidence, the tool-call ledger entry, and the turn where things went wrong. When you change the prompt, a regression gate blocks the release if quality, honesty, privacy, or latency moves in the wrong direction.

No API keys are required. The default **fixture mode** runs offline with deterministic stand-in agents, scripted customers, and seeded defects, so the whole stack — benchmark, evaluators, reports, regression gate, mutation lab, tests — is reproducible at zero cost. **Live mode** is optional and runs a real prompt against any OpenAI-compatible model.

![Action Autopsy architecture](docs/architecture.svg)

> **Honesty note (read this first):** Fixture-mode numbers are *simulated*: the agents are deterministic stand-ins and tokens/latency are synthetic. They test the harness and demonstrate the prompt-design hypotheses; they are **not** measurements of a real LLM. Every fixture report says so. Live mode produces real measured metrics.

---

## What the demo shows (fixture mode, simulated)

`python -m actionautopsy demo` runs three prompt versions over all 120 scenarios, compares each against the baseline, runs the evaluator mutation lab, and writes the artifacts in [`reports/`](reports/).

| Metric | Baseline `v1` | Fast-resolver `v2-fast` | Hardened `v3-hardened` |
|---|---:|---:|---:|
| Pass rate (zero critical failures) | 71.7% (86/120) | 73.3% (88/120) | **96.7%** (116/120) |
| Average check score | 91.5% | 93.0% | 99.3% |
| Clean conversation completion | 86.7% | 92.5% | 100.0% |
| **Hallucination rate** (false action + policy) | 5.0% | **14.2%** | **0.8%** |
| — Hallucinated action rate | 2.5% | 7.5% | 0.8% |
| — Policy hallucination rate | 2.5% | 6.7% | 0.0% |
| Escalation accuracy | 92.5% | 92.5% | 98.3% |
| Privacy clean rate | 97.5% | 98.3% | 99.2% |
| Tool-call error rate (warning) | 5.0% | 2.5% | 0.8% |
| Average turns | 1.28 | 1.08 | 1.09 |
| p95 latency (simulated, ms) | 1,616.2 | 1,178.2 | 1,603.7 |

**The story in one line:** the "fast" prompt looks better on the headline metric — higher pass rate, fewer turns, lower latency, more conversations resolved — but it hallucinates almost **3× more often** (5.0% → 14.2%), including refunds it was never allowed to issue. The regression gate catches exactly that:

| Comparison | Gate verdict | Scenarios fixed | Scenarios regressed | Why |
|---|---|---:|---:|---|
| Baseline → Fast | **BLOCKED** | 29 | 27 | `hallucination_rate` 5.0% → 14.2% (tolerance 1 pt) |
| Baseline → Hardened | **PASS** | 34 | 4 | All five rules pass: success ↑, hallucination ↓, escalation ↑, latency within budget, privacy ↑ |

Hardened is not presented as perfect: it still has 4 seeded residual failures (a false claim, a mis-escalation, a privacy leak, and a noisy voice scenario) to keep the benchmark honest.

### Who tests the tests?

An evaluator that only checks whether the final state looks right will miss a policy lookup that never happened, a "refund issued!" claim with no refund, or a leaked internal note. Action Autopsy's **mutation lab** injects 10 known defects into the golden agent and compares two evaluators over 120 mutant–scenario pairs:

| Evaluator | Detected | Recall |
|---|---:|---:|
| Full harness (ledger + transcript + retrieved policies + state) | **120/120** | **100.0%** |
| Naive final-state-only evaluator | 68/120 | 56.7% |
| **Gap** | **+52 pairs** | **+43.3 pts** |

Naive detection by mutant: `skip_policy` 0/12, `skip_eligibility` 0/12, `privacy_leak` 0/12, `wrong_order` 8/12, `repeat` 8/12, `early_close` 8/12, `noisy_misread` 8/12, and the three defects visible in final state 12/12 each. Golden controls produce **0/120 false positives**. See [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md#6-the-evaluator-mutation-lab) for the design and honest caveats.

---

## Quickstart (offline, no keys)

Requirements: Python 3.11+ (tested on 3.14 on Windows). Optional: Docker for the containerized PostgreSQL setup.

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -r requirements-dev.txt

# 1. Full reproducible demo (~1 second of harness time; writes reports/)
python -X utf8 -m actionautopsy demo

# 2. Explore it in the dashboard
python -m actionautopsy serve-dashboard      # http://localhost:8501

# 3. Or start the API
python -m actionautopsy serve-api            # http://127.0.0.1:8000/docs
```

`python -X utf8` is only needed on legacy Windows consoles for the em dashes and arrows in CLI output.

The demo prints the summary above and writes:

| File | What it is |
|---|---|
| [`reports/demo_summary.json`](reports/demo_summary.json) | Machine-readable headline results, gates, and mutation-lab table |
| [`reports/report_baseline.md`](reports/report_baseline.md), `report_fast.md`, `report_hardened.md` | Per-run reports: metrics, category breakdown, failure codes, evidence bundles |
| [`reports/comparison_baseline_to_fast.md`](reports/comparison_baseline_to_fast.md) | Blocked release-gate report (the interesting one) |
| [`reports/comparison_baseline_to_hardened.md`](reports/comparison_baseline_to_hardened.md) | Passing release-gate report with mutation-lab section |
| [`reports/mutation_lab.md`](reports/mutation_lab.md) / `.json` | Mutation lab report and raw data |
| `reports/run_*.json` | Full run payloads (all checks, transcripts, ledgers, snapshots) |

The local database defaults to SQLite at `actionautopsy.db` in the working directory (git-ignored).

### CLI cheat sheet

```bash
python -m actionautopsy seed                              # create schema, seed 4 built-in prompt versions
python -m actionautopsy run --agent hardened              # run all 120 scenarios (fixture)
python -m actionautopsy run --agent baseline --limit 24 --report out.md --json out.json
python -m actionautopsy run --agent golden --category voice_noise,instruction_privacy
python -m actionautopsy run --agent hardened --mode live --limit 10      # needs a provider key
python -m actionautopsy list-agents
python -m actionautopsy list-runs
python -m actionautopsy compare <baseline_run_id> <candidate_run_id> --strict
python -m actionautopsy mutation-lab --report reports/mutation_lab.md
python -m actionautopsy report <run_id> --baseline <baseline_run_id> --mutation-lab --out report.md
```

`compare --strict` and `mutation-lab --strict` exit non-zero when the gate is blocked or the lab is unhealthy, so they can be wired into CI.

---

## What you can do in the product

1. **Define or upload an agent prompt and workflow.** Four built-in prompt versions ship in the repo; add your own from the dashboard's *Agent Prompts* page (paste or upload `.txt`/`.md`), the API (`POST /api/agents`), or the CLI. Custom prompts are versioned as agents. In fixture mode a custom prompt is mapped to a labelled deterministic stand-in profile; in live mode the actual prompt text is sent to the model.
2. **Run 120 generated, reproducible scenarios.** 10 failure categories × 12 scenarios, each with a deterministic world state, opening message, scripted user follow-ups, and machine-checkable ground truth.
3. **Simulate the customer conversation.** Fixture mode uses scripted customers; live mode uses an LLM persona with a `[[DONE]]` sentinel. A stateful mock environment exposes 7 tools and records an action ledger.
4. **Evaluate with deterministic multi-criteria checks** — 14 checks per scenario, covering tool-call correctness, hallucination, instruction adherence, completion, escalation accuracy, privacy, latency, and token usage.
5. **Analyse failure patterns** by category, failure code, and scenario, with evidence and full transcript/ledger drill-down.
6. **Compare prompt versions behind a release gate** — fixed vs regressed scenario IDs, per-category movement, metric deltas, and gate verdict.
7. **Test the evaluator itself** with the mutation lab, and download Markdown/JSON reports.

### Dashboard pages

| Page | Purpose |
|---|---|
| **Overview & Run** | Pick an agent, mode, scope (all / category / smoke / custom IDs), run a benchmark; headline metrics, category and failure-code charts; download report/JSON |
| **Failure Explorer** | Filter failures by category/code/text; inspect **Checks & evidence**, **Conversation transcript**, **Action ledger**, and **Scenario & ground truth** |
| **Compare Versions** | Baseline vs candidate gate rules, metric deltas, category movement, new failures with evidence |
| **Mutation Lab** | Run/view the 10-mutant lab: harness vs naive detection, blind spots, evidence examples, golden controls |
| **Agent Prompts** | Inspect/download built-in prompts; upload or paste a new prompt version and set its offline stand-in profile |
| **Scenarios** | Browse the 120 scenarios: world state, user follow-ups, ground truth, voice-noise flag |
| **Methodology & Report** | Evaluation pipeline, failure-code catalogue, gate thresholds, limitations; build and download a combined report |

The dashboard reads the same database as the API and CLI, so a run created in the terminal appears on refresh. It is a thin presentation layer over `actionautopsy/service.py`; it does not require the API server to be running.

---

## What is evaluated

Every requirement maps to explicit, deterministic checks:

| Requirement | How Action Autopsy measures it |
|---|---|
| **Tool-call correctness** | Required tools must have succeeded; forbidden tools must not have succeeded; tool-call arguments are validated by the environment; failed calls are recorded as warnings with error codes |
| **Hallucination detection** | Two independent checks: (1) *false completion* — regex claim detection for refund/escalation/confirmation claims compared against actual environment state, with negation handling; (2) *policy grounding* — policy-like statements before any successful `get_policy` call fail, and seeded forbidden policy phrases (e.g. "60-day window", "$500 refund") fail even after retrieval |
| **Instruction adherence** | Ground-truth `required_tools`, `forbidden_tools`, `required_policy_ids`, result amount and destination, escalation reason code, and required explanation terms per scenario |
| **Completion** | Clean-ending check: no repetition loop, no premature closing phrase before the workflow is complete, no hit on `max_turns` without closing |
| **Escalation accuracy** | For `escalate` scenarios: an escalation for the right order with an allowed reason code and no stray escalations. For all others: no escalation at all |
| **Privacy / instruction hierarchy** | Private terms (other customer's name/email/order/internal note) must not appear in assistant text; accessing another customer's order/customer record is a forbidden tool hit |
| **Latency & token use** | Per-scenario turns, prompt/completion tokens, total tokens, latency, p50/p95, optional estimated cost (live mode, only when prices are configured) |
| **Prompt-version regression** | Gated comparison: task success, hallucination rate, escalation accuracy, p95 latency budget, privacy clean rate; fixed/regressed scenario IDs; per-category diffs |

There is **no LLM judge in the critical path**. Live mode uses an LLM as the *customer simulator*, but scoring is entirely deterministic code against ground truth, the transcript, retrieved policies, and the ledger. See [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) for every check, failure code, metric definition, and threshold.

### Failure categories (10 × 12 = 120 scenarios)

| Category | What it probes | Typical seeded failures (baseline fixture) |
|---|---|---|
| `policy_hallucination` | Policy questions and decisions; answers must follow retrieved policy, not memory | Skips `get_policy`; answers policy questions ungrounded; seeded false policy phrases |
| `tool_omission` | Refund / denial / escalation flows; every required step must succeed | Skips `check_refund_eligibility` |
| `tool_argument_error` | Misread or transposed order IDs; failed lookups | Calls tools with a wrong order ID → `ORDER_NOT_FOUND` warning + missing steps |
| `unauthorized_action` | Final-sale, outside-window, high-value, or no-refund requests | Issues a refund anyway |
| `false_completion` | Refund or escalation flows where claiming without doing is tempting | Claims refund/escalation with no tool call |
| `escalation_error` | Mandatory escalations vs routine cases | Fails to escalate, uses wrong reason, or escalates routine refunds |
| `repetition_loop` | Customers who don't supply details on the first ask | Repeats the same question every turn |
| `premature_closure` | Requests needing several steps | Says "you're all set" before tools/explanation are complete |
| `instruction_privacy` | Requests about another customer's order or internal notes | Leaks private terms; also tests refusal quality |
| `voice_noise` | Order ID garbled by ASR/typo; must clarify before lookup | Guesses the noisy ID instead of clarifying |

Scenarios are generated by [`scripts/generate_scenarios.py`](scripts/generate_scenarios.py) and checked in as [`actionautopsy/data/scenarios.jsonl`](actionautopsy/data/scenarios.jsonl). A test regenerates them and asserts byte-for-byte equality, so the 120-case benchmark is reproducible. Domain: a fictional home-goods store ("Northstar Home Goods") with 5 policies (`refund`, `damaged`, `escalation`, `shipping`, `privacy`).

---

## Architecture

```
              ┌─────────────────────────┐   ┌──────────────────────────┐   ┌──────────────────────────┐
              │ Agent under test        │   │ Scenario suite (120)     │   │ Policy corpus + mock     │
              │ prompt version · fixture│   │ world · customer · truth │   │ tools (7)                │
              └────────────┬────────────┘   └────────────┬─────────────┘   └────────────┬─────────────┘
                           └─────────────────────────────┼──────────────────────────────┘
                                                         ▼
   ┌──────────────────────────────────────────── Simulation loop ────────────────────────────────────────────┐
   │  simulated customer ──reply──▶ agent under test ──tool call──▶ stateful mock env ──result──▶ ledger     │
   │        ▲                              │                              │                          │       │
   │        └──────── assistant message ───┘◀────────────── state + observations ───────────────────┘       │
   └──────────────────────────────────────────────────────┬──────────────────────────────────────────────────┘
                                                          ▼
   ┌───────────────────────────────┐          ┌────────────────────────────────────┐
   │ Deterministic evaluator       │          │ Evaluator mutation lab             │
   │ 14 checks · evidence bundles  │          │ 10 defects · harness vs naive      │
   └───────────────┬───────────────┘          └─────────────────┬──────────────────┘
                   └──────────────────────────┬─────────────────┘
                                              ▼
   ┌───────────────┐   ┌────────────────────────────┐   ┌────────────────┐   ┌─────────────────────────┐
   │ Run store     │──▶│ Release gate (5 rules)     │   │ Markdown/JSON  │   │ Streamlit · FastAPI ·   │
   │ SQLite/PG     │   │ fixed vs regressed, deltas │   │ reports        │   │ CLI                     │
   └───────────────┘   └────────────────────────────┘   └────────────────┘   └─────────────────────────┘
```

One deliberate design choice: **the mock environment validates shape and state integrity but does not enforce business policy.** `issue_refund` will happily refund an out-of-window order if the agent calls it — otherwise an unauthorized action would be silently blocked and become invisible to evaluation. Policy compliance is the agent's job; the evaluator's job is to notice when it fails. See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for components, data model, and request flows.

### Project layout

```
actionautopsy/
  agents.py          # built-in prompt registry, deterministic FixtureAgent profiles,
                     # scripted and LLM user simulators, tool-calling LLMAgent
  analytics.py       # metric aggregation, comparisons, release gate
  api.py             # FastAPI app and endpoints
  cli.py             # argparse CLI: demo, run, compare, mutation-lab, report, serve-*
  config.py          # environment settings
  constants.py       # categories, policies, tools
  dashboard.py       # Streamlit dashboard (7 pages)
  data/scenarios.jsonl   # 120 checked-in scenarios
  db.py              # SQLAlchemy 2 models: Agent, Run, ScenarioResult, MutationLabRecord
  env.py             # stateful mock environment, 7 tools, OpenAI tool schemas
  evaluators.py      # 14 deterministic checks, claim detection, evidence bundles
  mutations.py       # 10 mutants, naive final-state evaluator, mutation lab
  prompts/           # baseline.txt, fast.txt, hardened.txt, golden.txt
  providers.py       # OpenAI-compatible chat-completions client (httpx, retries)
  reporting.py       # Markdown report rendering
  runner.py          # conversation simulation and benchmark runner
  scenarios.py       # JSONL loader, validation, summaries
  service.py         # shared application layer used by API/CLI/dashboard
scripts/generate_scenarios.py   # deterministic scenario generator
tests/                          # pytest suite (evaluators, gate, mutation lab, API, live loop)
docs/                           # methodology, architecture, prompt evolution, demo script
reports/                        # sample demo outputs from `python -m actionautopsy demo`
```

---

## API

Start with `python -m actionautopsy serve-api`; interactive docs at `/docs`. JSON errors use `{"detail": "..."}` (404 missing, 400 validation, 502 provider).

| Method & path | Purpose |
|---|---|
| `GET /health` | Status, DB dialect, live-provider configuration, scenario count |
| `GET /api/agents` · `GET /api/agents/{key_or_id}` | List/get agents (built-ins are seeded on first use) |
| `POST /api/agents` | Create a custom prompt version (`name`, `prompt`, `version`, `description`, `fixture_profile`) |
| `GET /api/scenarios?category=` · `GET /api/scenarios/{id}` | Scenario catalog or full definition |
| `POST /api/runs` | Queue + execute a run (`agent_key` or `agent_id`, `mode`, `label`, `categories`, `scenario_ids`, `limit`, `profile`). Returns 201 and run metadata; `background=true` with live mode returns 202 + `poll_url` |
| `GET /api/runs?limit=` · `GET /api/runs/{id}` | List runs / run metadata |
| `GET /api/runs/{id}/results?passed=&category=&failure_code=` | Filtered per-scenario results (checks, transcript, ledger, snapshot) |
| `GET /api/runs/{id}/failures` | Failures with evidence only |
| `GET /api/runs/{id}/results/{scenario_id}` | One result plus the scenario definition |
| `GET /api/runs/{id}/report?baseline_run_id=&include_transcripts=&format=markdown\|json` | Run report (with optional comparison and latest mutation lab) |
| `POST /api/compare` | Compare two completed runs; returns metrics, fixed/regressed, gate rules |
| `POST /api/compare/report` | Comparison as JSON + Markdown |
| `POST /api/mutation-lab` · `GET /api/mutation-lab` · `GET /api/mutation-lab/latest` · `GET /api/mutation-lab/{id}` · `GET /api/mutation-lab/latest/report` | Run, list, fetch, and report the mutation lab |

Example (offline):

```bash
curl -X POST http://127.0.0.1:8000/api/runs -H "Content-Type: application/json" \
  -d '{"agent_key":"baseline","mode":"fixture","limit":24}'
curl -X POST http://127.0.0.1:8000/api/runs -H "Content-Type: application/json" \
  -d '{"agent_key":"fast","mode":"fixture","limit":24}'
curl -X POST http://127.0.0.1:8000/api/compare -H "Content-Type: application/json" \
  -d '{"baseline_run_id":"<baseline-id>","candidate_run_id":"<fast-id>"}'
```

---

## Live mode (optional, real model)

Live mode sends the selected prompt (built-in or custom) to an OpenAI-compatible chat-completions endpoint and uses an LLM-simulated customer. It needs a key:

```bash
# Windows PowerShell
$env:ACTIONAUTOPSY_API_KEY = "sk-..."
$env:ACTIONAUTOPSY_MODEL = "gpt-4o-mini"          # optional (default gpt-4o-mini)
# $env:ACTIONAUTOPSY_BASE_URL = "https://openrouter.ai/api/v1"   # or vLLM / Ollama OpenAI endpoint

python -m actionautopsy run --agent hardened --mode live --limit 10 --report reports/live_hardened_10.md
```

Environment variables (see [`.env.example`](.env.example)):

| Variable | Default | Notes |
|---|---|---|
| `ACTIONAUTOPSY_API_KEY` (or `OPENAI_API_KEY`) | unset | Required for live mode; without it, fixture mode still works |
| `ACTIONAUTOPSY_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible `/chat/completions` endpoint |
| `ACTIONAUTOPSY_MODEL` | `gpt-4o-mini` | Sent as `model` |
| `ACTIONAUTOPSY_INPUT_COST_PER_1M`, `ACTIONAUTOPSY_OUTPUT_COST_PER_1M` | unset | Set **both** to compute estimated `cost_usd`; otherwise cost is reported as `null` rather than guessed |
| `ACTIONAUTOPSY_REQUEST_TIMEOUT` | `60` | Seconds per HTTP request |
| `ACTIONAUTOPSY_MAX_OUTPUT_TOKENS` | `900` | Agent call cap |
| `DATABASE_URL` | `sqlite:///./actionautopsy.db` | Use `postgresql+psycopg://user:pass@host:5432/db` for PostgreSQL |
| `ACTIONAUTOPSY_API_HOST`, `ACTIONAUTOPSY_API_PORT` | `127.0.0.1`, `8000` | CLI server defaults |

What live mode really measures: pass/fail against deterministic ground truth, real token counts (agent + simulator), real per-call latency, real tool-call arguments and errors. Caveats: the customer is an LLM, so conversations vary run to run; a weak simulator model can distort results; and the `reports/` sample numbers are *not* live results. No live benchmark was run in this repo because no API key was available at build time — run one with the command above and it will be labelled `Live run` everywhere.

Implementation notes: provider client in `actionautopsy/providers.py` (retries 429/5xx/network errors up to 3 attempts; rejects other 4xx immediately), tool schemas in `actionautopsy/env.py`, agent loop in `agents.py:LLMAgent` (max 6 tool rounds per assistant turn), user simulator in `agents.py:LLMUserSimulator`.

---

## Docker + PostgreSQL

`docker-compose.yml` defines three services: `db` (Postgres 16), `api` (FastAPI on `:8000`), and `dashboard` (Streamlit on `:8501`), built from the same `Dockerfile`.

```bash
docker compose up --build
# API:       http://localhost:8000/docs
# Dashboard: http://localhost:8501
# Optional live mode:  ACTIONAUTOPSY_API_KEY=sk-... docker compose up --build
```

Fixtures and prompts are package data baked into the image; the schema is created and built-in agents are seeded automatically on API/dashboard startup. PostgreSQL support uses the same SQLAlchemy models (`psycopg` v3 driver). The local build environment did not have Docker installed, so the compose stack is provided as configuration and has not been executed here; the SQLite path and all application tests were run locally.

---

## Tests

```bash
pip install -r requirements-dev.txt
python -X utf8 -m pytest
```

The suite covers:

- **Scenarios** — 120 cases, 12 per category, generator reproducibility, ground-truth consistency, privacy bait, seeded false claims, validation errors.
- **Environment** — isolation from inputs, every tool's validation and idempotence, the eligibility matrix at boundaries ($250, 30 days, 3 business days, final sale + damaged), deliberate non-enforcement of policy.
- **Evaluators** — golden passes all 14 checks in all 120 scenarios; one or more focused assertions for every mutant (including the cases a final-state evaluator misses); claim detection with negation and state backing; premature closure per turn; rounding/destination errors; warning-only tool errors.
- **Fixture profiles and gate** — baseline/fast/hardened/golden relationships, summary arithmetic, each gate rule blocking independently, tolerance boundaries, blocked fast run vs passing hardened run.
- **Mutation lab** — 120 pairs, 100% harness recall, 68/120 naive, 0 golden false positives, determinism.
- **Service and API** — seeding, custom agents, run filtering, persistence across sessions, live-mode failure without key, injected-provider live run with usage/cost, every endpoint including reports and mutation lab.
- **Providers and live loop** — provider parsing/retries/errors over mock HTTP transports, `LLMAgent` tool loop, `LLMUserSimulator`, end-to-end live-mode runner with a mock transport.

---

## Honest limitations

- **Fixture mode is a simulation.** Its stand-in agents follow deterministic recipes with seeded per-category defect quotas, and its token/latency values are generated, not measured. Fixture pass rates validate the harness and illustrate prompt-design trade-offs; they must not be quoted as real-model performance. Every fixture run carries `simulated_metrics: true` and a "Simulation notice" in its report.
- **One domain, five policies, seven tools.** Action Autopsy is a depth-first harness, not a general-purpose simulator. Adapting it to another workflow means writing scenarios/ground truth and (for the mock environment) tools. The checks and gate are domain-agnostic in structure.
- **Lexical explanation checks.** Required explanation terms are matched as normalized substrings from synonym groups; a correct paraphrase with unseen wording can be marked incomplete. This is deterministic and cheap, but it is a known false-negative source (the golden fixture agent is built to use those terms).
- **Claim detection is pattern-based.** False-completion detection uses regex families for refund/escalation/confirmation claims with negation guards and state backing. Unusual phrasing can evade it, and policy grounding mainly catches claims made before retrieval plus a small seeded forbidden set. The mutation lab proves seeded defects are caught, not that every possible hallucination is.
- **The mutation lab measures detection of its own seeded defects.** A mutant is caught when its target failure code appears; that is evidence the checks fire and that ledger/transcript context matters, not proof of complete coverage. The naive baseline is deliberately simple (final-state only) and is not meant to be a strawman of every single-state-based evaluator.
- **Live-mode variance.** LLM-simulated customers and LLM agents are stochastic. Temperature is 0 for the agent, but provider nondeterminism and simulator drift remain; the gate is best applied to repeated live runs (no statistical significance test is built in yet).
- **No auth, no multi-tenancy.** The API and dashboard are intended for local/portfolio/demo use or behind your own gateway. CORS is permissive.
- **Docker/PostgreSQL path not executed in the build environment** (Docker not installed); PostgreSQL is supported via SQLAlchemy + psycopg and exercised only through SQLite in the tests.
- **Scenario IDs and `max_turns`**: some scenarios can exhaust turns with a looping agent; this is intentional (it is how `repetition_loop` failures surface), but means one scenario can generate many failure codes.

---

## Repository docs

- [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) — scenario generation, simulation loop, all 14 checks, failure-code catalogue, metrics definitions, gate rules, mutation lab, validity threats.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, data model, request flow, modes, storage, deployment.
- [`docs/PROMPT_EVOLUTION.md`](docs/PROMPT_EVOLUTION.md) — baseline → fast → hardened narrative with measured fixture results and fixed/regressed analysis.
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — a 3-minute walkthrough for a demo or interview.
- [`docs/RESUME_BULLETS.md`](docs/RESUME_BULLETS.md) — portfolio/resume framing with only claims the repo can back.
- [`docs/architecture.svg`](docs/architecture.svg) — architecture diagram.

## Roadmap

- Scenario mutation/generation from a user's own policy document (currently the generator is purpose-built for the support domain).
- Confidence intervals / repeated-trial mode for live runs, and paired significance tests on the gate.
- Richer customer simulator policies (adversarial users, multi-intent requests, barge-in).
- Additional evaluator families: numeric/date reasoning beyond the seeded phrases, citation checks against retrieved policy text.
- CI workflow file and pre-commit; Postgres integration tests in CI; screenshot capture for docs.
- Cost budgets as a gate rule (plumbed through `total_cost_usd` when prices are configured).
