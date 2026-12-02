"""All SQL lives here. Services call these functions; routes never touch the DB."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import Subquery

from app.db.models import AgentRun, Classification, Email
from contracts import AgentRunMeta, EmailFeatures, MLPrediction, RoutingDecision

SortKey = Literal["created_at", "-created_at", "confidence", "-confidence"]
RUNNING_STATUSES = ("investigating", "explaining")


@dataclass
class ListFilters:
    label: str | None = None
    risk_level: str | None = None
    likely_phishing: bool | None = None
    status: str | None = None
    q: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


async def insert_email(
    session: AsyncSession,
    *,
    sender: str | None,
    receiver: str | None,
    subject: str,
    body: str,
    body_sha256: str,
    email_date: datetime | None,
    origin: str,
) -> Email:
    email = Email(
        id=uuid.uuid4(),
        sender=sender,
        receiver=receiver,
        subject=subject,
        body=body,
        body_sha256=body_sha256,
        email_date=email_date,
        origin=origin,
        status="received",
    )
    session.add(email)
    await session.flush()
    return email


async def existing_body_hashes(session: AsyncSession, hashes: list[str]) -> set[str]:
    """Which of these body hashes are already stored (seed idempotency, BE-6)."""
    if not hashes:
        return set()
    result = await session.execute(select(Email.body_sha256).where(Email.body_sha256.in_(hashes)))
    return set(result.scalars())


async def get_email(session: AsyncSession, email_id: uuid.UUID) -> Email | None:
    return await session.get(Email, email_id, populate_existing=True)


async def set_status(session: AsyncSession, email_id: uuid.UUID, status: str) -> None:
    await session.execute(
        update(Email).where(Email.id == email_id).values(status=status, updated_at=func.now())
    )


async def claim_for_agents(session: AsyncSession, email_id: uuid.UUID, status: str) -> bool:
    """Atomically move an email into a running status. False if agents are already running."""
    result = await session.execute(
        update(Email)
        .where(Email.id == email_id, Email.status.not_in(RUNNING_STATUSES))
        .values(status=status, updated_at=func.now())
        .returning(Email.id)
    )
    return result.first() is not None


async def insert_classification(
    session: AsyncSession,
    email_id: uuid.UUID,
    prediction: MLPrediction,
    features: EmailFeatures,
    routing: RoutingDecision,
) -> Classification:
    row = Classification(
        id=uuid.uuid4(),
        email_id=email_id,
        label=prediction.label,
        confidence=prediction.confidence,
        probabilities=prediction.probabilities,
        model_version=prediction.model_version,
        relevant_features=[f.model_dump(mode="json") for f in prediction.relevant_features],
        features=features.model_dump(mode="json"),
        run_agents=routing.run_agents,
        routing_reason=routing.reason,
        routing_threshold=routing.threshold,
        latency_ms=prediction.latency_ms,
    )
    session.add(row)
    await session.flush()
    return row


async def set_manual_routing(session: AsyncSession, classification_id: uuid.UUID) -> None:
    await session.execute(
        update(Classification)
        .where(Classification.id == classification_id)
        .values(run_agents=True, routing_reason="manual")
    )


async def latest_classification(
    session: AsyncSession, email_id: uuid.UUID
) -> Classification | None:
    result = await session.execute(
        select(Classification)
        .where(Classification.email_id == email_id)
        .order_by(Classification.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def insert_agent_run(
    session: AsyncSession,
    email_id: uuid.UUID,
    classification_id: uuid.UUID,
    meta: AgentRunMeta,
    output: dict[str, Any] | None,
) -> None:
    session.add(
        AgentRun(
            id=uuid.uuid4(),
            email_id=email_id,
            classification_id=classification_id,
            agent=meta.agent,
            status=meta.status,
            output=output,
            risk_level=output.get("risk_level")
            if output and meta.agent == "investigation"
            else None,
            likely_phishing=(
                output.get("likely_phishing") if output and meta.agent == "investigation" else None
            ),
            prompt_version=meta.prompt_version,
            llm_model=meta.llm_model,
            attempts=meta.attempts,
            grounding_rejected=meta.grounding_rejected,
            latency_ms=meta.latency_ms,
            input_tokens=meta.input_tokens,
            output_tokens=meta.output_tokens,
            cost_usd=Decimal(str(meta.cost_usd)),
            error=meta.error,
        )
    )
    await session.flush()


async def latest_run(
    session: AsyncSession, email_id: uuid.UUID, agent: str, *, succeeded_only: bool
) -> AgentRun | None:
    stmt = select(AgentRun).where(AgentRun.email_id == email_id, AgentRun.agent == agent)
    if succeeded_only:
        stmt = stmt.where(AgentRun.status == "succeeded")
    result = await session.execute(stmt.order_by(AgentRun.created_at.desc()).limit(1))
    return result.scalar_one_or_none()


def _latest_classification_sq() -> Subquery:
    return (
        select(Classification)
        .ext(distinct_on(Classification.email_id))
        .order_by(Classification.email_id, Classification.created_at.desc())
        .subquery("lc")
    )


def _latest_investigation_sq() -> Subquery:
    return (
        select(AgentRun)
        .where(AgentRun.agent == "investigation", AgentRun.status == "succeeded")
        .ext(distinct_on(AgentRun.email_id))
        .order_by(AgentRun.email_id, AgentRun.created_at.desc())
        .subquery("li")
    )


def _summary_select() -> tuple[Select[Any], Subquery, Subquery]:
    lc = _latest_classification_sq()
    li = _latest_investigation_sq()
    stmt = (
        select(
            Email.id,
            Email.sender,
            Email.subject,
            Email.status,
            Email.created_at,
            lc.c.label,
            lc.c.confidence,
            li.c.risk_level,
            li.c.likely_phishing,
        )
        .outerjoin(lc, lc.c.email_id == Email.id)
        .outerjoin(li, li.c.email_id == Email.id)
    )
    return stmt, lc, li


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_emails(
    session: AsyncSession, filters: ListFilters, sort: SortKey, page: int, page_size: int
) -> tuple[list[dict[str, Any]], int]:
    stmt, lc, li = _summary_select()
    conds = []
    if filters.label:
        conds.append(lc.c.label == filters.label)
    if filters.risk_level:
        conds.append(li.c.risk_level == filters.risk_level)
    if filters.likely_phishing is not None:
        conds.append(li.c.likely_phishing.is_(filters.likely_phishing))
    if filters.status:
        conds.append(Email.status == filters.status)
    if filters.q:
        pattern = f"%{_escape_like(filters.q)}%"
        conds.append(
            or_(Email.subject.ilike(pattern, escape="\\"), Email.sender.ilike(pattern, escape="\\"))
        )
    if filters.created_from:
        conds.append(Email.created_at >= filters.created_from)
    if filters.created_to:
        conds.append(Email.created_at <= filters.created_to)
    if conds:
        stmt = stmt.where(and_(*conds))

    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()

    order = {
        "created_at": Email.created_at.asc(),
        "-created_at": Email.created_at.desc(),
        "confidence": lc.c.confidence.asc().nulls_last(),
        "-confidence": lc.c.confidence.desc().nulls_last(),
    }[sort]
    rows = await session.execute(
        stmt.order_by(order, Email.id).offset((page - 1) * page_size).limit(page_size)
    )
    return [dict(r._mapping) for r in rows], total


async def recent_suspicious(session: AsyncSession, limit: int = 10) -> list[dict[str, Any]]:
    stmt, lc, li = _summary_select()
    stmt = stmt.where(or_(lc.c.label == "spam", li.c.risk_level.in_(("medium", "high"))))
    rows = await session.execute(stmt.order_by(Email.created_at.desc()).limit(limit))
    return [dict(r._mapping) for r in rows]


async def stats_aggregates(session: AsyncSession) -> dict[str, Any]:
    lc = _latest_classification_sq()
    li = _latest_investigation_sq()

    total = (await session.execute(select(func.count(Email.id)))).scalar_one()
    by_status = dict(
        (await session.execute(select(Email.status, func.count()).group_by(Email.status))).all()
    )
    by_label: dict[str, int] = dict(
        (await session.execute(select(lc.c.label, func.count()).group_by(lc.c.label))).all()
    )
    by_risk: dict[str, int] = dict(
        (
            await session.execute(
                select(li.c.risk_level, func.count())
                .where(li.c.risk_level.is_not(None))
                .group_by(li.c.risk_level)
            )
        ).all()
    )
    cls_row = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(lc.c.run_agents.is_(True)),
                func.avg(lc.c.latency_ms),
            ).select_from(lc)
        )
    ).one()
    routed_failed = (
        await session.execute(
            select(func.count())
            .select_from(Email)
            .join(lc, lc.c.email_id == Email.id)
            .where(lc.c.run_agents.is_(True), Email.status == "agent_failed")
        )
    ).scalar_one()
    phishing = (
        await session.execute(
            select(func.count())
            .select_from(li)
            .join(lc, lc.c.email_id == li.c.email_id)
            .where(li.c.likely_phishing.is_(True), lc.c.label == "spam")
        )
    ).scalar_one()
    agent_row = (
        await session.execute(select(func.avg(AgentRun.latency_ms), func.sum(AgentRun.cost_usd)))
    ).one()
    return {
        "total": total,
        "by_status": by_status,
        "by_label": by_label,
        "by_risk": by_risk,
        "classified": cls_row[0],
        "routed": cls_row[1],
        "avg_ml_latency_ms": float(cls_row[2] or 0.0),
        "routed_failed": routed_failed,
        "likely_phishing_count": phishing,
        "avg_agent_latency_ms": float(agent_row[0]) if agent_row[0] is not None else None,
        "total_llm_cost_usd": float(agent_row[1] or 0),
    }


async def stuck_email_ids(session: AsyncSession, older_than: timedelta) -> list[uuid.UUID]:
    result = await session.execute(
        select(Email.id).where(
            Email.status.in_(RUNNING_STATUSES), Email.updated_at < func.now() - older_than
        )
    )
    return list(result.scalars())
