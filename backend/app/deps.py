"""Dependency injection. Predictor and orchestrator are built once at startup (API.md §5)."""

import importlib
import logging
from collections.abc import AsyncIterator
from typing import Any, cast

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ports import Orchestrator, Predictor
from app.services.analysis_service import AnalysisService
from app.settings import Settings
from app.stubs import StubOrchestrator, StubPredictor

log = logging.getLogger("app.deps")


class StartupError(RuntimeError):
    pass


def build_predictor(settings: Settings) -> Predictor:
    """Real model, or the mock when USE_MOCK_PREDICTOR=true. Missing model → refuse to start."""
    if settings.use_mock_predictor:
        try:
            ml_inference: Any = importlib.import_module("ml.inference")
            return cast(Predictor, ml_inference.MockPredictor())
        except (ImportError, AttributeError):
            log.warning("ml.inference.MockPredictor not available yet; using backend StubPredictor")
            return StubPredictor()
    try:
        ml_inference = importlib.import_module("ml.inference")
        return cast(Predictor, ml_inference.load_predictor(settings.model_dir))
    except Exception as exc:
        raise StartupError(
            f"Could not load model from MODEL_DIR={settings.model_dir!r}. "
            "Set USE_MOCK_PREDICTOR=true for development."
        ) from exc


def build_orchestrator(settings: Settings, predictor: Predictor) -> Orchestrator:
    threshold = settings.routing_legit_threshold
    if threshold is None:
        threshold = predictor.info().routing_legit_threshold
    try:
        agents_orch: Any = importlib.import_module("agents.orchestrator")
        agents_llm: Any = importlib.import_module("agents.llm")
        agents_config: Any = importlib.import_module("agents.config")
    except ImportError:
        if settings.use_fake_llm or not settings.agents_enabled:
            log.warning("agents package not available yet; using backend StubOrchestrator")
            return StubOrchestrator(threshold=threshold, agents_enabled=settings.agents_enabled)
        raise StartupError(
            "agents.orchestrator is not available. Set USE_FAKE_LLM=true for development."
        ) from None
    try:
        llm = agents_llm.FakeLLMClient() if settings.use_fake_llm else agents_llm.GeminiLLMClient()
    except ValueError as exc:  # missing LLM_MODEL / price env vars (AGENTS.md §7)
        raise StartupError(f"{exc} Or set USE_FAKE_LLM=true for development.") from exc
    config = agents_config.AgentConfig(
        routing_legit_threshold=threshold, agents_enabled=settings.agents_enabled
    )
    return cast(Orchestrator, agents_orch.Orchestrator(llm, config))


def get_service(request: Request) -> AnalysisService:
    return cast(AnalysisService, request.app.state.service)


def get_settings_dep(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    service = get_service(request)
    async with service.sessionmaker() as session:
        yield session
