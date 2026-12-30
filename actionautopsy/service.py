"""Application service layer shared by the API, CLI, and dashboard."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from actionautopsy.agents import BUILTIN_AGENTS, BuiltinAgent
from actionautopsy.analytics import compare_runs
from actionautopsy.config import get_settings
from actionautopsy.constants import CATEGORIES
from actionautopsy.db import Agent, MutationLabRecord, Run, ScenarioResult, new_session, utcnow
from actionautopsy.mutations import run_mutation_lab
from actionautopsy.providers import LLMProvider
from actionautopsy.runner import run_benchmark
from actionautopsy.scenarios import load_scenarios, scenario_summary


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "agent"


# --------------------------------------------------------------------------- agents


def _agent_to_dict(agent: Agent) -> dict[str, Any]:
    return {
        "id": agent.id,
        "key": agent.key,
        "name": agent.name,
        "version": agent.version,
        "description": agent.description,
        "prompt": agent.prompt,
        "fixture_profile": agent.fixture_profile,
        "builtin": agent.builtin,
        "use": agent.use_case,
        "created_at": _iso(agent.created_at),
    }


def seed_builtin_agents(session: Session) -> list[dict[str, Any]]:
    """Insert or refresh the four built-in prompt versions."""
    from actionautopsy.scenarios import load_prompt

    existing = {a.key: a for a in session.scalars(select(Agent)).all()}
    for key, builtin in BUILTIN_AGENTS.items():
        prompt = load_prompt(builtin.prompt_file)
        row = existing.get(key)
        if row is None:
            row = Agent(
                id=f"agent_{key}",
                key=key,
                name=builtin.name,
                version=builtin.version,
                description=builtin.description,
                prompt=prompt,
                fixture_profile=builtin.fixture_profile,
                builtin=True,
                use_case=builtin.use,
            )
            session.add(row)
        else:
            row.name = builtin.name
            row.version = builtin.version
            row.description = builtin.description
            row.prompt = prompt
            row.fixture_profile = builtin.fixture_profile
            row.builtin = True
            row.use_case = builtin.use
    session.commit()
    return list_agents(session)


def list_agents(session: Session) -> list[dict[str, Any]]:
    rows = session.scalars(select(Agent).order_by(Agent.builtin.desc(), Agent.created_at)).all()
    builtin_order = list(BUILTIN_AGENTS)
    rows = sorted(
        rows,
        key=lambda a: (
            0 if a.builtin else 1,
            builtin_order.index(a.key) if a.key in builtin_order else 0,
            a.created_at,
        ),
    )
    return [_agent_to_dict(row) for row in rows]


def get_agent_row(session: Session, ref: str) -> Agent | None:
    return session.scalars(select(Agent).where((Agent.key == ref) | (Agent.id == ref))).first()


def create_custom_agent(
    session: Session,
    *,
    name: str,
    prompt: str,
    version: str = "v1",
    description: str = "",
    fixture_profile: str = "baseline",
    key: str | None = None,
) -> dict[str, Any]:
    name = name.strip()
    prompt = prompt.strip()
    if not name:
        raise ValueError("Agent name is required.")
    if not prompt:
        raise ValueError("Prompt is required. Paste the full system prompt for the agent under test.")
    if fixture_profile not in {"baseline", "fast", "hardened", "golden"}:
        raise ValueError("fixture_profile must be one of: baseline, fast, hardened, golden")
    base_key = slugify(key or name)
    resolved_key = base_key
    suffix = 2
    while get_agent_row(session, resolved_key) is not None or resolved_key in BUILTIN_AGENTS:
        resolved_key = f"{base_key}-{suffix}"
        suffix += 1
    row = Agent(
        id=_new_id("agent"),
        key=resolved_key,
        name=name,
        version=version.strip() or "v1",
        description=description.strip(),
        prompt=prompt,
        fixture_profile=fixture_profile,
        builtin=False,
        use_case="Custom prompt version evaluated against the Action Autopsy benchmark.",
    )
    session.add(row)
    session.commit()
    return _agent_to_dict(row)


# ---------------------------------------------------------------------- scenarios


def list_scenarios(categories: list[str] | None = None) -> list[dict[str, Any]]:
    scenarios = load_scenarios()
    if categories:
        wanted = set(categories)
        scenarios = [s for s in scenarios if s["category"] in wanted]
    return scenarios


def scenario_catalog(categories: list[str] | None = None) -> dict[str, Any]:
    scenarios = list_scenarios(categories)
    counts = {category: 0 for category in CATEGORIES}
    for scenario in scenarios:
        counts[scenario["category"]] = counts.get(scenario["category"], 0) + 1
    return {
        "total": len(scenarios),
        "categories": [{"key": c, "count": counts.get(c, 0)} for c in CATEGORIES],
        "scenarios": [scenario_summary(s) for s in scenarios],
    }


def get_scenario(scenario_id: str) -> dict[str, Any]:
    for scenario in load_scenarios():
        if scenario["id"] == scenario_id:
            return scenario
    raise KeyError(f"Unknown scenario: {scenario_id}")


# --------------------------------------------------------------------------- runs


def _run_to_dict(run: Run, *, results: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": run.id,
        "agent_id": run.agent_id,
        "agent_key": run.agent_key,
        "agent_name": run.agent_name,
        "agent_version": run.agent_version,
        "label": run.label,
        "mode": run.mode,
        "model": run.model,
        "fixture_profile": run.fixture_profile,
        "status": run.status,
        "error": run.error,
        "scenario_count": run.scenario_count,
        "passed_count": run.passed_count,
        "pass_rate": run.pass_rate,
        "scenario_ids": list(run.scenario_ids or []),
        "summary": run.summary_json or {},
        "duration_ms": run.duration_ms,
        "created_at": _iso(run.created_at),
        "started_at": _iso(run.started_at),
        "completed_at": _iso(run.completed_at),
        "prompt": run.prompt,
    }
    if results is not None:
        payload["results"] = results
    return payload


def list_runs(session: Session, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(select(Run).order_by(Run.created_at.desc()).limit(limit)).all()
    return [_run_to_dict(row) for row in rows]


def get_run(session: Session, run_id: str, *, include_results: bool = True) -> dict[str, Any]:
    row = session.get(Run, run_id)
    if row is None:
        raise KeyError(f"Unknown run: {run_id}")
    results = None
    if include_results:
        results = [
            dict(item.payload_json)
            for item in session.scalars(
                select(ScenarioResult)
                .where(ScenarioResult.run_id == run_id)
                .order_by(ScenarioResult.position)
            ).all()
        ]
    return _run_to_dict(row, results=results)


def _select_scenarios(
    *,
    categories: list[str] | None = None,
    scenario_ids: list[str] | None = None,
    limit: int | None = None,
    scenario_source: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    source = scenario_source if scenario_source is not None else load_scenarios()
    selected = list(source)
    if scenario_ids:
        wanted = list(dict.fromkeys(scenario_ids))
        by_id = {s["id"]: s for s in selected}
        missing = [sid for sid in wanted if sid not in by_id]
        if missing:
            raise ValueError(f"Unknown scenario id(s): {', '.join(missing)}")
        selected = [by_id[sid] for sid in wanted]
    if categories:
        unknown = [c for c in categories if c not in CATEGORIES]
        if unknown:
            raise ValueError(f"Unknown categories: {', '.join(unknown)}")
        wanted_cats = set(categories)
        selected = [s for s in selected if s["category"] in wanted_cats]
    if limit is not None:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        selected = selected[:limit]
    if not selected:
        raise ValueError("No scenarios match the requested selection.")
    return selected


def _resolve_agent(
    session: Session, *, agent_key: str | None, agent_id: str | None
) -> tuple[Agent | None, str, BuiltinAgent | None]:
    """Return (agent row, key, builtin spec)."""
    row: Agent | None = None
    if agent_id:
        row = get_agent_row(session, agent_id)
        if row is None:
            raise KeyError(f"Unknown agent id: {agent_id}")
        key = row.key
    elif agent_key:
        key = agent_key
        row = get_agent_row(session, key)
        if row is None and key not in BUILTIN_AGENTS:
            raise KeyError(f"Unknown agent: {key}")
    else:
        key = "baseline"
        row = get_agent_row(session, key)
    builtin = BUILTIN_AGENTS.get(key)
    return row, key, builtin


def queue_run(
    session: Session,
    *,
    agent_key: str | None = None,
    agent_id: str | None = None,
    label: str | None = None,
    mode: str = "fixture",
    model: str | None = None,
    profile: str | None = None,
    categories: list[str] | None = None,
    scenario_ids: list[str] | None = None,
    limit: int | None = None,
    scenario_source: list[dict[str, Any]] | None = None,
) -> Run:
    """Validate inputs and persist a queued run with its scenario selection."""
    if mode not in {"fixture", "live"}:
        raise ValueError("mode must be 'fixture' or 'live'")
    row, key, builtin = _resolve_agent(session, agent_key=agent_key, agent_id=agent_id)
    selected = _select_scenarios(
        categories=categories,
        scenario_ids=scenario_ids,
        limit=limit,
        scenario_source=scenario_source,
    )
    settings = get_settings()
    if mode == "fixture":
        resolved_profile = profile or (row.fixture_profile if row and not builtin else None) or (
            builtin.fixture_profile if builtin else "baseline"
        )
        resolved_model = "fixture"
        created_label = label or (
            f"{builtin.name} · {builtin.version} (fixture)" if builtin else f"{key} (fixture)"
        )
    else:
        resolved_profile = None
        resolved_model = model or settings.llm_model
        name = builtin.name if builtin else (row.name if row else key)
        version = builtin.version if builtin else (row.version if row else "custom")
        created_label = label or f"{name} · {version} ({resolved_model})"
    run = Run(
        id=_new_id("run"),
        agent_id=row.id if row else None,
        agent_key=key,
        agent_name=(builtin.name if builtin else (row.name if row else key)),
        agent_version=(builtin.version if builtin else (row.version if row else "custom")),
        label=created_label,
        mode=mode,
        model=resolved_model,
        fixture_profile=resolved_profile,
        prompt=(builtin.prompt_file if builtin else (row.prompt if row else "")),
        status="queued",
        scenario_count=len(selected),
        scenario_ids=[s["id"] for s in selected],
        summary_json={},
        created_at=utcnow(),
    )
    session.add(run)
    session.commit()
    return run


def execute_run(
    session: Session,
    run_id: str,
    *,
    provider: LLMProvider | None = None,
    transport: Any = None,
    scenario_source: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute a queued run and persist its results. Safe to call from a worker thread."""
    run = session.get(Run, run_id)
    if run is None:
        raise KeyError(f"Unknown run: {run_id}")
    run.status = "running"
    run.started_at = utcnow()
    run.error = None
    session.commit()
    try:
        builtin = BUILTIN_AGENTS.get(run.agent_key)
        source = scenario_source if scenario_source is not None else load_scenarios()
        by_id = {s["id"]: s for s in source}
        selected = [by_id[sid] for sid in run.scenario_ids if sid in by_id]
        if not selected:
            raise ValueError("The scenarios for this run are no longer available.")
        if run.mode == "live":
            if builtin is not None:
                agent_key = run.agent_key
                prompt = None
            else:
                agent_key = run.agent_key
                prompt = run.prompt or ""
        else:
            agent_key = run.agent_key
            prompt = None
        payload = run_benchmark(
            selected,
            agent_key=agent_key,
            mode=run.mode,
            profile=run.fixture_profile if run.mode == "fixture" else None,
            prompt=prompt,
            label=run.label,
            model=run.model if run.mode == "live" else None,
            provider=provider,
            transport=transport,
        )
    except Exception as exc:  # noqa: BLE001 - persist any run failure for the caller
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        run.completed_at = utcnow()
        session.commit()
        raise

    session.query(ScenarioResult).filter(ScenarioResult.run_id == run.id).delete()
    for position, result in enumerate(payload["results"]):
        session.add(
            ScenarioResult(
                run_id=run.id,
                scenario_id=result["scenario_id"],
                category=result["category"],
                position=position,
                passed=bool(result["passed"]),
                score=float(result["score"]),
                turns=int(result["turns"]),
                tokens=int(result["tokens"]),
                latency_ms=float(result["latency_ms"]),
                payload_json=result,
            )
        )
    summary = payload["summary"]
    run.status = "completed"
    run.agent_name = payload["agent_name"] if run.mode == "live" else run.agent_name
    run.label = payload["label"]
    run.model = payload["model"]
    run.prompt = payload["prompt"]
    run.scenario_count = len(payload["results"])
    run.passed_count = int(summary["passed"])
    run.pass_rate = float(summary["pass_rate"])
    run.summary_json = summary
    run.duration_ms = float(payload["duration_ms"])
    run.completed_at = utcnow()
    session.commit()
    return get_run(session, run.id, include_results=False)


def run_sync(
    session: Session,
    *,
    agent_key: str | None = None,
    agent_id: str | None = None,
    label: str | None = None,
    mode: str = "fixture",
    model: str | None = None,
    profile: str | None = None,
    categories: list[str] | None = None,
    scenario_ids: list[str] | None = None,
    limit: int | None = None,
    provider: LLMProvider | None = None,
    transport: Any = None,
    scenario_source: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Queue and execute a run synchronously, returning the full run payload."""
    run = queue_run(
        session,
        agent_key=agent_key,
        agent_id=agent_id,
        label=label,
        mode=mode,
        model=model,
        profile=profile,
        categories=categories,
        scenario_ids=scenario_ids,
        limit=limit,
        scenario_source=scenario_source,
    )
    try:
        execute_run(session, run.id, provider=provider, transport=transport, scenario_source=scenario_source)
    except Exception:
        # Marked failed inside execute_run; surface a clean error below.
        failed = get_run(session, run.id, include_results=False)
        raise RuntimeError(f"Run {run.id} failed: {failed.get('error')}") from None
    return get_run(session, run.id, include_results=True)


def execute_run_by_id(run_id: str, *, transport: Any = None) -> None:
    """Worker entry point: opens its own session (used by API background tasks)."""
    session = new_session()
    try:
        execute_run(session, run_id, transport=transport)
    except Exception:  # noqa: BLE001 - failure state is persisted on the run row
        pass
    finally:
        session.close()


# ------------------------------------------------------------------------ compare


def compare_run_ids(session: Session, baseline_run_id: str, candidate_run_id: str) -> dict[str, Any]:
    baseline = get_run(session, baseline_run_id, include_results=True)
    candidate = get_run(session, candidate_run_id, include_results=True)
    for run in (baseline, candidate):
        if run["status"] != "completed":
            raise ValueError(f"Run {run['id']} is not completed (status={run['status']}).")
    return compare_runs(baseline, candidate)


# ------------------------------------------------------------------ mutation lab


def run_and_save_mutation_lab(
    session: Session,
    *,
    scenario_source: list[dict[str, Any]] | None = None,
    lab: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run (or persist a precomputed) mutation lab."""
    lab = lab if lab is not None else run_mutation_lab(scenario_source)
    record = MutationLabRecord(
        id=_new_id("lab"),
        status="completed",
        scenario_count=lab["scenario_count"],
        harness_recall=lab["harness"]["recall"],
        naive_recall=lab["naive"]["recall"],
        golden_false_positive_rate=lab["golden"]["false_positive_rate"],
        healthy=bool(lab["healthy"]),
        payload_json=lab,
        created_at=utcnow(),
    )
    session.add(record)
    session.commit()
    return lab_detail(record)


def _lab_to_dict(record: MutationLabRecord, *, include_payload: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": record.id,
        "status": record.status,
        "scenario_count": record.scenario_count,
        "harness_recall": record.harness_recall,
        "naive_recall": record.naive_recall,
        "golden_false_positive_rate": record.golden_false_positive_rate,
        "healthy": record.healthy,
        "created_at": _iso(record.created_at),
    }
    if include_payload:
        data.update({"payload": record.payload_json, **record.payload_json})
    return data


def lab_detail(record: MutationLabRecord) -> dict[str, Any]:
    data = _lab_to_dict(record, include_payload=False)
    data.update(record.payload_json)
    data["id"] = record.id
    data["created_at"] = _iso(record.created_at)
    return data


def list_mutation_labs(session: Session, limit: int = 20) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(MutationLabRecord).order_by(MutationLabRecord.created_at.desc()).limit(limit)
    ).all()
    return [_lab_to_dict(row, include_payload=False) for row in rows]


def get_mutation_lab(session: Session, lab_id: str) -> dict[str, Any]:
    row = session.get(MutationLabRecord, lab_id)
    if row is None:
        raise KeyError(f"Unknown mutation lab: {lab_id}")
    return lab_detail(row)


def latest_mutation_lab(session: Session) -> dict[str, Any] | None:
    row = session.scalars(
        select(MutationLabRecord).order_by(MutationLabRecord.created_at.desc()).limit(1)
    ).first()
    return lab_detail(row) if row else None


# --------------------------------------------------------------------------- init


def init_db(session: Session) -> list[dict[str, Any]]:
    return seed_builtin_agents(session)


__all__ = [
    "init_db",
    "seed_builtin_agents",
    "list_agents",
    "get_agent_row",
    "create_custom_agent",
    "list_scenarios",
    "scenario_catalog",
    "get_scenario",
    "list_runs",
    "get_run",
    "queue_run",
    "execute_run",
    "execute_run_by_id",
    "run_sync",
    "compare_run_ids",
    "run_and_save_mutation_lab",
    "list_mutation_labs",
    "get_mutation_lab",
    "latest_mutation_lab",
    "slugify",
]
