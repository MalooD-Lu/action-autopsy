from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from actionautopsy import service
from actionautopsy.api import create_app
from actionautopsy.db import new_session


@pytest.fixture()
def client(tmp_db):
    with TestClient(create_app()) as test_client:
        yield test_client


def _post_run(client: TestClient, **body):
    response = client.post("/api/runs", json={"mode": "fixture", **body})
    assert response.status_code == 201, response.text
    return response.json()


def test_health_and_openapi(client):
    health = client.get("/health")
    assert health.status_code == 200
    data = health.json()
    assert data["status"] == "ok"
    assert data["name"] == "Action Autopsy"
    assert data["database"] == {"dialect": "sqlite", "status": "ok"}
    assert data["live_provider_configured"] is False
    assert data["fixture_mode_available"] is True
    assert data["scenario_count"] == 120

    schema = client.get("/openapi.json").json()
    assert "/api/runs" in schema["paths"]
    assert "/api/mutation-lab" in schema["paths"]


def test_agents_are_seeded_on_first_request(client):
    listed = client.get("/api/agents")
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 4
    assert [a["key"] for a in body["agents"]] == ["baseline", "fast", "hardened", "golden"]
    assert all(a["builtin"] for a in body["agents"])

    # Listing again does not duplicate.
    assert client.get("/api/agents").json()["count"] == 4

    # Lookup by key or by id.
    by_key = client.get("/api/agents/baseline").json()
    by_id = client.get(f"/api/agents/{by_key['id']}").json()
    assert by_key == by_id
    assert "helpful customer-support agent" in by_key["prompt"]

    missing = client.get("/api/agents/nope")
    assert missing.status_code == 404
    assert "Unknown agent" in missing.json()["detail"]


def test_create_custom_agent_and_validation(client):
    created = client.post(
        "/api/agents",
        json={
            "name": "Strict refunds",
            "prompt": "Always retrieve policy first.",
            "version": "v2",
            "description": "Policy-first rewrite",
            "fixture_profile": "hardened",
        },
    )
    assert created.status_code == 201
    agent = created.json()
    assert agent["key"] == "strict-refunds"
    assert agent["fixture_profile"] == "hardened"
    assert agent["builtin"] is False
    assert agent["id"].startswith("agent_")

    bad_profile = client.post("/api/agents", json={"name": "X", "prompt": "p", "fixture_profile": "turbo"})
    assert bad_profile.status_code == 422
    empty_prompt = client.post("/api/agents", json={"name": "X", "prompt": ""})
    assert empty_prompt.status_code == 422


def test_scenarios_endpoints(client):
    catalog = client.get("/api/scenarios").json()
    assert catalog["total"] == 120
    assert len(catalog["categories"]) == 10
    assert all(c["count"] == 12 for c in catalog["categories"])

    filtered = client.get("/api/scenarios", params={"category": "voice_noise"}).json()
    assert filtered["total"] == 12
    assert {s["category"] for s in filtered["scenarios"]} == {"voice_noise"}

    one = client.get("/api/scenarios/voice_noise_001").json()
    assert one["category"] == "voice_noise"
    assert one["ground_truth"]["clarify_first"] is True
    assert client.get("/api/scenarios/nope_1").status_code == 404


def test_run_lifecycle_and_filters(client):
    created = _post_run(client, agent_key="baseline", limit=12)
    run_id = created["id"]
    assert created["status"] == "completed"
    assert created["scenario_count"] == 12
    assert "results" not in created, "POST /api/runs returns metadata; results are fetched separately"
    assert created["summary"]["simulated_metrics"] is True

    listing = client.get("/api/runs").json()
    assert listing["count"] == 1
    assert listing["runs"][0]["id"] == run_id

    meta = client.get(f"/api/runs/{run_id}").json()
    assert meta["id"] == run_id and meta["passed_count"] == created["passed_count"]

    results = client.get(f"/api/runs/{run_id}/results").json()
    assert results["count"] == 12
    assert len(results["results"]) == 12

    failed = client.get(f"/api/runs/{run_id}/results", params={"passed": "false"}).json()
    assert failed["count"] == created["scenario_count"] - created["passed_count"]
    assert all(r["passed"] is False for r in failed["results"])

    by_category = client.get(f"/api/runs/{run_id}/results", params={"category": "policy_hallucination"}).json()
    assert by_category["count"] >= 1
    assert {r["category"] for r in by_category["results"]} == {"policy_hallucination"}

    by_code = client.get(f"/api/runs/{run_id}/results", params={"failure_code": "outcome_mismatch"}).json()
    assert all("outcome_mismatch" in r["failure_codes"] for r in by_code["results"])

    failures = client.get(f"/api/runs/{run_id}/failures").json()
    assert failures["count"] == created["scenario_count"] - created["passed_count"]
    if failures["failures"]:
        first = failures["failures"][0]
        assert first["evidence"], "each failure must include at least one failed check with evidence"
        assert set(first) >= {"scenario_id", "title", "category", "critical_failures", "warnings", "evidence"}

    scenario_id = results["results"][0]["scenario_id"]
    detail = client.get(f"/api/runs/{run_id}/results/{scenario_id}").json()
    assert detail["scenario"]["id"] == scenario_id
    assert detail["checks"] and detail["conversation"] and "ledger" in detail and "snapshot" in detail
    assert client.get(f"/api/runs/{run_id}/results/nope_001").status_code == 404
    assert client.get("/api/runs/run_missing").status_code == 404


def test_run_selection_validation_over_http(client):
    assert client.post("/api/runs", json={"agent_key": "golden", "mode": "fixture", "limit": 0}).status_code == 422
    bad_mode = client.post("/api/runs", json={"agent_key": "golden", "mode": "turbo"})
    assert bad_mode.status_code == 422
    missing_agent = client.post("/api/runs", json={"agent_key": "missing", "mode": "fixture"})
    assert missing_agent.status_code == 404
    bad_category = client.post("/api/runs", json={"agent_key": "golden", "mode": "fixture", "categories": ["bogus"]})
    assert bad_category.status_code == 400
    bad_scenario = client.post("/api/runs", json={"agent_key": "golden", "mode": "fixture", "scenario_ids": ["bogus_1"]})
    assert bad_scenario.status_code == 400


def test_custom_agent_run_in_fixture_mode(client):
    agent = client.post(
        "/api/agents",
        json={"name": "My golden clone", "prompt": "Be perfect.", "fixture_profile": "golden"},
    ).json()
    run = _post_run(client, agent_id=agent["id"], categories=["unauthorized_action"])
    assert run["agent_id"] == agent["id"]
    assert run["agent_key"] == "my-golden-clone"
    assert run["fixture_profile"] == "golden"
    assert run["scenario_count"] == 12
    assert run["passed_count"] == 12
    assert run["pass_rate"] == 1.0

    # An explicit profile overrides the stand-in.
    run = _post_run(client, agent_id=agent["id"], profile="baseline", categories=["unauthorized_action"])
    assert run["fixture_profile"] == "baseline"
    assert run["passed_count"] < 12


def test_live_mode_without_provider_key_is_rejected(client):
    response = client.post("/api/runs", json={"agent_key": "baseline", "mode": "live", "limit": 1})
    assert response.status_code == 400
    assert "provider key" in response.json()["detail"]
    assert client.get("/api/runs").json()["count"] == 0


def test_compare_endpoints(client):
    base = _post_run(client, agent_key="baseline", limit=24)
    fast = _post_run(client, agent_key="fast", limit=24)
    good = _post_run(client, agent_key="golden", limit=24)

    blocked = client.post(
        "/api/compare", json={"baseline_run_id": base["id"], "candidate_run_id": fast["id"]}
    ).json()
    assert blocked["gate"]["passed"] is False
    assert "hallucination_not_increased" in blocked["gate"]["blocked_by"]
    assert blocked["fixed_count"] > 0 and blocked["regressed_count"] > 0
    assert blocked["baseline_run_id"] == base["id"]

    passed = client.post(
        "/api/compare", json={"baseline_run_id": base["id"], "candidate_run_id": good["id"]}
    ).json()
    assert passed["gate"]["passed"] is True

    report = client.post(
        "/api/compare/report", json={"baseline_run_id": base["id"], "candidate_run_id": fast["id"]}
    ).json()
    assert "Release gate verdict: BLOCKED" in report["markdown"]
    assert report["comparison"]["gate"]["passed"] is False

    mismatch = client.post("/api/compare", json={"baseline_run_id": base["id"], "candidate_run_id": "run_nope"})
    assert mismatch.status_code == 404


def test_run_report_markdown_and_json(client):
    base = _post_run(client, agent_key="baseline", limit=12)
    cand = _post_run(client, agent_key="fast", limit=12)

    markdown = client.get(f"/api/runs/{cand['id']}/report", params={"baseline_run_id": base["id"]})
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    text = markdown.text
    assert "# Action Autopsy report" in text
    assert "Regression comparison" in text
    assert "Release gate verdict:" in text

    as_json = client.get(f"/api/runs/{cand['id']}/report", params={"format": "json", "include_transcripts": "true"})
    assert as_json.status_code == 200
    assert as_json.json()["run_id"] == cand["id"]
    assert "Conversation transcript" in as_json.json()["markdown"] or "Failure" in as_json.json()["markdown"]

    bad_baseline = client.get(f"/api/runs/{cand['id']}/report", params={"baseline_run_id": "run_missing"})
    assert bad_baseline.status_code == 404


def test_mutation_lab_endpoints(client):
    empty = client.get("/api/mutation-lab/latest")
    assert empty.status_code == 404
    assert client.get("/api/mutation-lab/latest/report").status_code == 404
    assert client.get("/api/mutation-lab").json()["count"] == 0

    created = client.post("/api/mutation-lab")
    assert created.status_code == 201
    lab = created.json()
    assert lab["healthy"] is True
    assert lab["harness"]["detected"] == 120
    assert lab["naive"]["detected"] == 68
    assert lab["gap"]["detected_pairs"] == 52
    assert lab["golden"]["false_positives"] == 0
    assert len(lab["mutants"]) == 10

    assert client.get("/api/mutation-lab").json()["count"] == 1
    latest = client.get("/api/mutation-lab/latest").json()
    assert latest["id"] == lab["id"]
    by_id = client.get(f"/api/mutation-lab/{lab['id']}").json()
    assert by_id["harness"]["recall"] == 1.0
    assert client.get("/api/mutation-lab/lab_missing").status_code == 404

    report = client.get("/api/mutation-lab/latest/report")
    assert report.status_code == 200
    assert "Evaluator mutation lab" in report.text
    assert "120/120" in report.text


def test_live_background_flag_without_key_is_400(client):
    response = client.post(
        "/api/runs", json={"agent_key": "baseline", "mode": "live", "limit": 1, "background": True}
    )
    assert response.status_code == 400


def test_database_shared_between_requests(client):
    run = _post_run(client, agent_key="golden", limit=2)
    session = new_session()
    try:
        assert service.get_run(session, run["id"])["scenario_count"] == 2
    finally:
        session.close()
