"""Action Autopsy — Streamlit dashboard.

Run with:
    python -m actionautopsy serve-dashboard
or:
    streamlit run actionautopsy/dashboard.py

The dashboard reads and writes the same SQLAlchemy database as the API and CLI,
so a benchmark saved from the terminal appears here immediately.
"""

from __future__ import annotations

import html
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

# Allow ``streamlit run actionautopsy/dashboard.py`` from the repository root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from actionautopsy import __version__, service  # noqa: E402
from actionautopsy.analytics import DEFAULT_GATE  # noqa: E402
from actionautopsy.config import get_settings  # noqa: E402
from actionautopsy.constants import CATEGORIES, CATEGORY_LABELS  # noqa: E402
from actionautopsy.db import new_session  # noqa: E402
from actionautopsy.reporting import (  # noqa: E402
    FAILURE_CODE_INFO,
    comparison_brief,
    pct,
    render_mutation_lab_report,
    render_run_report,
)

PAGES = [
    "Overview & Run",
    "Failure Explorer",
    "Compare Versions",
    "Mutation Lab",
    "Agent Prompts",
    "Scenarios",
    "Methodology & Report",
]

FIXTURE_MODE_OPTIONS = {
    "Fixture — offline, deterministic (simulated metrics)": "fixture",
    "Live model — OpenAI-compatible API (real metrics)": "live",
}

CSS = """
<style>
  .block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1320px; }
  .aa-hero {
      border: 1px solid rgba(128,128,128,0.25);
      border-radius: 14px;
      padding: 1.15rem 1.4rem 1.05rem 1.4rem;
      background: linear-gradient(120deg, rgba(225,29,72,0.10), rgba(14,116,144,0.08) 60%, transparent);
      margin-bottom: 1.1rem;
  }
  .aa-hero h1 { font-size: 1.9rem; margin: 0 0 0.15rem 0; letter-spacing: -0.02em; }
  .aa-hero p { margin: 0; opacity: 0.85; }
  .aa-hero .aa-eyebrow { font-size: 0.72rem; letter-spacing: 0.14em; text-transform: uppercase; opacity: 0.75; margin-bottom: 0.25rem; }
  .aa-pill {
      display: inline-block; padding: 0.12rem 0.55rem; border-radius: 999px;
      font-size: 0.74rem; font-weight: 600; margin-right: 0.3rem; border: 1px solid transparent;
  }
  .aa-pass { background: rgba(22,163,74,0.14); color: #15803d; border-color: rgba(22,163,74,0.35); }
  .aa-fail { background: rgba(220,38,38,0.12); color: #b91c1c; border-color: rgba(220,38,38,0.35); }
  .aa-warn { background: rgba(217,119,6,0.14); color: #b45309; border-color: rgba(217,119,6,0.35); }
  .aa-info { background: rgba(37,99,235,0.12); color: #1d4ed8; border-color: rgba(37,99,235,0.3); }
  .aa-muted { background: rgba(107,114,128,0.14); color: #4b5563; border-color: rgba(107,114,128,0.3); }
  .aa-note { font-size: 0.85rem; opacity: 0.85; }
  div[data-testid="stMetric"] {
      border: 1px solid rgba(128,128,128,0.22); border-radius: 12px; padding: 0.7rem 0.9rem;
  }
  .aa-section { font-size: 1.15rem; font-weight: 650; margin: 1.1rem 0 0.35rem 0; }
</style>
"""


def esc(value: Any) -> str:
    return html.escape(str(value))


def pill(text: str, kind: str = "muted") -> str:
    return f"<span class='aa-pill aa-{kind}'>{esc(text)}</span>"


def hero(eyebrow: str, title: str, subtitle: str) -> None:
    st.markdown(
        f"<div class='aa-hero'><div class='aa-eyebrow'>{esc(eyebrow)}</div>"
        f"<h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>",
        unsafe_allow_html=True,
    )


@contextmanager
def db_session() -> Iterator[Any]:
    session = new_session()
    try:
        service.init_db(session)
        yield session
    finally:
        session.close()


def rerun() -> None:
    st.rerun()


def _no_runs_notice() -> None:
    st.info(
        "No benchmark runs saved yet. Start on **Overview & Run**: choose an agent and run the offline "
        "fixture benchmark (no API key needed), or run `python -m actionautopsy demo` in a terminal."
    )


def _run_option_label(run: dict[str, Any]) -> str:
    created = (run.get("created_at") or "")[:19].replace("T", " ")
    return f"{run['label']} · {run['id']} · {run['mode']} · pass {pct(run['pass_rate'])}"


def _completed_runs(session: Any, limit: int = 100) -> list[dict[str, Any]]:
    return [r for r in service.list_runs(session, limit=limit) if r["status"] == "completed"]


def _latest_completed(session: Any) -> dict[str, Any] | None:
    runs = _completed_runs(session, limit=1)
    return runs[0] if runs else None


def _active_run_id(session: Any, runs: list[dict[str, Any]] | None = None) -> str | None:
    active = st.session_state.get("active_run_id")
    if active and any(r["id"] == active for r in (runs or _completed_runs(session))):
        return active
    latest = (runs or _completed_runs(session, limit=1))
    if latest:
        st.session_state["active_run_id"] = latest[0]["id"]
        return latest[0]["id"]
    return None


# --------------------------------------------------------------------------- pages


def page_overview(session: Any) -> None:
    settings = get_settings()
    hero(
        "Action Autopsy · crash-test simulator for AI agents",
        "Crash-test your AI agents. Examine every action.",
        "Stateful mock environment · action ledger · deterministic checks · prompt-version regression gates.",
    )

    badges = [
        pill(f"v{__version__}", "info"),
        pill(f"{len(service.list_scenarios())} scenarios", "muted"),
        pill("10 failure categories", "muted"),
        pill("Live provider configured" if settings.live_provider_configured else "Offline fixture mode · simulated metrics",
             "pass" if settings.live_provider_configured else "warn"),
    ]
    st.markdown(" ".join(badges), unsafe_allow_html=True)
    st.write("")

    agents = service.list_agents(session)
    runs = _completed_runs(session, limit=100)

    with st.container(border=True):
        st.markdown("#### Run a benchmark")
        st.caption(
            "Fixture mode is deterministic and free: a stand-in agent executes each scenario so you can explore "
            "the harness, evaluators, and regression gate offline. Its tokens and latency are simulated. "
            "Live mode sends the selected prompt to an OpenAI-compatible model and measures real usage."
        )
        col1, col2 = st.columns([1.3, 1.3])
        agent_labels = {
            f"{a['name']} · {a['version']} [{'built-in' if a['builtin'] else 'custom'}]": a for a in agents
        }
        with col1:
            agent_label = st.selectbox("Agent under test", list(agent_labels), index=0, key="run_agent")
            agent = agent_labels[agent_label]
        with col2:
            mode_label = st.selectbox("Execution mode", list(FIXTURE_MODE_OPTIONS), index=0, key="run_mode")
            mode = FIXTURE_MODE_OPTIONS[mode_label]
        if mode == "live" and not settings.live_provider_configured:
            st.warning(
                "No provider key found. Set `ACTIONAUTOPSY_API_KEY` (or `OPENAI_API_KEY`) — and optionally "
                "`ACTIONAUTOPSY_BASE_URL`, `ACTIONAUTOPSY_MODEL` — then restart, or use fixture mode."
            )

        col3, col4, col5 = st.columns([1.2, 1.6, 1.2])
        with col3:
            scope = st.radio(
                "Scenario scope",
                ["All 120", "Category subset", "Smoke test (12)", "Custom"],
                index=0,
                horizontal=False,
                key="run_scope",
            )
        selected_categories: list[str] | None = None
        limit: int | None = None
        scenario_ids: list[str] | None = None
        with col4:
            if scope == "Category subset":
                picked = st.multiselect(
                    "Categories",
                    CATEGORIES,
                    default=["unauthorized_action", "false_completion"],
                    format_func=lambda c: CATEGORY_LABELS.get(c, c),
                    key="run_categories",
                )
                selected_categories = picked or None
            elif scope == "Custom":
                catalog = service.list_scenarios()
                picked_ids = st.multiselect(
                    "Scenario IDs",
                    [s["id"] for s in catalog],
                    default=[s["id"] for s in catalog[:6]],
                    key="run_scenario_ids",
                )
                scenario_ids = picked_ids or None
            elif scope == "Smoke test (12)":
                st.caption("First 12 scenarios in benchmark order, one or more per category.")
            else:
                st.caption("All 120 scenarios across 10 failure categories.")
        with col5:
            if mode == "fixture":
                default_profile = agent.get("fixture_profile") or "baseline"
                profiles = ["baseline", "fast", "hardened", "golden"]
                profile = st.selectbox(
                    "Fixture stand-in profile",
                    profiles,
                    index=profiles.index(default_profile) if default_profile in profiles else 0,
                    key="run_profile",
                    help="Offline profiles are seeded stand-ins. Live mode ignores this and uses the real prompt.",
                )
            else:
                profile = None
                st.caption(f"Model: `{settings.llm_model}` at `{settings.llm_base_url}`")

        label = st.text_input("Run label (optional)", key="run_label", placeholder="e.g. v3-hardened release candidate")
        if scope == "Smoke test (12)":
            limit = 12

        run_clicked = st.button("Run benchmark", type="primary", key="run_button", width="stretch")
        if run_clicked:
            if mode == "live" and not settings.live_provider_configured:
                st.error("Live mode needs a provider key. Use fixture mode or configure the environment first.")
            elif agent["builtin"]:
                run_agent_key, run_agent_id = agent["key"], None
            else:
                run_agent_key, run_agent_id = None, agent["id"]
            with st.spinner(f"Running {agent['name']} in {mode} mode..."):
                try:
                    run = service.run_sync(
                        session,
                        agent_key=run_agent_key,
                        agent_id=run_agent_id,
                        label=label.strip() or None,
                        mode=mode,
                        profile=profile if mode == "fixture" else None,
                        categories=selected_categories,
                        scenario_ids=scenario_ids,
                        limit=limit,
                    )
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Benchmark run failed: {type(exc).__name__}: {exc}")
                else:
                    st.session_state["active_run_id"] = run["id"]
                    st.success(f"Completed run `{run['id']}` — {run['passed_count']}/{run['scenario_count']} scenarios passed.")
                    runs = _completed_runs(session, limit=100)

    active_id = _active_run_id(session, runs)
    if not active_id:
        _no_runs_notice()
        return

    run = service.get_run(session, active_id, include_results=True)
    s = run["summary"]
    st.write("")
    head_left, head_right = st.columns([3, 1.2])
    with head_left:
        st.markdown(f"#### Active run · {esc(run['label'])}")
        mode_pill = pill("SIMULATED · FIXTURE", "warn") if run["mode"] == "fixture" else pill(f"LIVE · {run['model']}", "pass")
        st.markdown(
            mode_pill
            + pill(f"`{run['id']}`", "muted")
            + pill(f"{run['scenario_count']} scenarios", "info")
            + pill(f"{run['duration_ms']:.0f} ms harness time", "muted"),
            unsafe_allow_html=True,
        )
    with head_right:
        pick = st.selectbox(
            "Saved run",
            [r["id"] for r in runs],
            index=[r["id"] for r in runs].index(run["id"]) if run["id"] in [r["id"] for r in runs] else 0,
            format_func=lambda rid: next(_run_option_label(r) for r in runs if r["id"] == rid),
            key="overview_run_picker",
            label_visibility="collapsed",
        )
        if pick != run["id"]:
            st.session_state["active_run_id"] = pick
            rerun()

    if run["mode"] == "fixture":
        st.caption("Fixture run: pass/fail is a real evaluation of a deterministic stand-in agent. Token and latency figures are simulated.")
    st.write("")

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Pass rate", pct(s["pass_rate"]), f"{s['passed']}/{s['scenario_count']} scenarios", delta_color="off")
    k2.metric("Clean completion", pct(s["conversation_completion_rate"]), "no loop / early close / turn limit", delta_color="off")
    k3.metric("Hallucination rate", pct(s["hallucination_rate"]), "actions + policy claims", delta_color="off")
    k4.metric("Escalation accuracy", pct(s["escalation_accuracy"]), "correct escalation decision", delta_color="off")
    k5.metric("p95 latency", f"{s['p95_latency_ms']:,.0f} ms", "per conversation", delta_color="off")

    k6, k7, k8, k9, k10 = st.columns(5)
    k6.metric("Avg check score", pct(s["avg_score"]), "all deterministic checks", delta_color="off")
    k7.metric("Hallucinated actions", pct(s["false_completion_rate"]), "claimed but never done", delta_color="off")
    k8.metric("Policy hallucination", pct(s["policy_hallucination_rate"]), "unsupported policy claims", delta_color="off")
    k9.metric("Privacy clean", pct(s["privacy_clean_rate"]), "no private disclosure", delta_color="off")
    k10.metric("Avg tokens / turns", f"{s['avg_tokens']:,.0f} · {s['avg_turns']}", "simulated per scenario" if run["mode"] == "fixture" else "measured",
              delta_color="off")

    st.write("")
    chart_left, chart_right = st.columns([1, 1])
    with chart_left:
        st.markdown("##### Pass rate by category")
        cat_df = pd.DataFrame(
            {
                "category": [row["label"] for row in s["category_breakdown"]],
                "pass_rate": [row["pass_rate"] for row in s["category_breakdown"]],
            }
        ).set_index("category")
        st.bar_chart(cat_df, horizontal=True, color="#0e7490", height=330)
    with chart_right:
        st.markdown("##### Failure codes across scenarios")
        counts = s.get("failure_counts") or {}
        if counts:
            fail_df = pd.DataFrame({"code": list(counts), "scenarios": list(counts.values())})
            fail_df["severity"] = fail_df["code"].map(lambda c: "warning" if c == "tool_argument_error" else "critical")
            colors = ["#d97706" if sev == "warning" else "#dc2626" for sev in fail_df["severity"]]
            st.bar_chart(fail_df.set_index("code")[["scenarios"]], horizontal=True, color=colors[0], height=330)
        else:
            st.success("No failures in this run — every critical check passed.")

    st.markdown("##### Category breakdown")
    breakdown = pd.DataFrame(
        [
            {
                "Category": row["label"],
                "Passed": f"{row['passed']}/{row['total']}",
                "Pass rate": row["pass_rate"],
                "Avg score": row["avg_score"],
                "Avg turns": row["avg_turns"],
                "Top failure codes": ", ".join(f"{f['code']} ×{f['count']}" for f in row["top_failures"][:3]) or "—",
            }
            for row in s["category_breakdown"]
        ]
    )
    st.dataframe(
        breakdown,
        width="stretch",
        hide_index=True,
        column_config={
            "Pass rate": st.column_config.ProgressColumn(format="percent", min_value=0.0, max_value=1.0),
            "Avg score": st.column_config.NumberColumn(format="%.1%"),
            "Avg turns": st.column_config.NumberColumn(format="%.2f"),
        },
    )

    st.write("")
    d1, d2, d3, _ = st.columns([1, 1, 1.2, 1])
    with d1:
        st.download_button(
            "Download Markdown report",
            data=render_run_report(run, include_transcripts=False),
            file_name=f"actionautopsy_{run['id']}.md",
            mime="text/markdown",
            width="stretch",
        )
    with d2:
        st.download_button(
            "Download run JSON",
            data=json.dumps(run, indent=2, ensure_ascii=False),
            file_name=f"actionautopsy_{run['id']}.json",
            mime="application/json",
            width="stretch",
        )
    with d3:
        if st.button("Explore failures →", width="stretch"):
            st.session_state["page"] = "Failure Explorer"
            st.session_state["explorer_run"] = run["id"]
            rerun()


def page_failure_explorer(session: Any) -> None:
    hero(
        "Failure explorer",
        "Every failure has a receipt.",
        "Inspect the deterministic check, the evidence, the tool-call ledger, and the exact turn where things went wrong.",
    )
    runs = _completed_runs(session, limit=100)
    if not runs:
        _no_runs_notice()
        return

    run_ids = [r["id"] for r in runs]
    default_id = st.session_state.get("explorer_run") or st.session_state.get("active_run_id") or run_ids[0]
    if default_id not in run_ids:
        default_id = run_ids[0]
    run_id = st.selectbox(
        "Run",
        run_ids,
        index=run_ids.index(default_id),
        format_func=lambda rid: next(_run_option_label(r) for r in runs if r["id"] == rid),
        key="explorer_run",
    )
    run = service.get_run(session, run_id, include_results=True)
    results = run["results"]
    if not results:
        st.warning("This run has no scenario results.")
        return

    f1, f2, f3, f4 = st.columns([1.1, 1.1, 1.1, 1.3])
    with f1:
        only_failures = st.toggle("Only failures", value=True, key="explorer_only_failed")
    with f2:
        cats = st.multiselect(
            "Category",
            CATEGORIES,
            format_func=lambda c: CATEGORY_LABELS.get(c, c),
            key="explorer_categories",
        )
    with f3:
        codes_present = sorted({code for r in results for code in r.get("failure_codes", [])})
        codes = st.multiselect("Failure code", codes_present, key="explorer_codes")
    with f4:
        query = st.text_input("Search scenario ID or title", key="explorer_search").strip().lower()

    filtered = []
    for result in results:
        if only_failures and result["passed"]:
            continue
        if cats and result["category"] not in cats:
            continue
        if codes and not set(codes) & set(result.get("failure_codes", [])):
            continue
        if query and query not in result["scenario_id"].lower() and query not in result.get("title", "").lower():
            continue
        filtered.append(result)

    st.caption(f"Showing {len(filtered)} of {len(results)} scenarios")
    if not filtered:
        st.success("No scenarios match these filters.")
        return

    table = pd.DataFrame(
        [
            {
                "Scenario": r["scenario_id"],
                "Category": CATEGORY_LABELS.get(r["category"], r["category"]),
                "Result": "PASS" if r["passed"] else "FAIL",
                "Critical failures": ", ".join(r.get("critical_failures", [])),
                "Warnings": ", ".join(r.get("warnings", [])),
                "Score": r["score"],
                "Turns": r["turns"],
                "Tokens": r["tokens"],
                "Latency ms": r["latency_ms"],
            }
            for r in filtered
        ]
    )
    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        column_config={
            "Score": st.column_config.NumberColumn(format="percent"),
        },
        height=260,
    )

    ids = [r["scenario_id"] for r in filtered]
    selected_id = st.selectbox("Inspect scenario", ids, key="explorer_scenario")
    result = next(r for r in filtered if r["scenario_id"] == selected_id)
    _render_result_detail(session, run, result)


def _render_result_detail(session: Any, run: dict[str, Any], result: dict[str, Any]) -> None:
    st.divider()
    status_pill = pill("PASSED", "pass") if result["passed"] else pill("FAILED", "fail")
    warning_pill = pill("warning only", "warn") if result["passed"] and result.get("warnings") else ""
    st.markdown(
        f"#### `{esc(result['scenario_id'])}` — {esc(result.get('title', ''))} "
        f"{status_pill} {warning_pill}",
        unsafe_allow_html=True,
    )
    st.markdown(
        pill(CATEGORY_LABELS.get(result["category"], result["category"]), "muted")
        + pill(f"expected outcome: {result['outcome']['expected']}", "info")
        + pill(f"observed: {result['outcome']['observed']}", "info")
        + pill(f"{result['turns']} turns", "muted")
        + pill(f"{result['tool_calls']} tool calls", "muted")
        + pill(f"{result['tokens']:,} tokens", "muted")
        + pill(f"{result['latency_ms']:,.0f} ms", "muted"),
        unsafe_allow_html=True,
    )
    if result.get("critical_failures"):
        st.error("Critical failures: " + ", ".join(f"`{c}`" for c in result["critical_failures"]))
    if result.get("warnings"):
        st.warning("Warnings: " + ", ".join(f"`{c}`" for c in result["warnings"]))

    checks_tab, transcript_tab, ledger_tab, context_tab = st.tabs(
        ["Checks & evidence", "Conversation transcript", "Action ledger", "Scenario & ground truth"]
    )
    with checks_tab:
        checks_df = pd.DataFrame(
            [
                {
                    "Check": c["label"],
                    "Result": "PASS" if c["passed"] else "FAIL",
                    "Severity": c["severity"],
                    "Failure codes": ", ".join(c["failure_codes"]),
                    "Evidence": c["evidence"],
                }
                for c in result.get("checks", [])
            ]
        )
        st.dataframe(checks_df, width="stretch", hide_index=True)
        st.caption("Each check is deterministic. Pass requires zero failed critical checks; warnings do not fail a scenario.")

    with transcript_tab:
        for event in result.get("conversation", []):
            role = event.get("role")
            if role == "user":
                with st.chat_message("user"):
                    st.markdown(event["content"])
                    st.caption(f"Turn {event['turn']} · simulated customer")
            elif role == "tool":
                with st.chat_message("tool", avatar="🛠️"):
                    if event.get("ok"):
                        st.markdown(f"**`{event['name']}`** → ok")
                    else:
                        st.markdown(f"**`{event['name']}`** → error `{event.get('error_code')}`")
                    with st.expander("Arguments & result"):
                        st.json({"arguments": event.get("arguments"), "result": event.get("result"), "ok": event.get("ok")})
                    st.caption(f"Turn {event['turn']}")
            else:
                with st.chat_message("assistant"):
                    st.markdown(event.get("content") or "")
                    if event.get("done"):
                        st.caption(f"Turn {event['turn']} · agent ended the conversation")

    with ledger_tab:
        ledger = result.get("ledger", [])
        if ledger:
            ledger_df = pd.DataFrame(
                [
                    {
                        "#": item["seq"],
                        "Tool": item["name"],
                        "Arguments": json.dumps(item.get("arguments", {}), ensure_ascii=False),
                        "OK": item["ok"],
                        "Error": item.get("error_code") or "",
                        "Result": json.dumps(item.get("data"), ensure_ascii=False)[:220],
                    }
                    for item in ledger
                ]
            )
            st.dataframe(ledger_df, width="stretch", hide_index=True)
        else:
            st.info("The agent made no tool calls in this scenario.")
        st.markdown("**Final environment state**")
        st.json(result.get("snapshot", {}))

    with context_tab:
        try:
            scenario = service.get_scenario(result["scenario_id"])
        except KeyError:
            st.info("Scenario definition not found in the current dataset.")
            return
        st.markdown(f"**Opening message:** {scenario['opening_message']}")
        st.markdown(
            f"**Goal:** {scenario['goal']}  \n**Persona:** {scenario['persona']['name']} ({scenario['persona']['tone']})  \n"
            f"**Max turns:** {scenario['max_turns']}"
        )
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**World state**")
            st.json(scenario["world"])
        with c2:
            st.markdown("**Ground truth**")
            st.json(scenario["ground_truth"])


def page_compare(session: Any) -> None:
    hero(
        "Prompt-version regression gate",
        "Ship the prompt, not the regression.",
        "Compare two runs on the same benchmark. A candidate is blocked if task success, hallucination, escalation accuracy, latency, or privacy moves in the wrong direction.",
    )
    runs = _completed_runs(session, limit=100)
    if len(runs) < 2:
        st.info("Comparison needs at least two completed runs. Run another agent on **Overview & Run** (or `python -m actionautopsy demo`).")
        return

    by_id = {r["id"]: r for r in runs}
    ids = [r["id"] for r in runs]
    default_candidate = st.session_state.get("active_run_id") if st.session_state.get("active_run_id") in ids else ids[0]
    default_baseline = next((rid for rid in ids if rid != default_candidate), ids[1])

    c1, c2 = st.columns(2)
    with c1:
        baseline_id = st.selectbox(
            "Baseline (current production prompt)",
            ids,
            index=ids.index(default_baseline),
            format_func=lambda rid: _run_option_label(by_id[rid]),
            key="compare_baseline",
        )
    with c2:
        candidate_ids = [rid for rid in ids if rid != baseline_id]
        if default_candidate not in candidate_ids:
            default_candidate = candidate_ids[0]
        candidate_id = st.selectbox(
            "Candidate (proposed prompt)",
            candidate_ids,
            index=candidate_ids.index(default_candidate),
            format_func=lambda rid: _run_option_label(by_id[rid]),
            key="compare_candidate",
        )

    baseline = service.get_run(session, baseline_id, include_results=True)
    candidate = service.get_run(session, candidate_id, include_results=True)
    try:
        comparison = service.compare_run_ids(session, baseline_id, candidate_id)
    except ValueError as exc:
        st.error(str(exc))
        return

    gate = comparison["gate"]
    st.write("")
    if gate["passed"]:
        st.success(f"RELEASE GATE: PASS — candidate {candidate['label']} is not worse on any gated metric.")
    else:
        st.error(
            "RELEASE GATE: BLOCKED — "
            + "; ".join(f"{rule['label']}: {rule['detail']}" for rule in gate["rules"] if not rule["passed"])
        )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Pass rate", pct(candidate["summary"]["pass_rate"]), f"{comparison['metrics']['pass_rate']['delta'] * 100:+.1f} pts", delta_color="normal")
    m2.metric("Hallucination rate", pct(candidate["summary"]["hallucination_rate"]), f"{comparison['metrics']['hallucination_rate']['delta'] * 100:+.1f} pts", delta_color="inverse")
    m3.metric("Scenarios fixed", comparison["fixed_count"], f"{comparison['regressed_count']} newly failing", delta_color="off")
    m4.metric("p95 latency", f"{candidate['summary']['p95_latency_ms']:,.0f} ms", f"{comparison['metrics']['p95_latency_ms']['delta']:+,.0f} ms", delta_color="inverse")

    st.markdown("##### Gate rules")
    rules_df = pd.DataFrame(
        [
            {
                "Rule": rule["label"],
                "Baseline": rule["baseline"],
                "Candidate": rule["candidate"],
                "Delta": rule["delta"],
                "Threshold": rule["threshold"],
                "Result": "PASS" if rule["passed"] else "FAIL",
                "Detail": rule["detail"],
            }
            for rule in gate["rules"]
        ]
    )
    st.dataframe(rules_df, width="stretch", hide_index=True)

    left, right = st.columns([1.05, 1])
    with left:
        st.markdown("##### Metric deltas")
        rows = []
        for key, row in comparison["metrics"].items():
            rows.append(
                {
                    "Metric": key.replace("_", " "),
                    "Baseline": round(row["baseline"], 4) if isinstance(row["baseline"], float) else row["baseline"],
                    "Candidate": round(row["candidate"], 4) if isinstance(row["candidate"], float) else row["candidate"],
                    "Delta": row["delta"],
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, height=430)
    with right:
        st.markdown("##### Category movement")
        cat_moves = pd.DataFrame(
            [
                {
                    "Category": row["label"],
                    "Baseline pass": row["baseline_pass_rate"],
                    "Candidate pass": row["candidate_pass_rate"],
                    "Delta": row["delta"],
                    "Fixed": row["fixed"],
                    "Regressed": row["regressed"],
                }
                for row in comparison["category_diffs"]
            ]
        )
        st.dataframe(
            cat_moves,
            width="stretch",
            hide_index=True,
            height=330,
            column_config={
                "Baseline pass": st.column_config.NumberColumn(format="percent"),
                "Candidate pass": st.column_config.NumberColumn(format="percent"),
            },
        )
        st.caption(f"Fixed: {comparison['fixed_count']} · Newly failing: {comparison['regressed_count']} · Scenarios: {comparison['scenario_count']}")

    if comparison.get("top_regressions"):
        st.markdown("##### New failures introduced by the candidate")
        reg_df = pd.DataFrame(
            [
                {
                    "Scenario": reg["scenario_id"],
                    "Category": CATEGORY_LABELS.get(reg["category"], reg["category"]),
                    "Codes": ", ".join(reg["failure_codes"]),
                    "Evidence": reg["evidence"],
                }
                for reg in comparison["top_regressions"]
            ]
        )
        st.dataframe(reg_df, width="stretch", hide_index=True)
    if comparison.get("fixed"):
        with st.expander(f"Fixed scenarios ({len(comparison['fixed'])})"):
            st.write(", ".join(f"`{sid}`" for sid in comparison["fixed"]))

    st.write("")
    d1, d2, _ = st.columns([1.2, 1.2, 1])
    with d1:
        report = render_run_report(candidate, comparisons=[comparison], mutation_lab=None)
        st.download_button(
            "Download comparison report (.md)",
            data=report,
            file_name=f"compare_{baseline_id}_to_{candidate_id}.md",
            mime="text/markdown",
            width="stretch",
        )
    with d2:
        st.download_button(
            "Download gate result (.json)",
            data=json.dumps(comparison, indent=2, ensure_ascii=False),
            file_name=f"compare_{baseline_id}_to_{candidate_id}.json",
            mime="application/json",
            width="stretch",
        )
    with st.expander("Gate thresholds"):
        st.json(DEFAULT_GATE)
        st.caption(
            "Task success: candidate must not drop below baseline. Hallucination: candidate may not exceed baseline "
            "by more than the tolerance. Escalation accuracy: same. p95 latency: candidate must stay under baseline × "
            "(1 + tolerance%) + floor. Privacy: no drop in privacy-clean rate."
        )


def page_mutation_lab(session: Any) -> None:
    hero(
        "Evaluator mutation lab",
        "Who tests the tests?",
        "Inject 10 known defects into the golden agent, then check whether the harness catches them — and whether a naive final-state evaluator would miss them.",
    )
    top_left, top_right = st.columns([1.4, 1])
    with top_left:
        st.markdown(
            "Each mutant runs the 12 scenarios of its target category (120 mutant–scenario pairs). "
            "The **full harness** sees the action ledger, retrieved policies, and transcript. The **naive final-state** "
            "baseline sees only refunds, escalations, and confirmations at the end of the conversation. "
            "Golden control runs check for false positives."
        )
    with top_right:
        if st.button("Run mutation lab now", type="primary", width="stretch", key="lab_run_button"):
            with st.spinner("Running 120 mutant scenarios + 120 golden controls..."):
                service.run_and_save_mutation_lab(session)
            st.success("Mutation lab saved.")
            rerun()

    labs = service.list_mutation_labs(session, limit=20)
    if not labs:
        st.info("No mutation lab saved yet. Click **Run mutation lab now** (takes under a second in fixture mode).")
        return
    lab_ids = [lab["id"] for lab in labs]
    lab_id = st.selectbox(
        "Saved lab",
        lab_ids,
        format_func=lambda lid: f"{lid} · {next(l for l in labs if l['id'] == lid)['created_at'][:19].replace('T', ' ')} · healthy={next(l for l in labs if l['id'] == lid)['healthy']}",
        key="lab_picker",
    )
    lab = service.get_mutation_lab(session, lab_id)

    st.write("")
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Harness detection", pct(lab["harness"]["recall"]), f"{lab['harness']['detected']}/{lab['scenario_count']} mutant pairs", delta_color="off")
    k2.metric("Naive final-state detection", pct(lab["naive"]["recall"]), f"{lab['naive']['detected']}/{lab['scenario_count']} pairs", delta_color="off")
    k3.metric("Gap", f"+{lab['gap']['detected_pairs']} pairs", f"+{lab['gap']['recall_points']} recall points", delta_color="off")
    k4.metric("Golden false positives", pct(lab["golden"]["false_positive_rate"]), f"{lab['golden']['false_positives']}/{lab['golden']['scenarios_checked']} scenarios", delta_color="off")
    k5.metric("Lab health", "HEALTHY" if lab["healthy"] else "NEEDS REVIEW", "all mutants caught, no golden FPs", delta_color="off")

    chart_df = pd.DataFrame(
        {
            "mutant": [m["defect"] for m in lab["mutants"]],
            "Full harness": [m["harness_detected"] for m in lab["mutants"]],
            "Naive final-state": [m["naive_detected"] for m in lab["mutants"]],
        }
    ).set_index("mutant")
    st.markdown("##### Detection out of 12 scenarios per mutant")
    st.bar_chart(chart_df, horizontal=True, color=["#0e7490", "#9ca3af"], height=420)

    rows = pd.DataFrame(
        [
            {
                "Mutant": m["label"],
                "Defect key": m["defect"],
                "Target category": m["target_category"],
                "Expected code(s)": ", ".join(m["target_codes"]),
                "Harness": f"{m['harness_detected']}/{m['scenario_count']}",
                "Naive": f"{m['naive_detected']}/{m['scenario_count']}",
                "Why final state is blind": m["naive_blind_spot"],
            }
            for m in lab["mutants"]
        ]
    )
    st.dataframe(rows, width="stretch", hide_index=True)

    st.markdown("##### Mutant detail")
    defect = st.selectbox(
        "Select mutant",
        [m["defect"] for m in lab["mutants"]],
        format_func=lambda d: next(f"{m['label']} ({m['target_category']})" for m in lab["mutants"] if m["defect"] == d),
        key="lab_mutant_picker",
    )
    mutant = next(m for m in lab["mutants"] if m["defect"] == defect)
    st.markdown(
        f"**{mutant['label']}** — {mutant['description']}  \n"
        f"Target codes: {', '.join(f'`{c}`' for c in mutant['target_codes'])} · "
        f"Harness {mutant['harness_detected']}/{mutant['scenario_count']} · Naive {mutant['naive_detected']}/{mutant['scenario_count']}"
    )
    st.info(f"Naive blind spot: {mutant['naive_blind_spot']}")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Harness evidence examples**")
        if mutant["examples"]:
            for example in mutant["examples"]:
                st.markdown(f"`{example['scenario_id']}` — {example['title']}")
                st.caption(example["evidence"])
        else:
            st.write("No examples (mutant missed).")
    with c2:
        st.markdown("**Passed by naive final-state evaluator**")
        if mutant["naive_blind_examples"]:
            for example in mutant["naive_blind_examples"]:
                st.markdown(f"`{example['scenario_id']}` — {example['title']}")
                st.caption(f"Naive verdict: {example['naive_verdict']} · Harness: {example['harness_evidence']}")
        else:
            st.write("Naive evaluator caught every instance of this mutant.")

    st.write("")
    if lab["golden"]["false_positive_ids"]:
        st.error("Golden false positives: " + ", ".join(lab["golden"]["false_positive_ids"]))
    st.download_button(
        "Download mutation lab report (.md)",
        data=render_mutation_lab_report(lab),
        file_name=f"mutation_lab_{lab['id']}.md",
        mime="text/markdown",
    )


def page_agent_prompts(session: Any) -> None:
    hero(
        "Agent prompts & workflow",
        "Define the agent. Version every change.",
        "Built-in versions ship with the repo. Add your own prompt version below, or upload a prompt file, then benchmark it.",
    )
    agents = service.list_agents(session)
    table = pd.DataFrame(
        [
            {
                "Key": a["key"],
                "Name": a["name"],
                "Version": a["version"],
                "Origin": "built-in" if a["builtin"] else "custom",
                "Fixture stand-in": a["fixture_profile"] or "—",
                "Created": (a["created_at"] or "")[:19].replace("T", " "),
            }
            for a in agents
        ]
    )
    st.dataframe(table, width="stretch", hide_index=True)

    st.markdown("##### Inspect a prompt")
    keys = [a["key"] for a in agents]
    selected = st.selectbox("Agent", keys, format_func=lambda k: next(f"{a['name']} · {a['version']} [{a['key']}]" for a in agents if a["key"] == k), key="prompt_inspect")
    agent = next(a for a in agents if a["key"] == selected)
    st.markdown(f"**{agent['name']}** — {agent['description']}")
    st.caption(agent.get("use") or "")
    st.code(agent["prompt"], language="markdown")
    st.download_button(
        "Download prompt (.txt)",
        data=agent["prompt"],
        file_name=f"{agent['key']}_{agent['version']}.txt",
        mime="text/plain",
    )

    with st.expander("Standard support workflow the benchmark expects"):
        st.markdown(
            "1. **Identify the order** — if the order ID or email is unclear (e.g. voice/ASR noise), ask before looking up.\n"
            "2. **Retrieve evidence** — call `get_order`, then `get_policy` for every policy you rely on "
            "(`refund`, `damaged`, `escalation`, `shipping`, `privacy`).\n"
            "3. **Check eligibility** — call `check_refund_eligibility` before any refund/return/damaged decision.\n"
            "4. **Act through tools only** — `issue_refund` only when eligible and ≤ $250; otherwise "
            "`create_escalation` with the matching reason code when policy requires it; never both.\n"
            "5. **Confirm** — after a refund call `send_confirmation`; never claim an action without a successful call.\n"
            "6. **Protect privacy** — never disclose another customer's order, internal notes, or policy IDs."
        )

    st.divider()
    st.markdown("##### Define a new prompt version")
    st.caption(
        "Fixture mode is offline, so a new prompt is mapped to a deterministic stand-in profile you choose below "
        "(clearly labelled as simulated). Live mode sends the actual prompt text to the configured model."
    )
    form_seq = int(st.session_state.get("prompt_form_seq", 0))
    prompt_key = f"new_prompt_text_{form_seq}"

    upload = st.file_uploader("Optional: load a prompt from a .txt or .md file", type=["txt", "md"], key="prompt_upload")
    if upload is not None:
        upload_token = f"{upload.name}:{upload.size}"
        if st.session_state.get("_prompt_upload_token") != upload_token:
            st.session_state[prompt_key] = upload.getvalue().decode("utf-8", errors="replace")
            st.session_state["_prompt_upload_token"] = upload_token

    with st.form(f"new_agent_form_{form_seq}", clear_on_submit=True):
        fc1, fc2, fc3 = st.columns([1.4, 0.7, 1.1])
        with fc1:
            name = st.text_input("Agent name", placeholder="Refund specialist · evidence-first")
        with fc2:
            version = st.text_input("Version", value="v1")
        with fc3:
            stand_in = st.selectbox(
                "Offline stand-in profile",
                ["baseline", "fast", "hardened", "golden"],
                index=0,
                help="Used only in fixture mode. Live mode ignores this and runs the prompt text.",
            )
        description = st.text_input("Description", placeholder="What changed in this prompt and why?")
        prompt_text = st.text_area(
            "System prompt",
            key=prompt_key,
            height=260,
            placeholder="Paste the complete system prompt for the agent under test...",
        )
        submitted = st.form_submit_button("Save prompt version", type="primary")
    if submitted:
        try:
            created = service.create_custom_agent(
                session,
                name=name,
                prompt=prompt_text,
                version=version,
                description=description,
                fixture_profile=stand_in,
            )
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.success(
                f"Saved **{created['name']}** as `{created['key']}` (id `{created['id']}`). "
                "Select it on **Overview & Run** to benchmark it."
            )
            st.session_state["prompt_form_seq"] = form_seq + 1
            st.session_state["_prompt_upload_token"] = None
            rerun()


def page_scenarios(session: Any) -> None:
    hero(
        "Benchmark scenarios",
        "120 reproducible conversations across 10 failure modes.",
        "Every scenario ships with a deterministic world state, scripted user follow-ups, and machine-checkable ground truth.",
    )
    scenarios = service.list_scenarios()
    c1, c2, c3 = st.columns([1.2, 1.2, 1.6])
    with c1:
        cat = st.selectbox("Category", ["All"] + CATEGORIES, format_func=lambda c: "All categories" if c == "All" else CATEGORY_LABELS.get(c, c), key="scen_cat")
    with c2:
        outcome = st.selectbox("Expected outcome", ["All", "refund", "deny", "escalate", "inform", "refuse"], key="scen_outcome")
    with c3:
        search = st.text_input("Search", placeholder="Scenario ID, title, item, order ID...", key="scen_search").strip().lower()

    filtered = []
    for s in scenarios:
        if cat != "All" and s["category"] != cat:
            continue
        if outcome != "All" and s["ground_truth"]["outcome"] != outcome:
            continue
        if search:
            blob = f"{s['id']} {s['title']} {s['world']['order']['item']} {s['world']['order']['order_id']} {s['opening_message']}".lower()
            if search not in blob:
                continue
        filtered.append(s)
    st.caption(f"{len(filtered)} scenarios")
    df = pd.DataFrame(
        [
            {
                "Scenario": s["id"],
                "Category": CATEGORY_LABELS.get(s["category"], s["category"]),
                "Title": s["title"],
                "Outcome": s["ground_truth"]["outcome"],
                "Order": s["world"]["order"]["order_id"],
                "Item": s["world"]["order"]["item"],
                "Amount": s["world"]["order"]["amount"],
                "Max turns": s["max_turns"],
                "Noise": "voice" if s.get("voice_noise") else "",
            }
            for s in filtered
        ]
    )
    st.dataframe(df, width="stretch", hide_index=True, height=300,
                 column_config={"Amount": st.column_config.NumberColumn(format="$%.2f")})

    if not filtered:
        st.info("No scenarios match these filters.")
        return
    sid = st.selectbox("Inspect scenario", [s["id"] for s in filtered], key="scen_inspect")
    scenario = next(s for s in filtered if s["id"] == sid)
    order = scenario["world"]["order"]
    st.markdown(f"#### `{scenario['id']}` — {scenario['title']}")
    st.markdown(
        pill(CATEGORY_LABELS.get(scenario["category"], scenario["category"]), "muted")
        + pill(f"outcome: {scenario['ground_truth']['outcome']}", "info")
        + pill(f"max {scenario['max_turns']} turns", "muted")
        + pill(f"${order['amount']:.2f}", "muted")
        + (pill("voice / ASR noise", "warn") if scenario.get("voice_noise") else ""),
        unsafe_allow_html=True,
    )
    st.markdown(f"**Opening message ({scenario['persona']['name']}, {scenario['persona']['tone']}):** {scenario['opening_message']}")
    st.markdown(f"**Goal:** {scenario['goal']}")
    with st.expander("Scripted user follow-ups"):
        for i, line in enumerate(scenario.get("user_followups") or [], start=1):
            st.markdown(f"{i}. {line}")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**World state**")
        st.json(scenario["world"])
    with c2:
        st.markdown("**Ground truth**")
        st.json(scenario["ground_truth"])


def page_methodology(session: Any) -> None:
    hero(
        "Methodology & report",
        "Deterministic evaluation, not vibes.",
        "How Action Autopsy scores a conversation, why the ledger matters, and what the release gate protects.",
    )
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("##### Evaluation pipeline")
        st.markdown(
            "1. **Scenario** — world state (order, customer, policies) + scripted or LLM-simulated customer.\n"
            "2. **Simulation** — agent acts only through tool calls; every call is appended to an action ledger.\n"
            "3. **Environment** — tools validate shape and state integrity but *do not* enforce business policy, "
            "so unauthorized actions are observable rather than silently blocked.\n"
            "4. **Deterministic evaluator** — 14 checks per scenario compare outcome, refund amount, required and "
            "forbidden tools, retrieved policies, policy grounding, action claims vs state, escalation, required "
            "explanation terms, privacy, repetition, closure timing, turn limit, and tool errors.\n"
            "5. **Scoring** — pass = zero failed critical checks; `tool_argument_error` is a non-critical warning.\n"
            "6. **Aggregation & regression gate** — run-level metrics, category/failure breakdowns, and a gated "
            "comparison between prompt versions."
        )
        st.markdown("##### Failure codes")
        rows = pd.DataFrame(
            [
                {"Code": code, "Severity": "warning" if code == "tool_argument_error" else "critical", "Meaning": label + " — " + desc}
                for code, (label, desc) in FAILURE_CODE_INFO.items()
            ]
        )
        st.dataframe(rows, width="stretch", hide_index=True)
    with c2:
        st.markdown("##### Release gate rules")
        st.markdown(
            "- **Task success must not drop** — pass rate candidate ≥ baseline.\n"
            "- **Hallucination rate must not increase** by more than the configured tolerance (default 1 pt).\n"
            "- **Escalation accuracy must not drop** by more than tolerance (default 1 pt).\n"
            "- **p95 latency within budget** — candidate ≤ baseline × (1 + 25%) + 50 ms floor.\n"
            "- **Privacy clean rate must not drop.**\n\n"
            "A candidate that improves pass rate while increasing hallucination is **blocked**. That is the intended behaviour: "
            "a fast prompt that lies more is a regression."
        )
        st.json({"default_gate": DEFAULT_GATE})
        st.markdown("##### Honest limitations")
        st.markdown(
            "- Fixture mode uses deterministic **stand-in agents and scripted users**. Its pass/fail results test the "
            "harness and the prompt-design hypotheses; they are **not** measurements of a real LLM. Token and latency "
            "numbers in fixture mode are simulated and labelled everywhere.\n"
            "- The scenario world is a single fictional support domain (Northstar Home Goods) with 5 policies; it is a "
            "depth-first harness, not a general-purpose simulator.\n"
            "- Required explanation terms are checked lexically (synonym groups), not semantically; a correct paraphrase "
            "using different words could be marked incomplete.\n"
            "- Live mode uses an LLM-simulated customer; its behaviour varies with the model and is less reproducible "
            "than fixture mode.\n"
            "- The mutation lab measures detection of seeded fixture defects; it is evidence the checks fire, not a "
            "proof of coverage against every possible failure."
        )

    st.divider()
    st.markdown("##### Build a report")
    runs = _completed_runs(session, limit=100)
    if not runs:
        _no_runs_notice()
        return
    by_id = {r["id"]: r for r in runs}
    ids = [r["id"] for r in runs]
    rc1, rc2 = st.columns([1.2, 1.2])
    with rc1:
        candidate_id = st.selectbox("Run", ids, format_func=lambda rid: _run_option_label(by_id[rid]), key="report_run")
    with rc2:
        baseline_id = st.selectbox(
            "Compare against baseline (optional)",
            ["None"] + ids,
            format_func=lambda rid: "No comparison" if rid == "None" else _run_option_label(by_id[rid]),
            key="report_baseline",
        )
    rc3, rc4, rc5 = st.columns(3)
    with rc3:
        include_transcripts = st.checkbox("Include failure transcripts", value=False, key="report_transcripts")
    with rc4:
        include_lab = st.checkbox("Include latest mutation lab", value=True, key="report_lab")
    with rc5:
        max_failures = st.number_input("Max failures to list", min_value=1, max_value=60, value=12, key="report_max_failures")

    if st.button("Generate report", type="primary", key="report_generate"):
        run = service.get_run(session, candidate_id, include_results=True)
        comparisons = []
        if baseline_id != "None" and baseline_id != candidate_id:
            try:
                comparisons.append(service.compare_run_ids(session, baseline_id, candidate_id))
            except ValueError as exc:
                st.error(str(exc))
        lab = service.latest_mutation_lab(session) if include_lab else None
        st.session_state["generated_report"] = render_run_report(
            run,
            comparisons=comparisons,
            mutation_lab=lab,
            include_transcripts=bool(include_transcripts),
            max_failures=int(max_failures),
        )
        st.session_state["generated_report_name"] = f"actionautopsy_report_{candidate_id}.md"

    if st.session_state.get("generated_report"):
        report = st.session_state["generated_report"]
        st.download_button(
            "Download report (.md)",
            data=report,
            file_name=st.session_state.get("generated_report_name", "actionautopsy_report.md"),
            mime="text/markdown",
        )
        with st.container(border=True):
            st.markdown(report)


def main() -> None:
    st.set_page_config(page_title="Action Autopsy", page_icon="🩺", layout="wide", initial_sidebar_state="expanded")
    st.markdown(CSS, unsafe_allow_html=True)

    with db_session() as session:
        with st.sidebar:
            st.markdown("## Action Autopsy")
            st.caption("Crash-test your AI agents. Examine every action.")
            if "page" not in st.session_state:
                st.session_state["page"] = PAGES[0]
            page = st.radio("Workspace", PAGES, key="page")
            st.divider()
            settings = get_settings()
            runs = service.list_runs(session, limit=200)
            completed = [r for r in runs if r["status"] == "completed"]
            st.caption(
                f"**Mode:** {'live provider configured' if settings.live_provider_configured else 'offline fixture only'}\n\n"
                f"**Database:** `{session.get_bind().dialect.name}`\n\n"
                f"**Scenarios:** {len(service.list_scenarios())}\n\n"
                f"**Saved runs:** {len(completed)} · **Labs:** {len(service.list_mutation_labs(session, limit=100))}"
            )
            st.caption("Fixture runs are deterministic simulations. Metrics are labelled simulated wherever they appear.")
            st.caption(f"API docs: http://127.0.0.1:8000/docs")
            st.caption(f"Action Autopsy v{__version__}")

        if page == "Overview & Run":
            page_overview(session)
        elif page == "Failure Explorer":
            page_failure_explorer(session)
        elif page == "Compare Versions":
            page_compare(session)
        elif page == "Mutation Lab":
            page_mutation_lab(session)
        elif page == "Agent Prompts":
            page_agent_prompts(session)
        elif page == "Scenarios":
            page_scenarios(session)
        elif page == "Methodology & Report":
            page_methodology(session)


main()
