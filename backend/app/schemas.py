"""API-only response models (API.md §2). Payload pieces reuse `contracts`."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from contracts import (
    AgentRunMeta,
    EmailFeatures,
    EmailInput,
    EmailStatus,
    ExplanationResult,
    InvestigationResult,
    Label,
    MLPrediction,
    RiskLevel,
    RoutingDecision,
)


class EmailSubmission(EmailInput):
    content_type: Literal["text", "html"] = "text"


class EmailSummary(BaseModel):
    id: UUID
    sender: str | None
    subject: str
    status: EmailStatus
    label: Label | None
    confidence: float | None
    risk_level: RiskLevel | None
    likely_phishing: bool | None
    created_at: datetime


class AgentSection[T](BaseModel):
    result: T | None = None
    meta: AgentRunMeta | None = None


class EmailDetail(BaseModel):
    id: UUID
    email: EmailInput
    status: EmailStatus
    classification: MLPrediction | None
    routing: RoutingDecision | None
    features: EmailFeatures | None
    investigation: AgentSection[InvestigationResult]
    explanation: AgentSection[ExplanationResult]
    created_at: datetime
    updated_at: datetime


class ClassifyResponse(BaseModel):
    classification: MLPrediction
    features: EmailFeatures
    routing: RoutingDecision


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int


class DashboardStats(BaseModel):
    total: int
    by_label: dict[Label, int]
    likely_phishing_count: int
    by_risk: dict[RiskLevel, int]
    by_status: dict[EmailStatus, int]
    routed_to_agents_pct: float
    """Percent (0-100) of classified emails routed to the agents."""
    agent_failure_pct: float
    """Percent (0-100) of routed emails whose status is agent_failed."""
    avg_ml_latency_ms: float
    avg_agent_latency_ms: float | None
    """Mean latency of a single agent run (investigation or explanation)."""
    total_llm_cost_usd: float
    recent_suspicious: list[EmailSummary]


class MetricsReport(BaseModel):
    model_comparison: dict[str, Any] | None
    training_size: dict[str, Any] | None
    test_report: dict[str, Any] | None
    feature_analysis: dict[str, Any] | None
    error_analysis: dict[str, Any] | None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    model_loaded: bool
    model_version: str | None


class ErrorDetail(BaseModel):
    field: str
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = []
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
