"""Shared cross-workstream contracts (ARCHITECTURE.md §4)."""

from contracts.agents import (
    AgentName,
    AgentOutcome,
    AgentRunMeta,
    AgentRunStatus,
    Evidence,
    ExplanationResult,
    InvestigationResult,
    KeyPoint,
    Location,
    RiskLevel,
    RoutingDecision,
    RoutingReason,
    SuspiciousElement,
    Tactic,
)
from contracts.email import EmailInput, EmailStatus
from contracts.ml import EmailFeatures, Label, MLPrediction, ModelInfo, RelevantFeature, UrlInfo

__all__ = [
    "AgentName",
    "AgentOutcome",
    "AgentRunMeta",
    "AgentRunStatus",
    "EmailFeatures",
    "EmailInput",
    "EmailStatus",
    "Evidence",
    "ExplanationResult",
    "InvestigationResult",
    "KeyPoint",
    "Label",
    "Location",
    "MLPrediction",
    "ModelInfo",
    "RelevantFeature",
    "RiskLevel",
    "RoutingDecision",
    "RoutingReason",
    "SuspiciousElement",
    "Tactic",
    "UrlInfo",
]
