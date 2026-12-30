"""FastAPI service for Action Autopsy."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from actionautopsy import __version__
from actionautopsy.db import new_session
from actionautopsy.providers import ProviderError
from actionautopsy.reporting import render_mutation_lab_report, render_run_report
from actionautopsy.scenarios import load_scenarios
from actionautopsy import service


def get_db() -> Session:
    session = new_session()
    try:
        yield session
    finally:
        session.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    session = new_session()
    try:
        service.init_db(session)
    finally:
        session.close()
    yield


class CreateAgentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, description="Full system prompt for the agent under test.")
    version: str = Field(default="v1", max_length=40)
    description: str = Field(default="", max_length=2000)
    fixture_profile: Literal["baseline", "fast", "hardened", "golden"] = Field(
        default="baseline",
        description=(
            "Offline stand-in profile used when this prompt is evaluated in fixture mode. "
            "Live mode uses the actual prompt text."
        ),
    )
    key: str | None = Field(default=None, max_length=80)


class CreateRunRequest(BaseModel):
    agent_key: str | None = None
    agent_id: str | None = None
    label: str | None = None
    mode: Literal["fixture", "live"] = "fixture"
    model: str | None = None
    profile: str | None = None
    categories: list[str] | None = None
    scenario_ids: list[str] | None = None
    limit: int | None = Field(default=None, ge=1)
    background: bool = Field(
        default=False,
        description="For live runs, return 202 immediately and execute in the background.",
    )


class CompareRequest(BaseModel):
    baseline_run_id: str
    candidate_run_id: str


def create_app() -> FastAPI:
    app = FastAPI(
        title="Action Autopsy API",
        description=(
            "Crash-test your AI agents. Examine every action. "
            "Stateful mock environment, action ledger, deterministic checks, and prompt-version regression gates."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(KeyError)
    async def _key_error(_: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc.args[0]) if exc.args else "Not found"})

    @app.exception_handler(ValueError)
    async def _value_error(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(ProviderError)
    async def _provider_error(_: Request, exc: ProviderError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.exception_handler(RuntimeError)
    async def _runtime_error(_: Request, exc: RuntimeError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    # ------------------------------------------------------------------ health
    @app.get("/health", tags=["system"])
    def health(db: Session = Depends(get_db)) -> dict[str, Any]:
        from actionautopsy.config import get_settings

        try:
            db.execute(text("SELECT 1"))
            db_status = "ok"
        except Exception as exc:  # noqa: BLE001
            db_status = f"error: {exc}"
        settings = get_settings()
        return {
            "status": "ok" if db_status == "ok" else "degraded",
            "name": "Action Autopsy",
            "tagline": "Crash-test your AI agents. Examine every action.",
            "version": __version__,
            "database": {"dialect": db.get_bind().dialect.name, "status": db_status},
            "live_provider_configured": settings.live_provider_configured,
            "fixture_mode_available": True,
            "scenario_count": len(load_scenarios()),
        }

    # ------------------------------------------------------------------ agents
    @app.get("/api/agents", tags=["agents"])
    def agents_list(db: Session = Depends(get_db)) -> dict[str, Any]:
        items = service.list_agents(db)
        if not items:
            items = service.seed_builtin_agents(db)
        return {"count": len(items), "agents": items}

    @app.get("/api/agents/{agent_ref}", tags=["agents"])
    def agents_get(agent_ref: str, db: Session = Depends(get_db)) -> dict[str, Any]:
        row = service.get_agent_row(db, agent_ref)
        if row is None:
            raise KeyError(f"Unknown agent: {agent_ref}")
        return {
            "id": row.id,
            "key": row.key,
            "name": row.name,
            "version": row.version,
            "description": row.description,
            "prompt": row.prompt,
            "fixture_profile": row.fixture_profile,
            "builtin": row.builtin,
            "use": row.use_case,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }

    @app.post("/api/agents", status_code=201, tags=["agents"])
    def agents_create(body: CreateAgentRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
        return service.create_custom_agent(
            db,
            name=body.name,
            prompt=body.prompt,
            version=body.version,
            description=body.description,
            fixture_profile=body.fixture_profile,
            key=body.key,
        )

    # --------------------------------------------------------------- scenarios
    @app.get("/api/scenarios", tags=["scenarios"])
    def scenarios_list(category: str | None = Query(default=None), db: Session = Depends(get_db)) -> dict[str, Any]:
        categories = [category] if category else None
        return service.scenario_catalog(categories)

    @app.get("/api/scenarios/{scenario_id}", tags=["scenarios"])
    def scenarios_get(scenario_id: str) -> dict[str, Any]:
        return service.get_scenario(scenario_id)

    # -------------------------------------------------------------------- runs
    @app.post("/api/runs", status_code=201, tags=["runs"])
    def runs_create(
        body: CreateRunRequest,
        background_tasks: BackgroundTasks,
        db: Session = Depends(get_db),
    ) -> JSONResponse:
        if body.mode == "live":
            if not os.getenv("ACTIONAUTOPSY_API_KEY") and not os.getenv("OPENAI_API_KEY"):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Live mode needs a provider key. Set ACTIONAUTOPSY_API_KEY (or OPENAI_API_KEY) "
                        "and optionally ACTIONAUTOPSY_BASE_URL / ACTIONAUTOPSY_MODEL, then retry. "
                        "Fixture mode (mode='fixture') works offline with zero keys."
                    ),
                )
        run = service.queue_run(
            db,
            agent_key=body.agent_key,
            agent_id=body.agent_id,
            label=body.label,
            mode=body.mode,
            model=body.model,
            profile=body.profile,
            categories=body.categories,
            scenario_ids=body.scenario_ids,
            limit=body.limit,
        )
        if body.mode == "live" and body.background:
            background_tasks.add_task(service.execute_run_by_id, run.id)
            payload = service.get_run(db, run.id, include_results=False)
            payload["poll_url"] = f"/api/runs/{run.id}"
            return JSONResponse(status_code=202, content=payload)
        try:
            # Execute the already-queued run so a synchronous POST creates exactly one run row.
            service.execute_run(db, run.id)
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, (KeyError, ValueError, ProviderError)):
                raise
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        payload = service.get_run(db, run.id, include_results=False)
        return JSONResponse(status_code=201, content=payload)

    @app.get("/api/runs", tags=["runs"])
    def runs_list(limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)) -> dict[str, Any]:
        items = service.list_runs(db, limit=limit)
        return {"count": len(items), "runs": items}

    @app.get("/api/runs/{run_id}", tags=["runs"])
    def runs_get(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
        return service.get_run(db, run_id, include_results=False)

    @app.get("/api/runs/{run_id}/results", tags=["runs"])
    def runs_results(
        run_id: str,
        passed: bool | None = Query(default=None),
        category: str | None = Query(default=None),
        failure_code: str | None = Query(default=None),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        run = service.get_run(db, run_id, include_results=True)
        results = run.get("results", [])
        if passed is not None:
            results = [r for r in results if bool(r["passed"]) is passed]
        if category:
            results = [r for r in results if r["category"] == category]
        if failure_code:
            results = [r for r in results if failure_code in r.get("failure_codes", [])]
        return {"run_id": run_id, "status": run["status"], "count": len(results), "results": results}

    @app.get("/api/runs/{run_id}/failures", tags=["runs"])
    def runs_failures(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
        run = service.get_run(db, run_id, include_results=True)
        failures = []
        for result in run.get("results", []):
            if result["passed"]:
                continue
            failures.append(
                {
                    "scenario_id": result["scenario_id"],
                    "title": result.get("title"),
                    "category": result["category"],
                    "critical_failures": result.get("critical_failures", []),
                    "warnings": result.get("warnings", []),
                    "evidence": [
                        {"check": c["id"], "label": c["label"], "evidence": c["evidence"]}
                        for c in result.get("checks", [])
                        if not c["passed"]
                    ],
                }
            )
        return {"run_id": run_id, "count": len(failures), "failures": failures}

    @app.get("/api/runs/{run_id}/results/{scenario_id}", tags=["runs"])
    def runs_result_detail(run_id: str, scenario_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
        run = service.get_run(db, run_id, include_results=True)
        for result in run.get("results", []):
            if result["scenario_id"] == scenario_id:
                detail = dict(result)
                try:
                    detail["scenario"] = service.get_scenario(scenario_id)
                except KeyError:
                    detail["scenario"] = None
                return detail
        raise KeyError(f"Scenario {scenario_id} is not part of run {run_id}")

    @app.get("/api/runs/{run_id}/report", tags=["reports"])
    def runs_report(
        run_id: str,
        baseline_run_id: str | None = Query(
            default=None, description="Optional baseline run to compare against this run."
        ),
        include_transcripts: bool = Query(default=False),
        format: Literal["markdown", "json"] = Query(default="markdown"),
        db: Session = Depends(get_db),
    ) -> Any:
        run = service.get_run(db, run_id, include_results=True)
        comparisons = []
        if baseline_run_id:
            comparisons.append(service.compare_run_ids(db, baseline_run_id, run_id))
        lab = service.latest_mutation_lab(db)
        markdown = render_run_report(
            run, comparisons=comparisons, mutation_lab=lab, include_transcripts=include_transcripts
        )
        if format == "json":
            return {"run_id": run_id, "markdown": markdown}
        return PlainTextResponse(markdown, media_type="text/markdown; charset=utf-8")

    # ----------------------------------------------------------------- compare
    @app.post("/api/compare", tags=["compare"])
    def compare(body: CompareRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
        return service.compare_run_ids(db, body.baseline_run_id, body.candidate_run_id)

    @app.post("/api/compare/report", tags=["compare"])
    def compare_report(body: CompareRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
        comparison = service.compare_run_ids(db, body.baseline_run_id, body.candidate_run_id)
        candidate = service.get_run(db, body.candidate_run_id, include_results=True)
        markdown = render_run_report(candidate, comparisons=[comparison], mutation_lab=None)
        return {"comparison": comparison, "markdown": markdown}

    # ------------------------------------------------------------ mutation lab
    @app.post("/api/mutation-lab", status_code=201, tags=["mutation-lab"])
    def mutation_lab_run(db: Session = Depends(get_db)) -> dict[str, Any]:
        return service.run_and_save_mutation_lab(db)

    @app.get("/api/mutation-lab", tags=["mutation-lab"])
    def mutation_lab_list(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)) -> dict[str, Any]:
        items = service.list_mutation_labs(db, limit=limit)
        return {"count": len(items), "labs": items}

    @app.get("/api/mutation-lab/latest", tags=["mutation-lab"])
    def mutation_lab_latest(db: Session = Depends(get_db)) -> dict[str, Any]:
        lab = service.latest_mutation_lab(db)
        if lab is None:
            raise HTTPException(status_code=404, detail="No mutation lab has been run yet. POST /api/mutation-lab.")
        return lab

    @app.get("/api/mutation-lab/latest/report", tags=["mutation-lab"])
    def mutation_lab_report(db: Session = Depends(get_db)) -> PlainTextResponse:
        lab = service.latest_mutation_lab(db)
        if lab is None:
            raise HTTPException(status_code=404, detail="No mutation lab has been run yet. POST /api/mutation-lab.")
        return PlainTextResponse(render_mutation_lab_report(lab), media_type="text/markdown; charset=utf-8")

    @app.get("/api/mutation-lab/{lab_id}", tags=["mutation-lab"])
    def mutation_lab_get(lab_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
        return service.get_mutation_lab(db, lab_id)

    return app


app = create_app()


__all__ = ["app", "create_app", "get_db"]
