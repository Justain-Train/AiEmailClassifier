"""Risk floor (PRD D-15, enforced per D-22)."""

from typing import Any

import pytest

from agents.rubric import apply_risk_floor
from contracts.agents import InvestigationResult


def _result(tactics: list[str], risk: str) -> InvestigationResult:
    evidence: list[dict[str, Any]] = [
        {"id": f"e{i}", "tactic": t, "quote": "q", "location": "body", "rationale": "r"}
        for i, t in enumerate(tactics)
    ]
    return InvestigationResult.model_validate(
        {
            "risk_level": risk,
            "likely_phishing": False,
            "tactics": tactics,
            "evidence": evidence,
            "suspicious_elements": [],
            "agent_assessment": "spam",
            "summary": "s",
        }
    )


@pytest.mark.parametrize("tactic", ["credential_request", "payment_request"])
@pytest.mark.parametrize("risk", ["low", "medium"])
def test_harvest_request_raises_to_high(tactic: str, risk: str) -> None:
    out, raised = apply_risk_floor(_result([tactic, "urgency"], risk))
    assert raised and out.risk_level == "high"


@pytest.mark.parametrize(
    ("tactics", "risk"),
    [
        ([], "low"),
        (["urgency"], "medium"),
        (["reward_lure"], "low"),
        (["credential_request"], "high"),
        (["sender_spoofing", "suspicious_link"], "medium"),
    ],
)
def test_no_change_otherwise(tactics: list[str], risk: str) -> None:
    original = _result(tactics, risk)
    out, raised = apply_risk_floor(original)
    assert not raised and out == original


def test_only_risk_changes_and_input_is_not_mutated() -> None:
    original = _result(["payment_request"], "medium")
    out, _ = apply_risk_floor(original)
    assert original.risk_level == "medium"
    assert out.model_dump(exclude={"risk_level"}) == original.model_dump(exclude={"risk_level"})
