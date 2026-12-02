import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import create_engine, text

from app.main import create_app
from app.ports import Orchestrator, Predictor
from app.settings import Settings, get_settings
from app.stubs import StubOrchestrator, StubPredictor

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://phish:phish@localhost:5432/phish_test"
)
BACKEND_DIR = Path(__file__).resolve().parents[1]

SPAM_EMAIL = {
    "sender": "Security Team <alerts@bank-secure.example>",
    "subject": "URGENT: verify your account",
    "body": "Your password expires. Click here immediately: http://1.2.3.4/login",
}
LEGIT_EMAIL = {
    "sender": "alice@example.com",
    "subject": "Lunch on Friday?",
    "body": "Hi Bob, are we still on for lunch this Friday at noon?",
}


@pytest.fixture(scope="session")
def database_url() -> str:
    return TEST_DATABASE_URL


@pytest.fixture(scope="session", autouse=True)
def _migrated(database_url: str) -> None:
    os.environ["DATABASE_URL"] = database_url
    get_settings.cache_clear()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _clean_db(database_url: str) -> None:
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE emails, classifications, agent_runs CASCADE"))
    engine.dispose()


@pytest.fixture
def settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=database_url,
        metrics_dir=str(tmp_path / "metrics"),
        use_mock_predictor=True,
        use_fake_llm=True,
        api_key=None,
        cors_origins=["http://localhost:5173"],
        max_email_bytes=4096,
    )


ClientFactory = Callable[..., Any]


@pytest.fixture
def make_client(settings: Settings) -> ClientFactory:
    async def factory(
        *,
        predictor: Predictor | None = None,
        orchestrator: Orchestrator | None = None,
        **overrides: Any,
    ) -> tuple[FastAPI, httpx.AsyncClient]:
        cfg = settings.model_copy(update=overrides)
        pred = predictor if predictor is not None else StubPredictor()
        app = create_app(
            cfg,
            predictor=pred,
            orchestrator=orchestrator or StubOrchestrator(threshold=0.9),
            recover_on_startup=False,
        )
        return app, httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test/api/v1",
        )

    return factory


@pytest.fixture
async def client(make_client: ClientFactory) -> AsyncIterator[httpx.AsyncClient]:
    app, c = await make_client()
    async with app.router.lifespan_context(app), c:
        yield c
