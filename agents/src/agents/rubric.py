"""Deterministic risk floor (PRD D-15, enforced per D-22). Pure function, never logs content.

The investigation prompt asks the model to rate any credential or payment request as `high`,
but the model does not always follow it (AG-7 runs found `medium` in such cases). After
grounding, this rule raises `risk_level` to `high` when a **grounded** credential or payment
request is present. It only ever raises risk, never lowers it, and it does not touch the label
or `likely_phishing`.
"""

from contracts.agents import InvestigationResult

#: Tactics that make an email high risk on their own (PRD D-15).
HARVEST_TACTICS: frozenset[str] = frozenset({"credential_request", "payment_request"})


def apply_risk_floor(result: InvestigationResult) -> tuple[InvestigationResult, bool]:
    """Return (result, raised). `result` must already be grounded (tactics without surviving
    evidence removed), so only quoted harvest requests can raise the risk."""
    if result.risk_level == "high" or not HARVEST_TACTICS & set(result.tactics):
        return result, False
    return result.model_copy(update={"risk_level": "high"}), True
