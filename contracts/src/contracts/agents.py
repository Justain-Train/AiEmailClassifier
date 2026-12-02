"""Agent schemas (owner: Dev 2). ARCHITECTURE.md §4.3."""

from typing import Literal

from pydantic import BaseModel

RiskLevel = Literal["low", "medium", "high"]
Tactic = Literal[
    "urgency",
    "authority_impersonation",
    "brand_impersonation",
    "credential_request",
    "payment_request",
    "suspicious_link",
    "sender_spoofing",
    "reward_lure",
    "threat_or_fear",
    "generic_greeting",
    "attachment_lure",
    "prompt_injection_attempt",
    "other",
]
Location = Literal["subject", "body", "sender", "url"]
RoutingReason = Literal[
    "high_confidence_legitimate", "suspicious_label", "low_confidence", "agents_disabled", "manual"
]


class RoutingDecision(BaseModel):
    run_agents: bool
    reason: RoutingReason
    threshold: float


class Evidence(BaseModel):
    id: str
    tactic: Tactic
    quote: str
    """Must be an exact substring of the email field at `location`."""
    location: Location
    rationale: str


class SuspiciousElement(BaseModel):
    type: Literal["url", "sender", "phrase"]
    value: str
    reason: str


class InvestigationResult(BaseModel):
    risk_level: RiskLevel
    likely_phishing: bool
    """Agent finding, NOT a label."""
    tactics: list[Tactic]
    evidence: list[Evidence]
    suspicious_elements: list[SuspiciousElement]
    agent_assessment: Literal["legitimate", "spam", "uncertain"]
    """Second opinion; never overrides the ML label."""
    summary: str


class KeyPoint(BaseModel):
    text: str
    evidence_ids: list[str]


class ExplanationResult(BaseModel):
    headline: str
    summary: str
    key_points: list[KeyPoint]
    confidence_statement: str


AgentName = Literal["investigation", "explanation"]
AgentRunStatus = Literal["succeeded", "failed", "invalid_output"]


class AgentRunMeta(BaseModel):
    agent: AgentName
    status: AgentRunStatus
    prompt_version: str
    llm_model: str
    attempts: int
    grounding_rejected: int
    latency_ms: float
    input_tokens: int
    output_tokens: int
    cost_usd: float
    error: str | None


class AgentOutcome(BaseModel):
    investigation: InvestigationResult | None
    explanation: ExplanationResult | None
    runs: list[AgentRunMeta]
