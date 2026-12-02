import pytest

from agents.llm import (
    FakeLLMClient,
    LLMError,
    LLMSafetyBlockError,
    LLMSchemaError,
    LLMTimeoutError,
)
from contracts.agents import ExplanationResult, InvestigationResult


def test_default_outputs_valid() -> None:
    fake = FakeLLMClient()
    inv = fake.generate(system="s", user="u", schema=InvestigationResult)
    exp = fake.generate(system="s", user="u", schema=ExplanationResult)
    assert inv.parsed.risk_level == "low"
    assert inv.parsed.tactics == []
    assert inv.parsed.evidence == []
    assert exp.parsed.key_points == []
    assert inv.model == "fake"


def test_scripted_sequence_then_default() -> None:
    first = FakeLLMClient().generate(system="", user="", schema=InvestigationResult).parsed
    medium = first.model_dump() | {"risk_level": "medium"}
    high = first.model_dump() | {"risk_level": "high"}
    fake = FakeLLMClient({InvestigationResult: [medium, high]})
    levels = [
        fake.generate(system="", user="", schema=InvestigationResult).parsed.risk_level
        for _ in range(3)
    ]
    assert levels == ["medium", "high", "low"]


def test_exception_raised() -> None:
    fake = FakeLLMClient({InvestigationResult: [LLMTimeoutError("t"), LLMSafetyBlockError("x")]})
    with pytest.raises(LLMTimeoutError):
        fake.generate(system="", user="", schema=InvestigationResult)
    with pytest.raises(LLMSafetyBlockError) as info:
        fake.generate(system="", user="", schema=InvestigationResult)
    assert info.value.reason == "x"
    assert isinstance(info.value, LLMError)


def test_invalid_dict_is_schema_error() -> None:
    fake = FakeLLMClient({ExplanationResult: [{"headline": "only"}]})
    with pytest.raises(LLMSchemaError):
        fake.generate(system="", user="", schema=ExplanationResult)


def test_calls_recorded() -> None:
    fake = FakeLLMClient()
    fake.generate(system="sys", user="usr", schema=InvestigationResult)
    assert len(fake.calls) == 1
    assert fake.calls[0].system == "sys"
    assert fake.calls[0].user == "usr"
    assert fake.calls[0].schema is InvestigationResult
