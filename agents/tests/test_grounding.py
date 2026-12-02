"""Tests for agents.grounding (AGENTS.md section 5)."""

import pytest

from agents.grounding import (
    check_element,
    check_evidence,
    normalize_ws,
    validate_explanation,
    validate_investigation,
)
from contracts.agents import (
    Evidence,
    ExplanationResult,
    InvestigationResult,
    KeyPoint,
    Location,
    SuspiciousElement,
    Tactic,
)
from contracts.email import EmailInput
from contracts.ml import EmailFeatures, UrlInfo


def _features(urls: list[str]) -> EmailFeatures:
    return EmailFeatures(
        urls=[
            UrlInfo(
                url=u,
                domain="x.example",
                is_ip_host=False,
                is_shortener=False,
                has_at_symbol=False,
                num_subdomains=0,
                tld="example",
            )
            for u in urls
        ],
        sender_domain=None,
        sender_display_name=None,
        display_name_domain_mismatch=None,
        is_freemail_sender=None,
        num_urls=len(urls),
        body_length=0,
        uppercase_ratio=0.0,
        exclamation_count=0,
        urgency_terms=[],
        credential_terms=[],
        money_terms=[],
        has_html=False,
    )


def _ev(quote: str, location: Location) -> Evidence:
    return Evidence(id="e1", tactic="urgency", quote=quote, location=location, rationale="r")


EMAIL = EmailInput(
    sender="PayPal Support <help@paypa1.example>",
    subject="Urgent: verify  your account",
    body="Dear customer,\nyour account\u00a0is Locked.\n\nClick http://paypa1.example/login now",
)
FEATURES = _features(["http://paypa1.example/login"])


def test_normalize_ws() -> None:
    assert normalize_ws("  a \u00a0 b\n\t c\u2003d  ") == "a b c d"
    assert normalize_ws("e\u0301") == "\u00e9"  # NFC
    assert normalize_ws("Ab") == "Ab"  # case kept


@pytest.mark.parametrize(
    ("quote", "location", "ok"),
    [
        ("verify your account", "subject", True),  # whitespace collapse in field
        ("Urgent:", "subject", True),
        ("urgent:", "subject", False),  # case-sensitive
        ("your account is Locked", "body", True),  # NBSP + newline in field
        ("your  account\nis   Locked", "body", True),  # whitespace in quote
        ("your account is locked", "body", False),  # case mismatch
        ("ccou", "body", True),  # substring of a word is allowed (plain substring)
        ("verify", "body", False),  # wrong location (only in subject)
        ("Locked", "subject", False),
        ("help@paypa1.example", "sender", True),
        ("PayPal Support", "sender", True),
        ("Locked", "sender", False),
        ("paypa1.example/login", "url", True),
        ("http://paypa1.example/login", "url", True),
        ("Click", "url", False),  # in body, not in url list
        ("", "body", False),
        ("   \u00a0\n", "subject", False),
    ],
)
def test_check_evidence_table(quote: str, location: Location, ok: bool) -> None:
    result = check_evidence(_ev(quote, location), EMAIL, FEATURES)
    assert (result is None) is ok
    if not ok:
        assert isinstance(result, str) and result


def test_nfc_equivalence() -> None:
    email = EmailInput(subject="caf\u00e9 offer", body="b")
    decomposed = "cafe\u0301 offer"
    assert check_evidence(_ev(decomposed, "subject"), email, FEATURES) is None
    email2 = EmailInput(subject="cafe\u0301 offer", body="b")
    assert check_evidence(_ev("caf\u00e9", "subject"), email2, FEATURES) is None


def test_sender_none_fails() -> None:
    email = EmailInput(sender=None, body="hello")
    reason = check_evidence(_ev("hello", "sender"), email, FEATURES)
    assert reason is not None


def test_url_location_ignores_body_urls() -> None:
    email = EmailInput(body="see http://only-in-body.example")
    assert check_evidence(_ev("only-in-body.example", "url"), email, _features([])) is not None


def test_reason_does_not_leak_quote() -> None:
    reason = check_evidence(_ev("SECRET-QUOTE", "body"), EMAIL, FEATURES)
    assert reason is not None and "SECRET-QUOTE" not in reason


def _el(kind: str, value: str) -> SuspiciousElement:
    return SuspiciousElement.model_validate({"type": kind, "value": value, "reason": "r"})


@pytest.mark.parametrize(
    ("kind", "value", "ok"),
    [
        ("url", "http://paypa1.example/login", True),
        ("url", "paypa1.example/login", False),  # must equal, not substring
        ("url", "http://other.example", False),
        ("sender", "PayPal Support  <help@paypa1.example>", True),
        ("sender", "help@paypa1.example", False),  # must equal
        ("phrase", "your account is Locked", True),
        ("phrase", "verify your account", True),  # subject
        ("phrase", "your account is locked", False),  # case-sensitive
        ("phrase", "nowhere", False),
        ("phrase", "  ", False),
    ],
)
def test_check_element_table(kind: str, value: str, ok: bool) -> None:
    result = check_element(_el(kind, value), EMAIL, FEATURES)
    assert (result is None) is ok
    if result is not None:
        assert value.strip() not in result or not value.strip()


def test_check_element_sender_none() -> None:
    assert check_element(_el("sender", "x"), EmailInput(sender=None, body="b"), FEATURES)


def _evt(eid: str, tactic: Tactic, quote: str, location: Location = "body") -> Evidence:
    return Evidence(id=eid, tactic=tactic, quote=quote, location=location, rationale="r")


def _inv(
    tactics: list[Tactic],
    evidence: list[Evidence],
    elements: list[SuspiciousElement] | None = None,
) -> InvestigationResult:
    return InvestigationResult(
        risk_level="high",
        likely_phishing=True,
        tactics=tactics,
        evidence=evidence,
        suspicious_elements=elements or [],
        agent_assessment="spam",
        summary="s",
    )


def test_tactic_dropped_when_only_evidence_fails() -> None:
    inv = _inv(
        ["urgency", "credential_request"],
        [_evt("e1", "urgency", "Urgent:", "subject"), _evt("e2", "credential_request", "BOGUS")],
    )
    report = validate_investigation(inv, EMAIL, FEATURES)
    assert report.result.tactics == ["urgency"]
    assert [e.id for e in report.result.evidence] == ["e1"]
    assert report.rejected == 1
    assert not report.all_dropped
    assert report.result.risk_level == "high" and report.result.likely_phishing is True


def test_tactic_kept_with_one_surviving_evidence() -> None:
    inv = _inv(
        ["urgency"],
        [_evt("e1", "urgency", "BOGUS"), _evt("e2", "urgency", "Locked")],
    )
    report = validate_investigation(inv, EMAIL, FEATURES)
    assert report.result.tactics == ["urgency"]
    assert report.rejected == 1
    assert not report.all_dropped


def test_all_dropped_true() -> None:
    inv = _inv(["urgency"], [_evt("e1", "urgency", "BOGUS")])
    report = validate_investigation(inv, EMAIL, FEATURES)
    assert report.all_dropped
    assert report.result.tactics == [] and report.result.evidence == []


def test_no_tactics_claimed_not_all_dropped() -> None:
    inv = _inv([], [_evt("e1", "other", "BOGUS")])
    report = validate_investigation(inv, EMAIL, FEATURES)
    assert not report.all_dropped
    assert report.rejected == 1
    empty = validate_investigation(_inv([], []), EMAIL, FEATURES)
    assert not empty.all_dropped and empty.rejected == 0 and empty.failures == []


def test_elements_pruned_and_counted() -> None:
    inv = _inv(
        ["urgency"],
        [_evt("e1", "urgency", "Locked")],
        [
            _el("url", "http://paypa1.example/login"),
            _el("url", "http://evil.example"),
            _el("phrase", "zzz"),
        ],
    )
    report = validate_investigation(inv, EMAIL, FEATURES)
    assert [e.value for e in report.result.suspicious_elements] == ["http://paypa1.example/login"]
    assert report.rejected == 2
    assert len(report.failures) == 2


def test_input_not_mutated() -> None:
    inv = _inv(["urgency"], [_evt("e1", "urgency", "BOGUS")], [_el("phrase", "zzz")])
    before = inv.model_copy(deep=True)
    validate_investigation(inv, EMAIL, FEATURES)
    assert inv == before


def test_failures_contain_no_quote_text() -> None:
    inv = _inv(
        ["urgency"],
        [_evt("e1", "urgency", "SECRET-QUOTE")],
        [_el("phrase", "SECRET-PHRASE"), _el("url", "http://SECRET-URL.example")],
    )
    report = validate_investigation(inv, EMAIL, FEATURES)
    joined = " ".join(report.failures)
    assert report.failures
    assert "SECRET" not in joined


def _expl(text: str = "t", ids: list[str] | None = None, headline: str = "h") -> ExplanationResult:
    return ExplanationResult(
        headline=headline,
        summary="s",
        key_points=[KeyPoint(text=text, evidence_ids=ids or [])],
        confidence_statement="c",
    )


def test_explanation_unknown_id() -> None:
    inv = _inv(["urgency"], [_evt("e1", "urgency", "Locked")])
    failures = validate_explanation(_expl(ids=["e1", "e9"]), inv)
    assert len(failures) == 1 and "e9" in failures[0]


def test_explanation_quote_not_in_evidence() -> None:
    inv = _inv(["urgency"], [_evt("e1", "urgency", "your account is Locked")])
    failures = validate_explanation(_expl(text='It says "totally invented"', ids=["e1"]), inv)
    assert len(failures) == 1 and "totally invented" not in failures[0]


def test_explanation_quote_in_evidence_passes() -> None:
    inv = _inv(["urgency"], [_evt("e1", "urgency", "your account is  Locked")])
    expl = _expl(text='Warns "account is Locked"', ids=["e1"], headline='Saw "your account"')
    assert validate_explanation(expl, inv) == []


def test_explanation_without_quotes_passes() -> None:
    inv = _inv([], [])
    assert validate_explanation(_expl(), inv) == []


def test_explanation_curly_quote_checked() -> None:
    inv = _inv(["urgency"], [_evt("e1", "urgency", "your account is Locked")])
    bad = _expl(text="It says \u201ctotally invented\u201d", ids=["e1"])
    good = _expl(text="It says \u201caccount is Locked\u201d", ids=["e1"])
    assert len(validate_explanation(bad, inv)) == 1
    assert validate_explanation(good, inv) == []
