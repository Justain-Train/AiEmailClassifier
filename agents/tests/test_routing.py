"""Table-driven tests for orchestrator.route (AGENTS.md section 2)."""

from __future__ import annotations

import pytest

from agents.orchestrator import route
from contracts.agents import RoutingReason
from contracts.ml import MLPrediction

T = 0.9


def _pred(label: str, p_legit: float) -> MLPrediction:
    return MLPrediction.model_validate(
        {
            "label": label,
            "confidence": p_legit if label == "legitimate" else 1.0 - p_legit,
            "probabilities": {"legitimate": p_legit, "spam": 1.0 - p_legit},
            "model_version": "test",
            "relevant_features": [],
            "latency_ms": 1.0,
        }
    )


CASES: list[tuple[str, str, float, bool, bool, RoutingReason]] = [
    ("disabled_legit_high", "legitimate", 0.99, False, False, "agents_disabled"),
    ("disabled_spam", "spam", 0.05, False, False, "agents_disabled"),
    ("high_conf_legit", "legitimate", 0.95, True, False, "high_confidence_legitimate"),
    ("boundary_equal_is_high", "legitimate", T, True, False, "high_confidence_legitimate"),
    ("just_below_boundary", "legitimate", 0.8999, True, True, "low_confidence"),
    ("low_conf_legit", "legitimate", 0.6, True, True, "low_confidence"),
    ("spam_suspicious", "spam", 0.1, True, True, "suspicious_label"),
    ("spam_low_conf_still_suspicious", "spam", 0.45, True, True, "suspicious_label"),
]


@pytest.mark.parametrize(
    ("label", "p_legit", "enabled", "run", "reason"),
    [c[1:] for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_route(label: str, p_legit: float, enabled: bool, run: bool, reason: str) -> None:
    d = route(_pred(label, p_legit), agents_enabled=enabled, threshold=T)
    assert d.run_agents is run
    assert d.reason == reason
    assert d.threshold == T
