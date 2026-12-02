from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, ValidationError

from contracts import (
    AgentOutcome,
    AgentRunMeta,
    EmailFeatures,
    EmailInput,
    Evidence,
    ExplanationResult,
    InvestigationResult,
    KeyPoint,
    MLPrediction,
    ModelInfo,
    RelevantFeature,
    RoutingDecision,
    SuspiciousElement,
    UrlInfo,
)

URL = UrlInfo(
    url="http://1.2.3.4/login",
    domain="1.2.3.4",
    is_ip_host=True,
    is_shortener=False,
    has_at_symbol=False,
    num_subdomains=0,
    tld="",
)
FEATURES = EmailFeatures(
    urls=[URL],
    sender_domain="example.com",
    sender_display_name="Bank",
    display_name_domain_mismatch=True,
    is_freemail_sender=False,
    num_urls=1,
    body_length=42,
    uppercase_ratio=0.1,
    exclamation_count=2,
    urgency_terms=["urgent"],
    credential_terms=["password"],
    money_terms=[],
    has_html=False,
)
PREDICTION = MLPrediction(
    label="spam",
    confidence=0.93,
    probabilities={"spam": 0.93, "legitimate": 0.07},
    model_version="mock-0",
    relevant_features=[
        RelevantFeature(name="token:verify", value=1.0, contribution=0.4, source="text")
    ],
    latency_ms=1.5,
)
INVESTIGATION = InvestigationResult(
    risk_level="high",
    likely_phishing=True,
    tactics=["urgency"],
    evidence=[Evidence(id="e1", tactic="urgency", quote="urgent", location="body", rationale="r")],
    suspicious_elements=[SuspiciousElement(type="url", value=URL.url, reason="ip host")],
    agent_assessment="spam",
    summary="s",
)
EXPLANATION = ExplanationResult(
    headline="h",
    summary="s",
    key_points=[KeyPoint(text="t", evidence_ids=["e1"])],
    confidence_statement="c",
)
META = AgentRunMeta(
    agent="investigation",
    status="succeeded",
    prompt_version="investigation@v1",
    llm_model="fake",
    attempts=1,
    grounding_rejected=0,
    latency_ms=10.0,
    input_tokens=100,
    output_tokens=50,
    cost_usd=0.0,
    error=None,
)

SAMPLES: list[BaseModel] = [
    EmailInput(sender="a@b.c", subject="hi", body="hello", date=datetime(2026, 1, 1, tzinfo=UTC)),
    FEATURES,
    PREDICTION,
    ModelInfo(
        model_version="mock-0",
        family="logreg",
        feature_set="combined",
        labels=["legitimate", "spam"],
        trained_at=datetime(2026, 1, 1, tzinfo=UTC),
        git_sha="abc",
        data_sha256="d" * 64,
        split_sha256="s" * 64,
        routing_legit_threshold=0.9,
    ),
    RoutingDecision(run_agents=True, reason="suspicious_label", threshold=0.9),
    INVESTIGATION,
    EXPLANATION,
    AgentOutcome(investigation=INVESTIGATION, explanation=EXPLANATION, runs=[META]),
]


@pytest.mark.parametrize("model", SAMPLES, ids=lambda m: type(m).__name__)
def test_json_round_trip(model: BaseModel) -> None:
    restored = type(model).model_validate_json(model.model_dump_json())
    assert restored == model


def test_email_input_minimal() -> None:
    email = EmailInput(body="x")
    assert email.subject == ""
    assert email.sender is None


def test_label_rejects_phishing_class() -> None:
    with pytest.raises(ValidationError):
        MLPrediction.model_validate({**PREDICTION.model_dump(), "label": "phishing"})


def test_confidence_bounds() -> None:
    with pytest.raises(ValidationError):
        MLPrediction.model_validate({**PREDICTION.model_dump(), "confidence": 1.2})
