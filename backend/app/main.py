"""App factory (API.md §5)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI

from app.api.routes import health_router, router
from app.db.session import make_engine, make_sessionmaker
from app.deps import build_orchestrator, build_predictor
from app.middleware import configure_logging, install_error_handlers, install_middleware
from app.ports import Orchestrator, Predictor
from app.services.analysis_service import AnalysisService
from app.settings import Settings, get_settings, load_env_file

API_PREFIX = "/api/v1"
log = logging.getLogger("app")


def create_app(
    settings: Settings | None = None,
    *,
    predictor: Predictor | None = None,
    orchestrator: Orchestrator | None = None,
    recover_on_startup: bool = True,
) -> FastAPI:
    """Tests pass `predictor` / `orchestrator` to override the env-driven defaults."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        pred = predictor if predictor is not None else build_predictor(settings)
        orch = orchestrator if orchestrator is not None else build_orchestrator(settings, pred)
        engine = make_engine(settings.database_url)
        app.state.settings = settings
        app.state.service = AnalysisService(pred, orch, make_sessionmaker(engine))
        if recover_on_startup:
            await app.state.service.recover_stuck(timedelta(minutes=settings.stuck_after_minutes))
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="AI Email Classifier API", version="1.0.0", lifespan=lifespan)
    install_error_handlers(app)
    install_middleware(app, settings)
    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(router, prefix=API_PREFIX)
    return app


def app_factory() -> FastAPI:
    """Entry point: `uvicorn app.main:app_factory --factory`. Tests call `create_app` instead."""
    loaded = load_env_file()
    app = create_app()
    if loaded:
        log.info("loaded env file", extra={"path": loaded})
    return app
