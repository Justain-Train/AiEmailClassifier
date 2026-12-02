"""ARCHITECTURE §10: refuse to start without a model or LLM unless mocks are enabled."""

import importlib
from types import ModuleType

import pytest

from app.deps import StartupError, build_orchestrator, build_predictor
from app.settings import Settings
from app.stubs import StubOrchestrator, StubPredictor
from contracts import EmailInput, MLPrediction

_real_import_module = importlib.import_module


@pytest.fixture
def no_agents_package(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate an environment where the agents package is not installed."""

    def fake_import(name: str, package: str | None = None) -> ModuleType:
        if name == "agents" or name.startswith("agents."):
            raise ImportError(name)
        return _real_import_module(name, package)

    monkeypatch.setattr(importlib, "import_module", fake_import)


def _suspicious_prediction() -> MLPrediction:
    return StubPredictor().predict(EmailInput(subject="URGENT", body="verify password"))


def test_missing_model_refuses_to_start(tmp_path: object) -> None:
    with pytest.raises(StartupError, match="USE_MOCK_PREDICTOR"):
        build_predictor(Settings(use_mock_predictor=False, model_dir="/nonexistent"))


def test_mock_predictor_flag() -> None:
    assert build_predictor(Settings(use_mock_predictor=True)).info().model_version


# --- agents package missing: backend falls back to its stub, or refuses -------------------


@pytest.mark.usefixtures("no_agents_package")
def test_real_llm_without_agents_package_refuses() -> None:
    with pytest.raises(StartupError, match="USE_FAKE_LLM"):
        build_orchestrator(Settings(use_fake_llm=False), StubPredictor())


@pytest.mark.usefixtures("no_agents_package")
def test_stub_fallback_threshold_override_and_kill_switch() -> None:
    orch = build_orchestrator(
        Settings(use_fake_llm=True, routing_legit_threshold=0.5, agents_enabled=False),
        StubPredictor(),
    )
    assert isinstance(orch, StubOrchestrator)
    assert orch.threshold == 0.5
    assert orch.route(_suspicious_prediction()).reason == "agents_disabled"


# --- agents package installed: the real orchestrator is used -------------------------------


def test_real_orchestrator_threshold_override_and_kill_switch() -> None:
    from agents.orchestrator import Orchestrator

    orch = build_orchestrator(
        Settings(use_fake_llm=True, routing_legit_threshold=0.5, agents_enabled=False),
        StubPredictor(),
    )
    assert isinstance(orch, Orchestrator)
    decision = orch.route(_suspicious_prediction())
    assert decision.reason == "agents_disabled"
    assert decision.threshold == 0.5


def test_real_orchestrator_uses_artifact_threshold_when_not_overridden() -> None:
    predictor = StubPredictor()
    orch = build_orchestrator(
        Settings(use_fake_llm=True, routing_legit_threshold=None, agents_enabled=True),
        predictor,
    )
    decision = orch.route(_suspicious_prediction())
    assert decision.threshold == predictor.info().routing_legit_threshold
    assert decision.run_agents


def test_real_llm_without_model_id_refuses_to_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(StartupError, match="LLM_MODEL"):
        build_orchestrator(Settings(use_fake_llm=False), StubPredictor())
