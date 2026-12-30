"""Command-line interface for Action Autopsy.

Usage:
    python -m actionautopsy demo
    python -m actionautopsy run --agent hardened
    python -m actionautopsy compare <baseline_run_id> <candidate_run_id>
    python -m actionautopsy mutation-lab
    python -m actionautopsy serve-api
    python -m actionautopsy serve-dashboard
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from actionautopsy import __version__
from actionautopsy.db import new_session
from actionautopsy.reporting import (
    comparison_brief,
    render_mutation_lab_report,
    render_run_report,
)
from actionautopsy.scenarios import load_scenarios
from actionautopsy import service

DEFAULT_REPORTS_DIR = Path("reports")


def _emit(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:  # pragma: no cover - legacy Windows consoles
        print(text.encode("ascii", "replace").decode("ascii"))


def _session():
    session = new_session()
    service.init_db(session)
    return session


def _parse_list(values: list[str] | None) -> list[str] | None:
    if not values:
        return None
    items: list[str] = []
    for value in values:
        for part in value.split(","):
            part = part.strip()
            if part:
                items.append(part)
    return items or None


def format_run_summary(run: dict[str, Any]) -> str:
    s = run["summary"]
    tag = "SIMULATED" if run.get("mode") == "fixture" else run.get("model", "live")
    lines = [
        f"Run {run['id']} — {run['label']}",
        f"  mode={run['mode']} ({tag}) · scenarios={s['scenario_count']} · duration={run.get('duration_ms', 0):.0f} ms",
        f"  pass_rate={s['pass_rate']:.1%} avg_score={s['avg_score']:.1%} "
        f"completion={s['conversation_completion_rate']:.1%}",
        f"  hallucination={s['hallucination_rate']:.1%} (false_actions={s['false_completion_rate']:.1%}, "
        f"policy={s['policy_hallucination_rate']:.1%})",
        f"  escalation_accuracy={s['escalation_accuracy']:.1%} privacy_clean={s['privacy_clean_rate']:.1%} "
        f"tool_error_rate={s['tool_error_rate']:.1%}",
        f"  avg_turns={s['avg_turns']} avg_tokens={s['avg_tokens']} p95_latency_ms={s['p95_latency_ms']}",
    ]
    counts = s.get("failure_counts") or {}
    if counts:
        lines.append("  failures: " + ", ".join(f"{code}={count}" for code, count in counts.items()))
    else:
        lines.append("  failures: none")
    return "\n".join(lines)


def format_category_table(summary: dict[str, Any]) -> str:
    lines = [f"{'category':24s} {'pass':>7s} {'rate':>7s} {'turns':>6s}  top failure codes"]
    for row in summary.get("category_breakdown", []):
        top = ", ".join(f"{f['code']}x{f['count']}" for f in row["top_failures"][:2]) or "-"
        lines.append(
            f"{row['category']:24s} {row['passed']:>3d}/{row['total']:<3d} "
            f"{row['pass_rate'] * 100:>6.1f}% {row['avg_turns']:>6.2f}  {top}"
        )
    return "\n".join(lines)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


# ------------------------------------------------------------------ commands


def cmd_seed(args: argparse.Namespace) -> int:
    session = _session()
    try:
        agents = service.list_agents(session)
        _emit(f"Database ready. {len(agents)} agents seeded:")
        for agent in agents:
            _emit(f"  {agent['key']:10s} {agent['version']:10s} {agent['name']}")
        _emit(f"Scenarios: {len(load_scenarios())}")
    finally:
        session.close()
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    session = _session()
    try:
        categories = _parse_list(args.category)
        scenario_ids = _parse_list(args.scenario)
        if not categories and not scenario_ids and not args.limit:
            _emit("Note: running the full 120-scenario benchmark (use --category or --limit for a subset).")
        if args.mode == "live":
            if not os.getenv("ACTIONAUTOPSY_API_KEY") and not os.getenv("OPENAI_API_KEY"):
                _emit(
                    "Live mode needs ACTIONAUTOPSY_API_KEY (or OPENAI_API_KEY). "
                    "Fixture mode works offline: omit --mode live."
                )
                return 2
        run = service.run_sync(
            session,
            agent_key=None if args.agent_id else args.agent,
            agent_id=args.agent_id,
            label=args.label,
            mode=args.mode,
            model=args.model,
            profile=args.profile,
            categories=categories,
            scenario_ids=scenario_ids,
            limit=args.limit,
        )
        _emit(format_run_summary(run))
        _emit("")
        _emit(format_category_table(run["summary"]))
        if args.json:
            _write(Path(args.json), json.dumps(run, indent=2, ensure_ascii=False))
            _emit(f"\nFull JSON written to {args.json}")
        if args.report:
            report = render_run_report(run, include_transcripts=args.transcripts)
            _write(Path(args.report), report)
            _emit(f"Markdown report written to {args.report}")
    finally:
        session.close()
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """Run the full reproducible offline demo and write reports."""
    session = _session()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    scenarios = load_scenarios()
    try:
        runs: dict[str, dict[str, Any]] = {}
        for key in ("baseline", "fast", "hardened"):
            _emit(f"Running {key} on {len(scenarios)} scenarios (fixture mode)...")
            runs[key] = service.run_sync(session, agent_key=key, mode="fixture")
        _emit("Running mutation lab...")
        lab = service.run_and_save_mutation_lab(session, scenario_source=scenarios)

        comp_fast = service.compare_run_ids(session, runs["baseline"]["id"], runs["fast"]["id"])
        comp_hardened = service.compare_run_ids(session, runs["baseline"]["id"], runs["hardened"]["id"])

        for key, run in runs.items():
            _write(out_dir / f"run_{key}.json", json.dumps(run, indent=2, ensure_ascii=False))
            _write(
                out_dir / f"report_{key}.md",
                render_run_report(run, comparisons=[], mutation_lab=None, include_transcripts=False),
            )
        _write(
            out_dir / "comparison_baseline_to_fast.md",
            render_run_report(
                runs["fast"],
                comparisons=[comp_fast],
                mutation_lab=None,
                include_transcripts=False,
            ),
        )
        _write(
            out_dir / "comparison_baseline_to_hardened.md",
            render_run_report(
                runs["hardened"],
                comparisons=[comp_hardened],
                mutation_lab=lab,
                include_transcripts=False,
            ),
        )
        _write(out_dir / "mutation_lab.md", render_mutation_lab_report(lab))
        _write(out_dir / "mutation_lab.json", json.dumps(lab, indent=2, ensure_ascii=False))
        demo_summary = {
            "generated_by": f"actionautopsy {__version__} — python -m actionautopsy demo",
            "mode": "fixture",
            "simulated": True,
            "scenario_count": len(scenarios),
            "runs": {
                key: {
                    "id": run["id"],
                    "label": run["label"],
                    "summary": run["summary"],
                }
                for key, run in runs.items()
            },
            "comparisons": {
                "baseline_to_fast": {
                    "gate": comp_fast["gate"],
                    "fixed": comp_fast["fixed_count"],
                    "regressed": comp_fast["regressed_count"],
                },
                "baseline_to_hardened": {
                    "gate": comp_hardened["gate"],
                    "fixed": comp_hardened["fixed_count"],
                    "regressed": comp_hardened["regressed_count"],
                },
            },
            "mutation_lab": {
                "id": lab["id"],
                "scenario_count": lab["scenario_count"],
                "harness": lab["harness"],
                "naive": lab["naive"],
                "gap": lab["gap"],
                "golden": lab["golden"],
                "healthy": lab["healthy"],
                "mutants": [
                    {
                        "defect": m["defect"],
                        "label": m["label"],
                        "target_category": m["target_category"],
                        "target_codes": m["target_codes"],
                        "harness_detected": m["harness_detected"],
                        "naive_detected": m["naive_detected"],
                        "scenario_count": m["scenario_count"],
                    }
                    for m in lab["mutants"]
                ],
            },
        }
        _write(out_dir / "demo_summary.json", json.dumps(demo_summary, indent=2, ensure_ascii=False))

        _emit("")
        for key, run in runs.items():
            _emit(format_run_summary(run))
            _emit("")
        _emit(f"Baseline → fast      : {comparison_brief(comp_fast)}")
        _emit("")
        _emit(f"Baseline → hardened  : {comparison_brief(comp_hardened)}")
        _emit("")
        _emit(
            f"Mutation lab: harness recall {lab['harness']['detected']}/{lab['scenario_count']} "
            f"({lab['harness']['recall']:.1%}) vs naive {lab['naive']['detected']}/{lab['scenario_count']} "
            f"({lab['naive']['recall']:.1%}); golden false positives {lab['golden']['false_positives']}/"
            f"{lab['golden']['scenarios_checked']}"
        )
        _emit(f"Reports written to {out_dir.resolve()}")
    finally:
        session.close()
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    session = _session()
    try:
        comparison = service.compare_run_ids(session, args.baseline, args.candidate)
        _emit(f"Baseline : {comparison['baseline_label']} ({args.baseline})")
        _emit(f"Candidate: {comparison['candidate_label']} ({args.candidate})")
        _emit("")
        _emit(comparison_brief(comparison))
        _emit("")
        _emit(f"{'metric':32s} {'baseline':>10s} {'candidate':>10s} {'delta':>10s}")
        for key, row in comparison["metrics"].items():
            _emit(f"{key:32s} {row['baseline']!s:>10s} {row['candidate']!s:>10s} {row['delta']!s:>10s}")
        if args.json:
            _write(Path(args.json), json.dumps(comparison, indent=2, ensure_ascii=False))
            _emit(f"\nComparison JSON written to {args.json}")
        if args.markdown:
            from actionautopsy.reporting import render_run_report

            candidate_run = service.get_run(session, args.candidate, include_results=True)
            _write(Path(args.markdown), render_run_report(candidate_run, comparisons=[comparison]))
            _emit(f"Markdown report written to {args.markdown}")
        if args.strict and not comparison["gate"]["passed"]:
            return 1
    finally:
        session.close()
    return 0


def cmd_mutation_lab(args: argparse.Namespace) -> int:
    session = _session()
    try:
        _emit("Running 10 mutants × 12 scenarios = 120 mutant-scenario pairs plus 120 golden controls...")
        lab = service.run_and_save_mutation_lab(session)
        _emit("")
        _emit(f"Full harness detection : {lab['harness']['detected']}/{lab['scenario_count']} ({lab['harness']['recall']:.1%})")
        _emit(f"Naive final-state only : {lab['naive']['detected']}/{lab['scenario_count']} ({lab['naive']['recall']:.1%})")
        _emit(f"Gap                    : {lab['gap']['detected_pairs']} pairs ({lab['gap']['recall_points']} points)")
        _emit(
            f"Golden false positives : {lab['golden']['false_positives']}/{lab['golden']['scenarios_checked']} "
            f"({lab['golden']['false_positive_rate']:.1%})"
        )
        _emit("")
        _emit(f"{'mutant':20s} {'target category':24s} {'harness':>8s} {'naive':>7s}")
        for mutant in lab["mutants"]:
            _emit(
                f"{mutant['defect']:20s} {mutant['target_category']:24s} "
                f"{mutant['harness_detected']:>4d}/{mutant['scenario_count']:<3d} "
                f"{mutant['naive_detected']:>3d}/{mutant['scenario_count']:<3d}"
            )
        if args.json:
            _write(Path(args.json), json.dumps(lab, indent=2, ensure_ascii=False))
            _emit(f"\nLab JSON written to {args.json}")
        if args.report:
            _write(Path(args.report), render_mutation_lab_report(lab))
            _emit(f"Lab report written to {args.report}")
        if args.strict and not lab["healthy"]:
            return 1
    finally:
        session.close()
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    session = _session()
    try:
        run = service.get_run(session, args.run_id, include_results=True)
        comparisons = []
        if args.baseline:
            comparisons.append(service.compare_run_ids(session, args.baseline, args.run_id))
        lab = service.latest_mutation_lab(session) if args.mutation_lab else None
        markdown = render_run_report(
            run,
            comparisons=comparisons,
            mutation_lab=lab,
            include_transcripts=args.transcripts,
            max_failures=args.max_failures,
        )
        if args.out:
            _write(Path(args.out), markdown)
            _emit(f"Report written to {args.out}")
        else:
            _emit(markdown)
    finally:
        session.close()
    return 0


def cmd_list_agents(args: argparse.Namespace) -> int:
    session = _session()
    try:
        for agent in service.list_agents(session):
            origin = "built-in" if agent["builtin"] else "custom"
            _emit(
                f"{agent['key']:22s} {agent['version']:10s} {origin:8s} profile={agent['fixture_profile'] or '-':9s} {agent['name']}"
            )
    finally:
        session.close()
    return 0


def cmd_list_runs(args: argparse.Namespace) -> int:
    session = _session()
    try:
        runs = service.list_runs(session, limit=args.limit)
        if not runs:
            _emit("No runs yet. Try: python -m actionautopsy demo")
            return 0
        for run in runs:
            _emit(
                f"{run['id']:18s} {run['status']:9s} {run['mode']:7s} pass={pct_text(run['pass_rate']):>6s} "
                f"{run['scenario_count']:>3d} scen  {run['label']}"
            )
    finally:
        session.close()
    return 0


def pct_text(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def cmd_serve_api(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "actionautopsy.api:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )
    return 0


def cmd_serve_dashboard(args: argparse.Namespace) -> int:
    import subprocess
    from pathlib import Path as _Path

    script = _Path(__file__).resolve().parent / "dashboard.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(script),
        "--server.port",
        str(args.port),
        "--server.address",
        args.host,
        "--browser.gatherUsageStats",
        "false",
    ]
    return subprocess.call(cmd)


# --------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="actionautopsy",
        description="Action Autopsy — crash-test your AI agents. Examine every action.",
    )
    parser.add_argument("--version", action="version", version=f"actionautopsy {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("seed", help="Create tables and seed built-in prompt versions.")
    p.set_defaults(func=cmd_seed)

    p = sub.add_parser("run", help="Run a benchmark for one agent.")
    p.add_argument("--agent", default="baseline", help="Built-in agent key (baseline, fast, hardened, golden).")
    p.add_argument("--agent-id", default=None, help="Custom or built-in agent id/key from the database.")
    p.add_argument("--mode", choices=["fixture", "live"], default="fixture")
    p.add_argument("--category", action="append", help="Category filter; repeat or comma-separate.")
    p.add_argument("--scenario", action="append", help="Scenario ID filter; repeat or comma-separate.")
    p.add_argument("--limit", type=int, default=None, help="Run at most N selected scenarios.")
    p.add_argument("--label", default=None)
    p.add_argument("--model", default=None, help="Live model override.")
    p.add_argument(
        "--profile",
        default=None,
        choices=["baseline", "fast", "hardened", "golden"],
        help="Fixture profile override.",
    )
    p.add_argument("--json", default=None, help="Write full run JSON to this path.")
    p.add_argument("--report", default=None, help="Write a markdown report to this path.")
    p.add_argument("--transcripts", action="store_true", help="Include conversation transcripts in the markdown report.")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("demo", help="Run the full offline demo and write reports.")
    p.add_argument("--out", default=str(DEFAULT_REPORTS_DIR), help="Report output directory (default: reports).")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("compare", help="Compare two runs and apply the release gate.")
    p.add_argument("baseline")
    p.add_argument("candidate")
    p.add_argument("--json", default=None, help="Write comparison JSON to this path.")
    p.add_argument("--markdown", default=None, help="Write a markdown comparison report to this path.")
    p.add_argument("--strict", action="store_true", help="Exit 1 when the release gate is blocked.")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("mutation-lab", help="Run evaluator mutation lab.")
    p.add_argument("--json", default=None)
    p.add_argument("--report", default=None)
    p.add_argument("--strict", action="store_true", help="Exit 1 if any mutant is missed or golden has false positives.")
    p.set_defaults(func=cmd_mutation_lab)

    p = sub.add_parser("report", help="Render a markdown report for a saved run.")
    p.add_argument("run_id")
    p.add_argument("--baseline", default=None, help="Optional baseline run id to compare against.")
    p.add_argument("--mutation-lab", action="store_true", help="Include the latest mutation lab section.")
    p.add_argument("--transcripts", action="store_true")
    p.add_argument("--max-failures", type=int, default=12)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("list-agents", help="List agent prompt versions.")
    p.set_defaults(func=cmd_list_agents)

    p = sub.add_parser("list-runs", help="List saved benchmark runs.")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_list_runs)

    from actionautopsy.config import get_settings

    settings = get_settings()
    p = sub.add_parser("serve-api", help="Start the FastAPI service.")
    p.add_argument("--host", default=settings.api_host, help="Bind host (default: ACTIONAUTOPSY_API_HOST or 127.0.0.1).")
    p.add_argument("--port", type=int, default=settings.api_port, help="Bind port (default: ACTIONAUTOPSY_API_PORT or 8000).")
    p.add_argument("--reload", action="store_true")
    p.set_defaults(func=cmd_serve_api)

    p = sub.add_parser("serve-dashboard", help="Start the Streamlit dashboard.")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8501)
    p.set_defaults(func=cmd_serve_dashboard)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
