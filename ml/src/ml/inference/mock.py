"""MockPredictor: deterministic keyword rules (ML.md §11, TASKS ML-2).

Not a model and not a project result. ``model_version="mock-0"`` and ``family="mock"`` mark every
prediction it makes (CLAUDE.md rule 9). It exists so the backend and agents can run end to end
before a trained model is available.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

from contracts import EmailFeatures, EmailInput, MLPrediction, ModelInfo, RelevantFeature
from ml.features.structured import extract_features

MOCK_MODEL_VERSION = "mock-0"
MOCK_ROUTING_LEGIT_THRESHOLD = 0.9

_BASE_P_SPAM = 0.1
_WEIGHTS = {
    "urgency": 0.15,
    "credential": 0.2,
    "money": 0.1,
    "ip_url": 0.3,
    "shortener_url": 0.2,
    "at_url": 0.2,
    "display_name_mismatch": 0.25,
    "exclamations": 0.1,
}


def _signals(f: EmailFeatures) -> list[RelevantFeature]:
    out: list[RelevantFeature] = []
    for term in f.urgency_terms[:2]:
        out.append(
            RelevantFeature(
                name=f"urgency:{term}", value=term, contribution=_WEIGHTS["urgency"], source="text"
            )
        )
    for term in f.credential_terms[:2]:
        out.append(
            RelevantFeature(
                name=f"credential:{term}",
                value=term,
                contribution=_WEIGHTS["credential"],
                source="text",
            )
        )
    for term in f.money_terms[:2]:
        out.append(
            RelevantFeature(
                name=f"money:{term}", value=term, contribution=_WEIGHTS["money"], source="text"
            )
        )
    if any(u.is_ip_host for u in f.urls):
        out.append(
            RelevantFeature(
                name="url_ip_host", value=True, contribution=_WEIGHTS["ip_url"], source="url"
            )
        )
    if any(u.is_shortener for u in f.urls):
        out.append(
            RelevantFeature(
                name="url_shortener",
                value=True,
                contribution=_WEIGHTS["shortener_url"],
                source="url",
            )
        )
    if any(u.has_at_symbol for u in f.urls):
        out.append(
            RelevantFeature(
                name="url_at_symbol", value=True, contribution=_WEIGHTS["at_url"], source="url"
            )
        )
    if f.display_name_domain_mismatch:
        out.append(
            RelevantFeature(
                name="display_name_domain_mismatch",
                value=True,
                contribution=_WEIGHTS["display_name_mismatch"],
                source="sender",
            )
        )
    if f.exclamation_count >= 3:
        out.append(
            RelevantFeature(
                name="exclamation_count",
                value=float(f.exclamation_count),
                contribution=_WEIGHTS["exclamations"],
                source="structure",
            )
        )
    return out  # fmt: skip


class MockPredictor:
    """Deterministic: the same email always gets the same prediction."""

    def extract_features(self, email: EmailInput) -> EmailFeatures:
        return extract_features(email)

    def predict(self, email: EmailInput) -> MLPrediction:
        start = time.perf_counter()
        signals = _signals(extract_features(email))
        p_spam = round(min(_BASE_P_SPAM + sum(s.contribution or 0.0 for s in signals), 0.99), 4)
        label = "spam" if p_spam >= 0.5 else "legitimate"
        if label == "legitimate":  # contributions are signed toward the predicted label
            signals = [
                s.model_copy(update={"contribution": -(s.contribution or 0.0)}) for s in signals
            ]
        return MLPrediction(
            label=label,
            confidence=p_spam if label == "spam" else round(1 - p_spam, 4),
            probabilities={"spam": p_spam, "legitimate": round(1 - p_spam, 4)},
            model_version=MOCK_MODEL_VERSION,
            relevant_features=signals[:10],
            latency_ms=(time.perf_counter() - start) * 1000,
        )

    def info(self) -> ModelInfo:
        return ModelInfo(
            model_version=MOCK_MODEL_VERSION,
            family="mock",
            feature_set="rules",
            labels=["legitimate", "spam"],
            trained_at=datetime(1970, 1, 1, tzinfo=UTC),
            git_sha="mock",
            data_sha256="mock",
            split_sha256="mock",
            routing_legit_threshold=MOCK_ROUTING_LEGIT_THRESHOLD,
        )
