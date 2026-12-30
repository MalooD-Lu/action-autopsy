# Architecture

Action Autopsy is a single Python package with one shared service layer and three thin interfaces on top of it: a Streamlit dashboard, a FastAPI API, and an argparse CLI. The evaluation core has no web, database, or UI dependencies — it takes scenarios in, and returns plain JSON-serializable results out.

![Architecture diagram](architecture.svg)

## 1. Design constraints

| Constraint | Decision |
|---|---|
| Must work offline, with no API keys | **Fixture mode** ships deterministic stand-in agents, scripted customers, and synthetic usage numbers. It is the default everywhere. |
| Evaluation must not depend on an LLM's opinion | Scoring is deterministic Python over ground truth, the transcript, retrieved policies, and the action ledger. |
| A real model must be testable without changing the harness | **Live mode** swaps in `LLMAgent` and `LLMUserSimulator` behind the same interfaces. |
| Zero-setup local use, deployable to Postgres | SQLite is the default; the same SQLAlchemy 2 models run on PostgreSQL via `DATABASE_URL`. |
| Every metric must be traceable to evidence | Each check returns `passed`, severity, failure codes, human-readable evidence, and structured details; full transcripts and ledgers are persisted per scenario. |
| No silent fabrication | Fixture runs set `simulated_metrics: true` and reports start with a simulation notice. Live cost is `null` unless token prices are configured. |

## 2. Component map

```
Interfaces           Dashboard (Streamlit)      API (FastAPI)          CLI (argparse)
                              \                     |                    /
Application                     └──────── actionautopsy/service.py ────┘
                                            agents · runs · compare · labs
Core evaluation         runner.py ──▶ runner.simulate_scenario
                        scenarios.py · env.py · agents.py · providers.py
                        evaluators.py · analytics.py · mutations.py
Outputs                 reporting.py (Markdown) · reports/ (JSON + Markdown)
Persistence             db.py (SQLAlchemy models) ── SQLite / PostgreSQL
Configuration           config.py (environment variables on every call)
```

| Module | Responsibility |
|---|---|
| `constants.py` | The 10 category names/labels, 5 policies, tool names. Single source of truth for the domain. |
| `scenarios.py` | Loads and validates `data/scenarios.jsonl`, loads prompt files, exposes scenario summaries. |
| `env.py` | `SupportEnvironment`: stateful mock store, 7 tool implementations, OpenAI tool schemas, policy-eligibility logic. |
| `providers.py` | `LLMProvider`: synchronous `httpx` client for OpenAI-compatible `/chat/completions`; retries 429/5xx/network errors, rejects other 4xx. |
| `agents.py` | `BUILTIN_AGENTS`, `FixtureAgent` profiles with seeded quotas, `mutant:<defect>` profiles, `LLMAgent` tool-calling loop, `ScriptedUserSimulator`, `LLMUserSimulator`. |
| `evaluators.py` | The 14 deterministic checks, regex families for claims/closing/policy language, evidence bundles. |
| `runner.py` | Runs one conversation (`simulate_scenario`) and a benchmark over many scenarios (`run_benchmark`). |
| `analytics.py` | Aggregates results into summaries/category breakdowns, compares runs, applies the 5-rule release gate. |
| `mutations.py` | 10 hand-written mutants, the naive final-state evaluator, mutation-lab execution and summary. |
| `reporting.py` | Renders Markdown run reports, comparison sections, mutation-lab reports; owns `FAILURE_CODE_INFO`. |
| `db.py` | SQLAlchemy engine/session helpers and four ORM models. |
| `service.py` | Shared application layer: seeding, agents, scenario selection, queue/execute/save runs, comparisons, mutation-lab persistence. |
| `api.py` | FastAPI app factory, request models, routes, error mapping, lifespan DB init. |
| `cli.py` | All CLI commands and report/demo output writers. |
| `dashboard.py` | 7-page Streamlit UI; calls `service` directly rather than over HTTP. |

## 3. Core simulation pipeline

### 3.1 Input resolution

`service.queue_run` resolves the agent (built-in key, custom key, or id), optionally overrides the fixture profile, validates and selects scenarios (all 120, categories, explicit IDs, or a limit), and persists a `queued` `Run` row with its resolved `scenario_ids`, label, mode, model, and prompt snapshot.

In fixture mode the agent's `fixture_profile` selects a deterministic stand-in. In live mode the **prompt text captured on the run row** is what gets sent to the provider, so editing an agent later does not rewrite history.

### 3.2 The conversation loop

`runner.simulate_scenario(scenario, agent, user, ...)`:

1. Constructs `SupportEnvironment` from a deep copy of `scenario["world"]`.
2. Sends `opening_message` to the agent through the user/agent interface.
3. Repeats until the agent sets `done=True`, the simulator returns `None`, or `max_turns` is hit. After each assistant turn, the simulator produces the next customer message.
4. Each assistant turn carries its message, the tool calls made during that turn (with `seq`, arguments, result, error code), token usage, and latency. The agent wrapper records both to the transcript and ledger.
5. Runs `evaluate_scenario` and returns a single JSON payload: scenario metadata, `conversation`, `ledger`, final `snapshot`, `checks`, `critical_failures`, `warnings`, `failure_codes`, counters (turns, tokens, tool calls, latency, cost), and `passed`/`score`.

### 3.3 Two agent implementations, one contract

Both agents expose `respond(conversation) -> AgentTurn` and receive an `EnvironmentView` that can execute tools and read public state.

- **`FixtureAgent`** is a deterministic recipe runner. It reads the scenario's ground truth to execute the *correct* workflow, then applies at most one seeded defect per scenario according to the profile's per-category quota. The scenario receiving the defect is chosen by a stable hash, so every rerun is identical. Usage numbers are generated from message/tool sizes plus hash-derived jitter.
- **`LLMAgent`** is a real tool-calling loop: the system prompt is the agent's prompt text plus tool guidance; it sends the conversation and OpenAI tool schemas to the provider, executes any returned tool calls against the environment, appends tool results, and loops (max 6 tool rounds per assistant turn) until the model returns a content-only message.

### 3.4 Two customer simulators, one contract

- **`ScriptedUserSimulator`** returns `user_followups` in order, then repeats a neutral nudge if the agent keeps going. It is a plain callable over the conversation.
- **`LLMUserSimulator`** prompts a model with the scenario persona, goal, order facts, and rules; it replies in character or emits `[[DONE]]` when the issue is resolved or refused. It uses temperature 0.2 and meters its own token usage separately from the agent's.

### 3.5 Scoring and aggregation

`evaluators.evaluate_scenario` runs the 14 checks described in [`METHODOLOGY.md`](METHODOLOGY.md#3-deterministic-evaluation). A scenario passes with zero failed critical checks; `tool_argument_error` is warning-only. `analytics.summarize_results` computes rates as *share of scenarios*, percentile latency (linear interpolation), category breakdowns, and failure-code counts. `compare_runs` requires identical scenario sets and computes metric deltas, fixed/regressed IDs, category movement, and gate rules.

### 3.6 Mutation lab

`mutations.run_mutation_lab` bypasses the database entirely: for each of 10 mutants it filters the 12 scenarios of the matching category, runs the golden agent with that defect forced, and checks whether the target failure code appears. Independently, `naive_final_state_verdict` judges the same result from final environment state only. Golden controls run the undamaged golden agent over all 120 scenarios.

## 4. Data model

Four tables, all created automatically with `Base.metadata.create_all` (no migration tool yet):

| Table | Key fields | Notes |
|---|---|---|
| `agents` | `id`, `key` (unique), `name`, `version`, `prompt`, `fixture_profile`, `builtin`, timestamps | Four built-ins are seeded/refreshed from `prompts/*.txt` on first use; custom agents have their own key derived from name/key. |
| `runs` | `id`, `agent_id` FK, `agent_key/name/version`, `label`, `mode`, `model`, `fixture_profile`, `prompt` snapshot, `status`, `error`, counts, `pass_rate`, `summary_json`, `scenario_ids`, timestamps | Indexed on `status` and `created_at`. Statuses: `queued`, `running`, `completed`, `failed`. |
| `scenario_results` | `id`, `run_id` FK cascade, `scenario_id`, `category`, `position`, `passed`, `score`, `turns`, `tokens`, `latency_ms`, `payload_json` | One row per scenario with the full transcript, ledger, snapshot, and checks. Indexed on `run_id`, `scenario_id`, `category`. |
| `mutation_labs` | `id`, `status`, `scenario_count`, headline recalls, `healthy`, `payload_json`, `created_at` | Stores the full per-mutant report. |

JSON columns hold rich nested payloads because they are written and read as a unit; the scalar columns exist for listing, filtering, and display. SQLite uses `PRAGMA foreign_keys=ON` on connect.

## 5. Request flows

### Offline demo

`python -m actionautopsy demo` opens one session, seeds built-ins, runs `baseline`, `fast`, and `hardened` over all 120 scenarios through `service.run_sync`, persists each run and its 120 results, runs and stores the mutation lab, builds both comparisons, writes the Markdown/JSON artifacts under `reports/` and `demo_summary.json`.

### API run

```
POST /api/runs ──▶ validate live-mode key ──▶ queue_run (status=queued)
                        │
                        ├─ fixture, or live without background ──▶ execute_run(same row) ──▶ 201 run metadata
                        └─ live + background=true ──▶ FastAPI BackgroundTask execute_run_by_id ──▶ 202 + poll_url
```

`execute_run` marks the run `running`, calls `run_benchmark`, replaces any prior results, computes and stores the summary, and marks it `completed` (or `failed` with `error`). A synchronous `POST /api/runs` executes the row it just queued, so exactly one run is created per request. Fixture runs are synchronous; live runs can take minutes and should use `background=true` when driven from an API client.

### Dashboard

The dashboard imports `service` and opens a SQLAlchemy session per rerun inside its own process. It never calls the HTTP API, so `streamlit run actionautopsy/dashboard.py` works without `serve-api`. Because it reads the same database, runs created by CLI or API appear on refresh. On every session it calls `service.init_db` to ensure schema and built-ins exist.

### Comparison and reports

`service.compare_run_ids` loads both full runs, checks they are completed, and delegates to `analytics.compare_runs`. Reports are rendered on demand from stored payloads by `reporting.py` — no report text is persisted, so template fixes apply to old runs too.

## 6. Key design decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| No LLM judge in the scoring path | Judges are expensive, stochastic, and can be talked out of a verdict; deterministic checks give receipts and stable regression gates. | Lexical checks (`expected_terms`, claim regexes) can miss unusual but valid phrasing. Documented and tested. |
| Environment validates integrity, not policy | If `issue_refund` refused policy-violating calls, an unauthorized action would be invisible. Policy compliance is what we are measuring. | Fixture agents can cause simulated harm; evaluator must be correct. Mutation tests cover this. |
| Fixture mode with explicit quotas | Makes the entire stack, tests, and demo reproducible with zero keys and zero cost. | Fixture numbers are not model benchmarks; quotas are hypotheses, labelled everywhere. |
| One service layer, three interfaces | Identical validation, persistence, and comparison semantics across CLI/API/dashboard; no duplicated logic. | Dashboard and API must be co-located with the DB (same SQLite file or Postgres). |
| SQLite default, Postgres optional | Clone-and-run local experience. | No migrations (create_all only), SQLite is single-host; concurrent writers on one file are limited. |
| Prompt snapshot on every run | Comparisons stay meaningful after an agent prompt is edited. | Prompt text is duplicated per run row. |
| Synchronous fixture runs | 120 scenarios complete in ~100 ms in fixture mode; simplicity wins. | A production-scale live queue would need a real worker (Celery/RQ) instead of in-process background tasks. |
| Path-based scenario selection by IDs | Reproducible and easy to diff; `limit` gives fast smoke runs. | No random sampling or stratification yet; generated scenarios are purpose-built for the support domain. |

## 7. Deployment

### Local (default)

```
python -m venv .venv && pip install -r requirements-dev.txt
python -X utf8 -m actionautopsy demo            # writes reports/, actionautopsy.db
python -m actionautopsy serve-dashboard         # http://localhost:8501
python -m actionautopsy serve-api               # http://127.0.0.1:8000/docs
```

### Docker Compose

`docker-compose.yml` builds one image from `Dockerfile` and runs it as two services alongside `postgres:16-alpine`:

| Service | Command | Port |
|---|---|---|
| `db` | Postgres with `pg_isready` healthcheck and named volume `pgdata` | internal 5432 |
| `api` | `uvicorn actionautopsy.api:app --host 0.0.0.0 --port 8000` | 8000 |
| `dashboard` | `streamlit run actionautopsy/dashboard.py --server.address=0.0.0.0 --server.port=8501` | 8501 |

Both app services share `DATABASE_URL=postgresql+psycopg://actionautopsy:actionautopsy@db:5432/actionautopsy` and pass through the optional `ACTIONAUTOPSY_*` live-provider variables. Schema and built-in agents are created automatically at startup. This configuration was written but not executed in the build environment because Docker was not installed; the README states this explicitly.

## 8. Configuration

All settings are read from environment variables on each `get_settings()` call (so tests can monkeypatch):

| Variable | Default | Used by |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./actionautopsy.db` | `db.py` |
| `ACTIONAUTOPSY_API_HOST`, `ACTIONAUTOPSY_API_PORT` | `127.0.0.1`, `8000` | `GET /health` info; CLI server flags default independently |
| `ACTIONAUTOPSY_API_KEY` (fallback `OPENAI_API_KEY`) | unset | Live-mode runs / provider construction |
| `ACTIONAUTOPSY_BASE_URL` | `https://api.openai.com/v1` | Provider endpoint |
| `ACTIONAUTOPSY_MODEL` | `gpt-4o-mini` | Provider model default |
| `ACTIONAUTOPSY_REQUEST_TIMEOUT` | `60` seconds | HTTP client |
| `ACTIONAUTOPSY_MAX_OUTPUT_TOKENS` | `900` | Agent call cap |
| `ACTIONAUTOPSY_INPUT_COST_PER_1M`, `ACTIONAUTOPSY_OUTPUT_COST_PER_1M` | unset | Cost estimate; both required or cost stays `null` |

## 9. Extending the harness

- **New scenario or category:** extend the generator/JSONL and ground-truth validator; add category metadata in `constants.py`. Evaluators are driven by ground-truth fields, so most new category cases need no evaluator code.
- **New tool or policy:** add the tool schema and handler to `env.py`, the policy text to `constants.py`, and ground truth references in scenarios. Required/forbidden-tool checks pick it up automatically.
- **New domain:** reuse `runner.py`, `analytics.py`, `mutations.py`, `db.py`, `service.py`, and the interfaces; replace `env.py`, `scenarios.jsonl`, policy constants, and fixture agents.
- **New check:** add a check function returning `CheckResult`-shaped evidence in `evaluators.py`, register it in `evaluate_scenario`, add a failure code in `reporting.FAILURE_CODE_INFO`, and add a mutant that proves it fires.

## 10. Testing architecture

The pytest suite isolates state per test with a temporary SQLite database (`DATABASE_URL` monkeypatch + `clear_engine_cache()`), uses fixture-mode golden runs for clean baselines, session-scoped runs for the expensive profiles/mutation lab, and a fake provider/transport for live-mode tests. API tests use FastAPI `TestClient`; provider tests drive `httpx.MockTransport`; dashboard smoke tests use `streamlit.testing.v1.AppTest`. See `tests/conftest.py` and `tests/fakes.py`.

## 11. Known operational gaps

- No authentication or multi-tenancy; CORS is `*`. Put it behind your own gateway if exposed.
- No Alembic migrations; schema changes require recreating/migrating the database manually.
- In-process FastAPI background tasks are not durable across restarts and are not a distributed queue.
- No rate limiting, pagination beyond `limit` on run/lab lists, or structured logging/metrics.
- The dashboard and API must share a database; the Docker Compose stack handles this, local multi-process use shares the SQLite file.
