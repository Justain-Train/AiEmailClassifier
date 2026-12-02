"""TESTING.md §4: alembic upgrade head on an empty DB, then downgrade -1."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.settings import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _alembic(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    return Config(str(BACKEND_DIR / "alembic.ini"))


def _tables(database_url: str) -> set[str]:
    engine = create_engine(database_url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_downgrade_cycle(database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _alembic(database_url, monkeypatch)
    try:
        command.downgrade(cfg, "base")
        assert {"emails", "classifications", "agent_runs"}.isdisjoint(_tables(database_url))

        command.upgrade(cfg, "head")
        assert {"emails", "classifications", "agent_runs"} <= _tables(database_url)

        command.downgrade(cfg, "-1")
        engine = create_engine(database_url)
        with engine.connect() as conn:
            enum_left = conn.execute(
                text("SELECT 1 FROM pg_type WHERE typname = 'email_status'")
            ).first()
        engine.dispose()
        assert enum_left is None

        command.upgrade(cfg, "head")
        command.check(cfg)
    finally:
        get_settings.cache_clear()
