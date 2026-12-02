"""ML schemas (owner: Dev 1). ARCHITECTURE.md §4.2."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Label = Literal["legitimate", "spam"]
"""Binary label, PRD D-1. "spam" includes phishing."""


class UrlInfo(BaseModel):
    url: str
    """As found in the body (exact substring)."""
    domain: str
    is_ip_host: bool
    is_shortener: bool
    has_at_symbol: bool
    num_subdomains: int
    tld: str


class EmailFeatures(BaseModel):
    """Deterministic features computed by ml.features; also given to agents."""

    urls: list[UrlInfo]
    sender_domain: str | None
    sender_display_name: str | None
    display_name_domain_mismatch: bool | None
    is_freemail_sender: bool | None
    num_urls: int
    body_length: int
    uppercase_ratio: float
    exclamation_count: int
    urgency_terms: list[str]
    credential_terms: list[str]
    money_terms: list[str]
    has_html: bool


class RelevantFeature(BaseModel):
    name: str
    value: str | float | bool
    contribution: float | None
    """Signed weight toward the predicted label; None if the model can't attribute."""
    source: Literal["text", "url", "sender", "structure"]


class MLPrediction(BaseModel):
    label: Label
    confidence: float = Field(ge=0.0, le=1.0)
    """Calibrated P(label)."""
    probabilities: dict[Label, float]
    model_version: str
    relevant_features: list[RelevantFeature] = Field(max_length=10)
    latency_ms: float


class ModelInfo(BaseModel):
    model_version: str
    family: str
    feature_set: str
    labels: list[Label]
    trained_at: datetime
    git_sha: str
    data_sha256: str
    split_sha256: str
    routing_legit_threshold: float
