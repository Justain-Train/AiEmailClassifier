from pathlib import Path

import pytest

from agents.config import AgentConfig

ENV_VARS = [
    "ROUTING_LEGIT_THRESHOLD",
    "AGENTS_ENABLED",
    "LLM_MODEL",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_RETRIES",
    "LLM_PRICE_INPUT_PER_MTOK",
    "LLM_PRICE_OUTPUT_PER_MTOK",
]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_backend_kwargs() -> None:
    cfg = AgentConfig(routing_legit_threshold=0.85, agents_enabled=False)
    assert cfg.routing_legit_threshold == 0.85
    assert cfg.agents_enabled is False
    assert cfg.llm_timeout_seconds == 60
    assert cfg.llm_max_retries == 2
    assert cfg.investigation_prompt == "investigation@v2"
    assert cfg.explanation_prompt == "explanation@v1"
    assert cfg.prompts_dir.name == "prompts"
    assert cfg.prompts_dir.parent.name == "agents"
    assert isinstance(cfg.prompts_dir, Path)


def test_env_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("LLM_MAX_RETRIES", "5")
    monkeypatch.setenv("LLM_PRICE_INPUT_PER_MTOK", "0.3")
    monkeypatch.setenv("LLM_PRICE_OUTPUT_PER_MTOK", "2.5")
    monkeypatch.setenv("AGENTS_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "ignored")
    cfg = AgentConfig(routing_legit_threshold=0.9)
    assert cfg.llm_model == "some-model"
    assert cfg.llm_timeout_seconds == 12.5
    assert cfg.llm_max_retries == 5
    assert cfg.llm_price_input_per_mtok == 0.3
    assert cfg.llm_price_output_per_mtok == 2.5
    assert cfg.agents_enabled is False


def test_empty_prices_are_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PRICE_INPUT_PER_MTOK", "")
    monkeypatch.setenv("LLM_PRICE_OUTPUT_PER_MTOK", "")
    cfg = AgentConfig(routing_legit_threshold=0.9)
    assert cfg.llm_price_input_per_mtok is None
    assert cfg.llm_price_output_per_mtok is None
