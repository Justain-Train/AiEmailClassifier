"""ARCHITECTURE §10: refuse to start without a model unless mocks are enabled."""

import pytest

from app.deps import StartupError, build_orchestrator, build_predictor
from app.settings import Settings
from app.stubs import StubOrchestrator, StubPredictor


def test_missing_model_refuses_to_start(tmp_path: object) -> None:
    with pytest.raises(StartupError, match="USE_MOCK_PREDICTOR"):
        build_predictor(Settings(use_mock_predictor=False, model_dir="/nonexistent"))


def test_mock_predictor_flag() -> None:
    assert build_predictor(Settings(use_mock_predictor=True)).info().model_version


def test_real_llm_without_agents_package_refuses() -> None:
    with pytest.raises(StartupError, match="USE_FAKE_LLM"):
        build_orchestrator(Settings(use_fake_llm=False), StubPredictor())


def test_threshold_override_and_kill_switch() -> None:
    orch = build_orchestrator(
        Settings(use_fake_llm=True, routing_legit_threshold=0.5, agents_enabled=False),
        StubPredictor(),
    )
    assert isinstance(orch, StubOrchestrator)
    assert orch.threshold == 0.5
    pred = StubPredictor().predict(
        __import__("contracts").EmailInput(subject="URGENT", body="verify password")
    )
    assert orch.route(pred).reason == "agents_disabled"
