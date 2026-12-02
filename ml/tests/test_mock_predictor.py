"""ML-2: MockPredictor contract (ML.md §11)."""

import pytest

from contracts import EmailInput, MLPrediction, ModelInfo
from ml.inference import MockPredictor, load_predictor
from ml.inference.mock import MOCK_MODEL_VERSION

PHISH = EmailInput(
    sender="PayPal (paypal.com) <x@evil.ru>",
    subject="URGENT: verify your account",
    body="Log in at http://192.168.1.5/login within 24 hours or lose your $500 refund!!!",
)
HAM = EmailInput(body="Hi team, notes from today's meeting are attached. Thanks, Ana")


def test_phishing_like_email_is_spam() -> None:
    p = MockPredictor().predict(PHISH)
    assert p.label == "spam"
    assert p.confidence == p.probabilities["spam"] >= 0.5
    assert p.model_version == MOCK_MODEL_VERSION
    assert all((f.contribution or 0) > 0 for f in p.relevant_features)
    assert {f.source for f in p.relevant_features} >= {"text", "url", "sender"}


def test_plain_email_is_legitimate() -> None:
    p = MockPredictor().predict(HAM)
    assert p.label == "legitimate"
    assert p.confidence == p.probabilities["legitimate"] > 0.5
    assert p.relevant_features == []


@pytest.mark.parametrize("email", [PHISH, HAM, EmailInput(body="")])
def test_prediction_contract(email: EmailInput) -> None:
    p = MockPredictor().predict(email)
    MLPrediction.model_validate(p.model_dump())
    assert p.probabilities["spam"] + p.probabilities["legitimate"] == pytest.approx(1.0)
    assert len(p.relevant_features) <= 10
    assert p.latency_ms >= 0


def test_deterministic() -> None:
    a = MockPredictor().predict(PHISH)
    b = MockPredictor().predict(PHISH)
    assert a.model_dump(exclude={"latency_ms"}) == b.model_dump(exclude={"latency_ms"})


def test_info_is_marked_as_mock() -> None:
    info = MockPredictor().info()
    ModelInfo.model_validate(info.model_dump())
    assert info.family == "mock" and info.model_version == "mock-0"
    assert 0 < info.routing_legit_threshold < 1


def test_extract_features_delegates() -> None:
    assert MockPredictor().extract_features(PHISH).num_urls == 1


def test_load_predictor_without_artifact_raises(tmp_path: object) -> None:
    with pytest.raises(FileNotFoundError):
        load_predictor(str(tmp_path))
