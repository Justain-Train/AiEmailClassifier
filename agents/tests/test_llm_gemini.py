"""Tests for GeminiLLMClient with an injected fake SDK client. No network."""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from agents import llm as llm_module
from agents.config import AgentConfig, LLMSettings
from agents.llm import (
    GeminiLLMClient,
    LLMError,
    LLMSafetyBlockError,
    LLMSchemaError,
    LLMTimeoutError,
)
from agents.orchestrator import Orchestrator
from contracts.agents import ExplanationResult, InvestigationResult
from contracts.email import EmailInput
from contracts.ml import EmailFeatures, MLPrediction

GOOD = ExplanationResult(
    headline="h", summary="s", key_points=[], confidence_statement="c"
).model_dump_json()


def _settings(**kw: Any) -> LLMSettings:
    base: dict[str, Any] = {
        "llm_model": "test-model",
        "llm_price_input_per_mtok": 0,
        "llm_price_output_per_mtok": 0,
        "llm_max_retries": 2,
        "llm_timeout_seconds": 7,
    }
    return LLMSettings(**{**base, **kw})


def _resp(
    text: str | None = GOOD,
    *,
    block: str | None = None,
    finish: str | None = "STOP",
    usage: tuple[int, int] | None = (11, 22),
    version: str | None = None,
) -> Any:
    return SimpleNamespace(
        text=text,
        prompt_feedback=SimpleNamespace(block_reason=block) if block else None,
        candidates=[SimpleNamespace(finish_reason=finish)],
        usage_metadata=(
            SimpleNamespace(prompt_token_count=usage[0], candidates_token_count=usage[1])
            if usage
            else None
        ),
        model_version=version,
    )


def _api_error(code: int) -> genai_errors.APIError:
    cls = genai_errors.ClientError if code < 500 else genai_errors.ServerError
    return cls(code, {"error": {"message": "SECRETBODYTOKEN", "status": "X"}})


class _FakeModels:
    def __init__(self, items: list[Any]) -> None:
        self.items = list(items)
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, *, model: str, contents: str, config: Any) -> Any:
        self.calls.append({"model": model, "contents": contents, "config": config})
        item = self.items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class _FakeClient:
    def __init__(self, items: list[Any]) -> None:
        self.models = _FakeModels(items)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []
    monkeypatch.setattr("agents.llm.time.sleep", slept.append)
    return slept


def _gen(items: list[Any], **kw: Any) -> tuple[Any, _FakeClient]:
    fake = _FakeClient(items)
    client = GeminiLLMClient(_settings(**kw), fake)
    return client.generate(system="SYS", user="USER", schema=ExplanationResult), fake


def test_success_parses_and_records_tokens() -> None:
    res, _ = _gen([_resp()])
    assert isinstance(res.parsed, ExplanationResult)
    assert (res.input_tokens, res.output_tokens) == (11, 22)
    assert res.model == "test-model"


def test_response_model_version_preferred() -> None:
    res, _ = _gen([_resp(version="test-model-001")])
    assert res.model == "test-model-001"


def test_missing_usage_is_zero() -> None:
    res, _ = _gen([_resp(usage=None)])
    assert (res.input_tokens, res.output_tokens) == (0, 0)


def test_invalid_json_schema_error() -> None:
    with pytest.raises(LLMSchemaError):
        _gen([_resp("not json {")])


def test_empty_text_schema_error() -> None:
    with pytest.raises(LLMSchemaError):
        _gen([_resp(None)])


def test_schema_mismatch_schema_error_without_echoing_values() -> None:
    with pytest.raises(LLMSchemaError) as ei:
        _gen([_resp('{"headline": "SECRETBODYTOKEN"}')])
    assert "SECRETBODYTOKEN" not in str(ei.value)


def test_prompt_blocked() -> None:
    with pytest.raises(LLMSafetyBlockError) as ei:
        _gen([_resp(None, block="PROHIBITED_CONTENT")])
    assert ei.value.reason == "PROHIBITED_CONTENT"


def test_safety_finish_reason() -> None:
    with pytest.raises(LLMSafetyBlockError) as ei:
        _gen([_resp(None, finish="SAFETY")])
    assert ei.value.reason == "SAFETY"


def test_sdk_enum_values_recognised() -> None:
    resp = _resp(None)
    resp.candidates = [SimpleNamespace(finish_reason=genai_types.FinishReason.SAFETY)]
    with pytest.raises(LLMSafetyBlockError):
        _gen([resp])
    resp2 = _resp(None)
    resp2.prompt_feedback = SimpleNamespace(block_reason=genai_types.BlockedReason.SAFETY)
    with pytest.raises(LLMSafetyBlockError):
        _gen([resp2])


def test_timeout_raises_timeout_error_after_retries() -> None:
    class ReadTimeout(Exception):  # name-matched, like httpx.ReadTimeout
        pass

    with pytest.raises(LLMTimeoutError):
        _gen([ReadTimeout(), ReadTimeout(), ReadTimeout()])


def test_builtin_timeout_error() -> None:
    with pytest.raises(LLMTimeoutError):
        _gen([TimeoutError()], llm_max_retries=0)


def test_429_retried_then_succeeds(_no_sleep: list[float]) -> None:
    res, fake = _gen([_api_error(429), _api_error(503), _resp()])
    assert res.parsed.headline == "h"
    assert len(fake.models.calls) == 3
    assert _no_sleep == [0.5, 1.0]


def _rate_limited(retry_delay: str | None) -> genai_errors.APIError:
    details: list[dict[str, Any]] = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure"}]
    if retry_delay is not None:
        details.append(
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}
        )
    payload = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": details}}
    return genai_errors.ClientError(429, payload)


def test_429_honours_server_retry_delay(_no_sleep: list[float]) -> None:
    res, fake = _gen([_rate_limited("33s"), _rate_limited("1.5s"), _resp()])
    assert res.parsed.headline == "h"
    assert len(fake.models.calls) == 3
    # max(exponential backoff, server delay)
    assert _no_sleep == [33.0, 1.5]


def test_429_server_retry_delay_is_capped(_no_sleep: list[float]) -> None:
    _gen([_rate_limited("3600s"), _resp()])
    assert _no_sleep == [llm_module._RETRY_AFTER_MAX_SECONDS]


@pytest.mark.parametrize("delay", [None, "soon", "", "-5s", "12ms"])
def test_429_without_usable_retry_delay_uses_backoff(
    _no_sleep: list[float], delay: str | None
) -> None:
    _gen([_rate_limited(delay), _resp()])
    assert _no_sleep == [0.5]


@pytest.mark.parametrize(
    "details",
    [None, "x", [], {"error": "x"}, {"error": {"details": "x"}}, {"error": {"details": [1, "a"]}}],
)
def test_server_retry_delay_tolerates_odd_payloads(details: object) -> None:
    assert llm_module._server_retry_delay(details) is None


def test_429_exhausted() -> None:
    with pytest.raises(LLMError) as ei:
        _gen([_api_error(429)] * 3)
    assert not isinstance(ei.value, LLMTimeoutError | LLMSchemaError | LLMSafetyBlockError)
    assert "SECRETBODYTOKEN" not in str(ei.value)


def test_400_not_retried() -> None:
    fake = _FakeClient([_api_error(400), _resp()])
    client = GeminiLLMClient(_settings(), fake)
    with pytest.raises(LLMError) as ei:
        client.generate(system="S", user="U", schema=ExplanationResult)
    assert len(fake.models.calls) == 1
    assert ei.value.code == "http_400"


def test_network_error_retried() -> None:
    res, fake = _gen([ConnectionError("x"), _resp()])
    assert len(fake.models.calls) == 2
    assert res.parsed.headline == "h"


def test_unknown_exception_wrapped_without_message() -> None:
    with pytest.raises(LLMError) as ei:
        _gen([RuntimeError("SECRETBODYTOKEN")])
    assert "SECRETBODYTOKEN" not in str(ei.value)
    assert ei.value.code == "client_RuntimeError"


def test_network_error_exhausted_has_code() -> None:
    with pytest.raises(LLMError) as ei:
        _gen([ConnectionError("x")] * 3)
    assert ei.value.code == "network"


def test_config_passed_to_sdk() -> None:
    _, fake = _gen([_resp()])
    call = fake.models.calls[0]
    cfg = call["config"]
    assert call["model"] == "test-model"
    assert call["contents"] == "USER"
    assert cfg.system_instruction == "SYS"
    assert cfg.temperature == llm_module.TEMPERATURE == 0.0
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_json_schema == ExplanationResult.model_json_schema()
    assert cfg.http_options.timeout == 7000


def test_investigation_schema_serialises_into_config() -> None:
    config = genai_types.GenerateContentConfig(
        response_json_schema=InvestigationResult.model_json_schema()
    )
    assert config.response_json_schema is not None


@pytest.mark.parametrize("field", ["llm_price_input_per_mtok", "llm_price_output_per_mtok"])
def test_missing_price_value_error(field: str) -> None:
    with pytest.raises(ValueError, match="free tier"):
        GeminiLLMClient(_settings(**{field: None}), _FakeClient([]))


def test_missing_model_value_error() -> None:
    with pytest.raises(ValueError, match="LLM_MODEL"):
        GeminiLLMClient(_settings(llm_model=""), _FakeClient([]))


def test_agent_config_inherits_llm_settings() -> None:
    cfg = AgentConfig(routing_legit_threshold=0.5, llm_model="m")
    assert isinstance(cfg, LLMSettings)
    assert GeminiLLMClient(
        _settings(llm_model=cfg.llm_model), _FakeClient([])
    )  # AgentConfig fields reachable


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="GEMINI_API_KEY not set")
def test_live_smoke() -> None:
    """Real Gemini + real prompts on a fictional phishing email. Run: pytest -m live."""
    cfg = AgentConfig(routing_legit_threshold=0.9)
    llm = GeminiLLMClient(cfg)
    body = (
        "Dear customer, your Examplebank account is suspended. "
        "Verify your password within 24 hours at http://examplebank-verify.invalid/login "
        "or it will be closed."
    )
    email = EmailInput(
        sender="Support <help@examplebank-verify.invalid>", subject="Urgent", body=body
    )
    pred = MLPrediction.model_validate(
        {
            "label": "spam",
            "confidence": 0.6,
            "probabilities": {"legitimate": 0.4, "spam": 0.6},
            "model_version": "live-smoke",
            "relevant_features": [],
            "latency_ms": 1.0,
        }
    )
    feats = EmailFeatures(
        urls=[],
        sender_domain="examplebank-verify.invalid",
        sender_display_name="Support",
        display_name_domain_mismatch=False,
        is_freemail_sender=False,
        num_urls=1,
        body_length=len(body),
        uppercase_ratio=0.0,
        exclamation_count=0,
        urgency_terms=["24 hours"],
        credential_terms=["password"],
        money_terms=[],
        has_html=False,
    )
    outcome = Orchestrator(llm, cfg).run(email, pred, feats)
    assert outcome.investigation is not None, [r.error for r in outcome.runs]
    InvestigationResult.model_validate(outcome.investigation.model_dump())
    # AG-4 acceptance: tokens and cost are recorded for every run.
    for run in outcome.runs:
        assert run.llm_model == cfg.llm_model
        assert run.input_tokens > 0 and run.output_tokens > 0, run
        assert run.cost_usd >= 0.0, run
        print(
            f"live smoke {run.agent}: status={run.status} attempts={run.attempts} "
            f"in={run.input_tokens} out={run.output_tokens} cost_usd={run.cost_usd} "
            f"latency_ms={run.latency_ms:.0f}"
        )


def test_thinking_tokens_count_as_output() -> None:
    resp = _resp()
    resp.usage_metadata.thoughts_token_count = 5
    res, _ = _gen([resp])
    assert (res.input_tokens, res.output_tokens) == (11, 27)
