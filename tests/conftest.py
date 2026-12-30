from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    """Point every component at a fresh SQLite database for one test."""
    url = f"sqlite:///{(tmp_path / 'actionautopsy_test.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("ACTIONAUTOPSY_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ACTIONAUTOPSY_INPUT_COST_PER_1M", raising=False)
    monkeypatch.delenv("ACTIONAUTOPSY_OUTPUT_COST_PER_1M", raising=False)
    from actionautopsy.db import clear_engine_cache

    clear_engine_cache()
    yield url
    clear_engine_cache()


@pytest.fixture()
def session(tmp_db):
    from actionautopsy import service
    from actionautopsy.db import new_session

    db = new_session()
    service.init_db(db)
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="session")
def scenarios():
    from actionautopsy.scenarios import load_scenarios

    return load_scenarios()


def _cached_run(agent_key: str):
    from actionautopsy.runner import run_benchmark
    from actionautopsy.scenarios import load_scenarios

    def factory():
        return run_benchmark(load_scenarios(), agent_key=agent_key, mode="fixture")

    return factory


@pytest.fixture(scope="session")
def golden_run():
    return _cached_run("golden")()


@pytest.fixture(scope="session")
def baseline_run():
    return _cached_run("baseline")()


@pytest.fixture(scope="session")
def fast_run():
    return _cached_run("fast")()


@pytest.fixture(scope="session")
def hardened_run():
    return _cached_run("hardened")()


@pytest.fixture(scope="session")
def mutation_lab(scenarios):
    from actionautopsy.mutations import run_mutation_lab

    return run_mutation_lab(scenarios)
