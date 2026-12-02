"""SQLAlchemy models matching ARCHITECTURE.md §6."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    REAL,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMAIL_STATUSES = (
    "received",
    "classified",
    "investigating",
    "explaining",
    "completed",
    "agent_failed",
)
email_status = Enum(*EMAIL_STATUSES, name="email_status")


class Base(DeclarativeBase):
    pass


class Email(Base):
    __tablename__ = "emails"
    __table_args__ = (
        CheckConstraint("origin IN ('api','seed')", name="emails_origin_check"),
        Index("ix_emails_status", "status"),
        Index("ix_emails_created_at", text("created_at DESC")),
        Index("ix_emails_body_sha256", "body_sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sender: Mapped[str | None] = mapped_column(Text)
    receiver: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    body_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    email_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(email_status, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Classification(Base):
    __tablename__ = "classifications"
    __table_args__ = (
        Index(
            "ix_classifications_email_created",
            "email_id",
            text("created_at DESC"),
        ),
        Index("ix_classifications_label", "label"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("emails.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(REAL, nullable=False)
    probabilities: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    relevant_features: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    run_agents: Mapped[bool] = mapped_column(Boolean, nullable=False)
    routing_reason: Mapped[str] = mapped_column(Text, nullable=False)
    routing_threshold: Mapped[float] = mapped_column(REAL, nullable=False)
    latency_ms: Mapped[float] = mapped_column(REAL, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint("agent IN ('investigation','explanation')", name="agent_runs_agent_check"),
        Index(
            "ix_agent_runs_email_agent_created",
            "email_id",
            "agent",
            text("created_at DESC"),
        ),
        Index("ix_agent_runs_risk_level", "risk_level"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("emails.id", ondelete="CASCADE"), nullable=False
    )
    classification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("classifications.id", ondelete="CASCADE"), nullable=False
    )
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    risk_level: Mapped[str | None] = mapped_column(Text)
    likely_phishing: Mapped[bool | None] = mapped_column(Boolean)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    llm_model: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    grounding_rejected: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[float] = mapped_column(REAL, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
