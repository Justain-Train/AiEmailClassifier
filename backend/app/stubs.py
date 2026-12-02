"""TEMPORARY backend-local stand-ins for MockPredictor (ML-2) and the FakeLLM orchestrator (AG-2).

They exist only so the API can be built and tested before Dev 1 and Dev 2 deliver. deps.py
prefers the real `ml` / `agents` implementations as soon as they are importable. Delete this
module once ML-2 and AG-2 have landed. Nothing here is a project result: model_version and
llm_model are marked "stub".
"""

import re
import time
from datetime import UTC, datetime
from urllib.parse import urlparse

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
    UrlInfo,
)

STUB_MODEL_VERSION = "stub-0"
STUB_LLM_MODEL = "stub-llm"
_URL_RE = re.compile(r"https?://[^\s<>\"')]+")
_SPAM_TERMS = ("verify", "password", "urgent", "winner", "click here", "account suspended", "$$$")
_URGENCY = ("urgent", "immediately", "act now", "within 24 hours")
_CREDENTIAL = ("password", "verify", "login", "ssn")
_MONEY = ("$", "wire transfer", "bank", "prize")
_FREEMAIL = ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com")
_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl")


def _found(text: str, terms: tuple[str, ...]) -> list[str]:
    low = text.lower()
    out = []
    for t in terms:
        i = low.find(t)
        if i >= 0:
            out.append(text[i : i + len(t)])
    return out


class StubPredictor:
    """Deterministic keyword rules. Same contract as ml.inference.MockPredictor."""

    def extract_features(self, email: EmailInput) -> EmailFeatures:
        text = f"{email.subject}\n{email.body}"
        urls = []
        for u in _URL_RE.findall(email.body):
            host = urlparse(u).hostname or ""
            urls.append(
                UrlInfo(
                    url=u,
                    domain=host,
                    is_ip_host=bool(re.fullmatch(r"[\d.]+", host)),
                    is_shortener=host in _SHORTENERS,
                    has_at_symbol="@" in u,
                    num_subdomains=max(host.count(".") - 1, 0),
                    tld=host.rsplit(".", 1)[-1] if "." in host else "",
                )
            )
        sender_domain = None
        if email.sender and "@" in email.sender:
            sender_domain = email.sender.rsplit("@", 1)[1].strip(" >").lower()
        letters = [c for c in text if c.isalpha()]
        return EmailFeatures(
            urls=urls,
            sender_domain=sender_domain,
            sender_display_name=None,
            display_name_domain_mismatch=None,
            is_freemail_sender=(sender_domain in _FREEMAIL) if sender_domain else None,
            num_urls=len(urls),
            body_length=len(email.body),
            uppercase_ratio=(sum(c.isupper() for c in letters) / len(letters)) if letters else 0.0,
            exclamation_count=text.count("!"),
            urgency_terms=_found(text, _URGENCY),
            credential_terms=_found(text, _CREDENTIAL),
            money_terms=_found(text, _MONEY),
            has_html=False,
        )

    def predict(self, email: EmailInput) -> MLPrediction:
        start = time.perf_counter()
        text = f"{email.subject}\n{email.body}"
        hits = _found(text, _SPAM_TERMS)
        p_spam = min(0.05 + 0.3 * len(hits), 0.99)
        label = "spam" if p_spam >= 0.5 else "legitimate"
        return MLPrediction(
            label=label,
            confidence=p_spam if label == "spam" else 1 - p_spam,
            probabilities={"spam": p_spam, "legitimate": 1 - p_spam},
            model_version=STUB_MODEL_VERSION,
            relevant_features=[
                RelevantFeature(
                    name=f"token:{h.lower()}", value=1.0, contribution=0.3, source="text"
                )
                for h in hits[:10]
            ],
            latency_ms=(time.perf_counter() - start) * 1000,
        )

    def info(self) -> ModelInfo:
        return ModelInfo(
            model_version=STUB_MODEL_VERSION,
            family="stub",
            feature_set="text",
            labels=["legitimate", "spam"],
            trained_at=datetime(1970, 1, 1, tzinfo=UTC),
            git_sha="stub",
            data_sha256="stub",
            split_sha256="stub",
            routing_legit_threshold=0.9,
        )


def _meta(agent: str, status: str, error: str | None = None) -> AgentRunMeta:
    return AgentRunMeta.model_validate(
        {
            "agent": agent,
            "status": status,
            "prompt_version": f"{agent}@stub",
            "llm_model": STUB_LLM_MODEL,
            "attempts": 1,
            "grounding_rejected": 0,
            "latency_ms": 1.0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "error": error,
        }
    )


class StubOrchestrator:
    """Routing per AGENTS.md §2 plus canned grounded outputs. `fail=True` simulates a failure."""

    def __init__(self, threshold: float, agents_enabled: bool = True, fail: bool = False) -> None:
        self.threshold = threshold
        self.agents_enabled = agents_enabled
        self.fail = fail

    def route(self, prediction: MLPrediction) -> RoutingDecision:
        t = self.threshold
        if not self.agents_enabled:
            return RoutingDecision(run_agents=False, reason="agents_disabled", threshold=t)
        if prediction.label == "legitimate" and prediction.probabilities["legitimate"] >= t:
            return RoutingDecision(
                run_agents=False, reason="high_confidence_legitimate", threshold=t
            )
        if prediction.label != "legitimate":
            return RoutingDecision(run_agents=True, reason="suspicious_label", threshold=t)
        return RoutingDecision(run_agents=True, reason="low_confidence", threshold=t)

    def _explanation(self, prediction: MLPrediction, inv: InvestigationResult) -> ExplanationResult:
        return ExplanationResult(
            headline=f"Stub explanation for a {prediction.label} prediction",
            summary=inv.summary,
            key_points=[KeyPoint(text=e.rationale, evidence_ids=[e.id]) for e in inv.evidence[:5]]
            or [KeyPoint(text="No grounded evidence found.", evidence_ids=[])],
            confidence_statement=f"ML label {prediction.label}; risk {inv.risk_level}.",
        )

    def run(
        self, email: EmailInput, prediction: MLPrediction, features: EmailFeatures
    ) -> AgentOutcome:
        if self.fail:
            return AgentOutcome(
                investigation=None,
                explanation=None,
                runs=[_meta("investigation", "failed", "stub failure")],
            )
        terms = features.urgency_terms + features.credential_terms
        evidence = [
            Evidence(
                id=f"e{i + 1}",
                tactic="urgency" if t in features.urgency_terms else "credential_request",
                quote=t,
                location="body" if t in email.body else "subject",
                rationale="Stub: lexicon match.",
            )
            for i, t in enumerate(terms)
        ]
        inv = InvestigationResult(
            risk_level="high" if evidence else "low",
            likely_phishing=bool(features.credential_terms),
            tactics=sorted({e.tactic for e in evidence}),
            evidence=evidence,
            suspicious_elements=[],
            agent_assessment="spam" if evidence else "uncertain",
            summary="Stub investigation.",
        )
        return AgentOutcome(
            investigation=inv,
            explanation=self._explanation(prediction, inv),
            runs=[_meta("investigation", "succeeded"), _meta("explanation", "succeeded")],
        )

    def explain(self, prediction: MLPrediction, investigation: InvestigationResult) -> AgentOutcome:
        if self.fail:
            return AgentOutcome(
                investigation=None,
                explanation=None,
                runs=[_meta("explanation", "failed", "stub failure")],
            )
        return AgentOutcome(
            investigation=None,
            explanation=self._explanation(prediction, investigation),
            runs=[_meta("explanation", "succeeded")],
        )
