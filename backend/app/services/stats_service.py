"""Dashboard statistics (API.md §2 DashboardStats)."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db import repositories as repo
from app.db.models import EMAIL_STATUSES
from app.schemas import DashboardStats, EmailSummary


def _pct(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 2) if whole else 0.0


def summary(row: dict[str, Any]) -> EmailSummary:
    return EmailSummary.model_validate(row)


async def dashboard_stats(session: AsyncSession) -> DashboardStats:
    agg = await repo.stats_aggregates(session)
    recent = await repo.recent_suspicious(session)
    return DashboardStats(
        total=agg["total"],
        by_label={lbl: agg["by_label"].get(lbl, 0) for lbl in ("legitimate", "spam")},
        likely_phishing_count=agg["likely_phishing_count"],
        by_risk={r: agg["by_risk"].get(r, 0) for r in ("low", "medium", "high")},
        by_status={s: agg["by_status"].get(s, 0) for s in EMAIL_STATUSES},
        routed_to_agents_pct=_pct(agg["routed"], agg["classified"]),
        agent_failure_pct=_pct(agg["routed_failed"], agg["routed"]),
        avg_ml_latency_ms=agg["avg_ml_latency_ms"],
        avg_agent_latency_ms=agg["avg_agent_latency_ms"],
        total_llm_cost_usd=agg["total_llm_cost_usd"],
        recent_suspicious=[summary(r) for r in recent],
    )
