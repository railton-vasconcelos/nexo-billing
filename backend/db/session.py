"""Database engine and session management (SQLite default, PostgreSQL-ready)."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Annotated

from fastapi import Header, HTTPException
from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from backend.db.base import Base
from config.settings import Settings, get_settings
from config.units import DEFAULT_UNIT, get_unit_settings


def _ensure_sqlite_dir(database_url: str) -> None:
    if not database_url.startswith("sqlite:///"):
        return
    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path in ("", ":memory:"):
        return
    Path(raw_path).expanduser().parent.mkdir(parents=True, exist_ok=True)


def build_engine(database_url: str) -> Engine:
    _ensure_sqlite_dir(database_url)
    is_sqlite = database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
        future=True,
    )

    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            if ":memory:" not in database_url:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = build_engine(settings.database_url)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


_extra_factories: dict[str, sessionmaker[Session]] = {}


def session_factory_for(database_url: str) -> sessionmaker[Session]:
    """Session factory for a unit database; the default one keeps the global engine."""
    if database_url == get_settings().database_url:
        return get_session_factory()
    if database_url not in _extra_factories:
        engine = build_engine(database_url)
        init_db(engine)
        _extra_factories[database_url] = sessionmaker(
            bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
        )
    return _extra_factories[database_url]


def reset_db_engine(database_url: str | None = None) -> Engine:
    """Reinitialize global engine/sessionmaker (useful for tests)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    url = database_url or get_settings().database_url
    _engine = build_engine(url)
    _session_factory = sessionmaker(
        bind=_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    return _engine


def init_db(engine: Engine | None = None) -> None:
    import backend.db.models  # noqa: F401

    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)
    # shortcut: create_all não altera tabela existente; usar Alembic se surgir mais migração.
    resident_cols = {c["name"] for c in inspect(target_engine).get_columns("residents")}
    if "nickname" not in resident_cols:
        with target_engine.begin() as conn:
            conn.execute(text("ALTER TABLE residents ADD COLUMN nickname VARCHAR(60)"))
    if "active_until" not in resident_cols:
        with target_engine.begin() as conn:
            conn.execute(text("ALTER TABLE residents ADD COLUMN active_until VARCHAR(7)"))
        cycle_month_cols = {c["name"] for c in inspect(target_engine).get_columns("billing_cycles")}
        if "active" in resident_cols and "billing_month" in cycle_month_cols:
            with target_engine.begin() as conn:
                # Inativos antigos: o último mês vira o último ciclo em que têm cobrança,
                # para que recalcular esses ciclos não os tire de lá.
                conn.execute(text(
                    "UPDATE residents SET active_until = ("
                    " SELECT MAX(bc.billing_month) FROM charges c"
                    " JOIN billing_cycles bc ON bc.id = c.cycle_id"
                    " WHERE c.resident_id = residents.id"
                    ") WHERE active = :inactive"
                ), {"inactive": False})
    cycle_cols = {c["name"] for c in inspect(target_engine).get_columns("billing_cycles")}
    for col in ("water_bill_amount", "bank_fee_amount"):
        if col not in cycle_cols:
            with target_engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE billing_cycles ADD COLUMN {col} NUMERIC(10, 2) NOT NULL DEFAULT 0"))


def resolve_unit_settings(unit: str | None) -> Settings:
    try:
        return get_unit_settings(unit or DEFAULT_UNIT)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unidade desconhecida.") from exc


def get_db(
    x_unit: Annotated[str | None, Header(alias="X-Unit")] = None,
) -> Generator[Session, None, None]:
    settings = resolve_unit_settings(x_unit)
    session = session_factory_for(settings.database_url)()
    session.info["base_due_day"] = settings.base_due_day
    try:
        yield session
    finally:
        session.close()
