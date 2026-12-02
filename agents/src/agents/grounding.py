"""Evidence grounding check (AGENTS.md section 5). Pure functions, never log email content."""

import re
import unicodedata
from dataclasses import dataclass

from contracts.agents import (
    Evidence,
    ExplanationResult,
    InvestigationResult,
    SuspiciousElement,
)
from contracts.email import EmailInput
from contracts.ml import EmailFeatures

_WS_RE = re.compile(r"\s+")


def normalize_ws(text: str) -> str:
    """NFC-normalise, map Unicode whitespace to spaces, collapse runs, strip. Case is kept."""
    # \s in Python's str regex matches Unicode whitespace (incl. NBSP).
    return _WS_RE.sub(" ", unicodedata.normalize("NFC", text)).strip()


def check_evidence(ev: Evidence, email: EmailInput, features: EmailFeatures) -> str | None:
    """Return None if the quote is grounded in the field named by `ev.location`, else a reason.

    Matching is a case-sensitive substring test against the original (unsanitised) field.
    """
    quote = normalize_ws(ev.quote)
    if not quote:
        return "empty quote"

    if ev.location == "url":
        if any(quote in normalize_ws(u.url) for u in features.urls):
            return None
        return "quote not found in extracted urls"

    if ev.location == "sender":
        if email.sender is None:
            return "email has no sender"
        field = email.sender
    elif ev.location == "subject":
        field = email.subject
    else:
        field = email.body

    if quote in normalize_ws(field):
        return None
    return f"quote not found in {ev.location}"


def check_element(el: SuspiciousElement, email: EmailInput, features: EmailFeatures) -> str | None:
    """Return None if the element is grounded, else a reason (never includes the value)."""
    value = normalize_ws(el.value)
    if not value:
        return "empty value"
    if el.type == "url":
        if any(value == normalize_ws(u.url) for u in features.urls):
            return None
        return "url not equal to any extracted url"
    if el.type == "sender":
        if email.sender is None:
            return "email has no sender"
        if value == normalize_ws(email.sender):
            return None
        return "sender not equal to email sender"
    if value in normalize_ws(email.body) or value in normalize_ws(email.subject):
        return None
    return "phrase not found in body or subject"


@dataclass(frozen=True)
class GroundingReport:
    """Outcome of one grounding pass. `failures` hold item index/kind/reason only, no email text."""

    result: InvestigationResult
    failures: list[str]
    rejected: int
    all_dropped: bool


def validate_investigation(
    result: InvestigationResult, email: EmailInput, features: EmailFeatures
) -> GroundingReport:
    """Single pure pass: drop ungrounded evidence/elements and tactics left without evidence.

    `risk_level` and `likely_phishing` are kept unchanged (PRD D-13). Input is not mutated.
    """
    failures: list[str] = []
    kept_evidence: list[Evidence] = []
    for i, ev in enumerate(result.evidence):
        reason = check_evidence(ev, email, features)
        if reason is None:
            kept_evidence.append(ev)
        else:
            failures.append(f"evidence[{i}] ({ev.location}): {reason}")

    kept_elements: list[SuspiciousElement] = []
    for i, el in enumerate(result.suspicious_elements):
        reason = check_element(el, email, features)
        if reason is None:
            kept_elements.append(el)
        else:
            failures.append(f"suspicious_elements[{i}] ({el.type}): {reason}")

    supported = {ev.tactic for ev in kept_evidence}
    kept_tactics = [t for t in result.tactics if t in supported]
    rejected = (len(result.evidence) - len(kept_evidence)) + (
        len(result.suspicious_elements) - len(kept_elements)
    )
    pruned = result.model_copy(
        update={
            "evidence": kept_evidence,
            "suspicious_elements": kept_elements,
            "tactics": kept_tactics,
        }
    )
    all_dropped = bool(result.tactics) and not kept_evidence
    return GroundingReport(
        result=pruned, failures=failures, rejected=rejected, all_dropped=all_dropped
    )


# Straight "..." and curly \u201c...\u201d quotes (LLMs often emit curly ones).
_QUOTED_RE = re.compile(r'"([^"]+)"|\u201c([^\u201d]+)\u201d')


def validate_explanation(expl: ExplanationResult, inv: InvestigationResult) -> list[str]:
    """Return failure reasons (empty if valid). Never includes explanation text.

    Checks (AGENTS.md section 4): every key-point `evidence_id` exists in `inv`, and any
    `"..."` quoted text in the explanation appears (normalised, case-sensitive) in a surviving
    evidence quote. The explanation schema has no tactic ids, so none are checked.
    """
    failures: list[str] = []
    known = {ev.id for ev in inv.evidence}
    for i, kp in enumerate(expl.key_points):
        for eid in kp.evidence_ids:
            if eid not in known:
                failures.append(f"key_points[{i}]: unknown evidence id {eid!r}")

    quotes = [normalize_ws(ev.quote) for ev in inv.evidence]
    fields = [("headline", expl.headline), ("summary", expl.summary)]
    fields += [(f"key_points[{i}]", kp.text) for i, kp in enumerate(expl.key_points)]
    fields.append(("confidence_statement", expl.confidence_statement))
    for name, text in fields:
        for j, m in enumerate(_QUOTED_RE.finditer(text)):
            q = normalize_ws(m.group(1) or m.group(2))
            if q and not any(q in eq for eq in quotes):
                failures.append(f"{name}: quoted text #{j} not found in any evidence quote")
    return failures
