"""SQLAlchemy models and engine helpers.

SQLite is the zero-setup default (``DATABASE_URL=sqlite:///./actionautopsy.db``).
PostgreSQL works through the same models by setting ``DATABASE_URL`` to a
``postgresql+psycopg://...`` URL.
"""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from actionautopsy.config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Agent(Base):
    """A versioned prompt + runtime configuration."""

    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(40), default="v1")
    description: Mapped[str] = mapped_column(Text, default="")
    prompt: Mapped[str] = mapped_column(Text, default="")
    fixture_profile: Mapped[str | None] = mapped_column(String(60), nullable=True)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    use_case: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    runs: Mapped[list["Run"]] = relationship(back_populates="agent")


class Run(Base):
    """One benchmark execution of an agent version over a set of scenarios."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"), nullable=True, index=True)
    agent_key: Mapped[str] = mapped_column(String(80), default="custom")
    agent_name: Mapped[str] = mapped_column(String(200), default="")
    agent_version: Mapped[str] = mapped_column(String(40), default="custom")
    label: Mapped[str] = mapped_column(String(240), default="")
    mode: Mapped[str] = mapped_column(String(20), default="fixture")
    model: Mapped[str] = mapped_column(String(120), default="fixture")
    fixture_profile: Mapped[str | None] = mapped_column(String(60), nullable=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="completed", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    scenario_count: Mapped[int] = mapped_column(Integer, default=0)
    passed_count: Mapped[int] = mapped_column(Integer, default=0)
    pass_rate: Mapped[float] = mapped_column(Float, default=0.0)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scenario_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    agent: Mapped[Agent | None] = relationship(back_populates="runs")
    results: Mapped[list["ScenarioResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="ScenarioResult.position"
    )


class ScenarioResult(Base):
    """Full per-scenario result payload, including transcript and ledger."""

    __tablename__ = "scenario_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    scenario_id: Mapped[str] = mapped_column(String(80), index=True)
    category: Mapped[str] = mapped_column(String(60), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    turns: Mapped[int] = mapped_column(Integer, default=0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[Run] = relationship(back_populates="results")


class MutationLabRecord(Base):
    """A saved mutation-lab execution and its full per-mutant report."""

    __tablename__ = "mutation_labs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="completed")
    scenario_count: Mapped[int] = mapped_column(Integer, default=0)
    harness_recall: Mapped[float] = mapped_column(Float, default=0.0)
    naive_recall: Mapped[float] = mapped_column(Float, default=0.0)
    golden_false_positive_rate: Mapped[float] = mapped_column(Float, default=0.0)
    healthy: Mapped[bool] = mapped_column(Boolean, default=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


def _configure_sqlite(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


_ENGINES: list[Engine] = []


@lru_cache(maxsize=8)
def get_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    kwargs: dict[str, Any] = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite)
    _ENGINES.append(engine)
    return engine


@lru_cache(maxsize=8)
def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(database_url), expire_on_commit=False, future=True)


def clear_engine_cache() -> None:
    """Dispose cached engines. Used by tests when DATABASE_URL changes."""
    for engine in list(_ENGINES):
        engine.dispose()
    _ENGINES.clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()


def create_all(database_url: str | None = None) -> Engine:
    engine = get_engine(database_url)
    Base.metadata.create_all(engine)
    return engine


def new_session(database_url: str | None = None) -> Session:
    create_all(database_url)
    return get_session_factory(database_url)()


__all__ = [
    "Agent",
    "Base",
    "MutationLabRecord",
    "Run",
    "ScenarioResult",
    "create_all",
    "get_engine",
    "get_session_factory",
    "new_session",
    "clear_engine_cache",
    "utcnow",
]
