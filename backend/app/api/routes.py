"""Thin routers: validate → service → response (API.md §1)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import repositories as repo
from app.deps import get_service, get_session, get_settings_dep
from app.errors import ModelUnavailableError
from app.schemas import (
    ClassifyResponse,
    DashboardStats,
    EmailDetail,
    EmailSubmission,
    EmailSummary,
    ErrorResponse,
    HealthResponse,
    MetricsReport,
    Page,
)
from app.services import metrics_service, stats_service
from app.services.analysis_service import AnalysisService
from app.settings import Settings
from contracts import EmailStatus, Label, ModelInfo, RiskLevel

Service = Annotated[AnalysisService, Depends(get_service)]
Session = Annotated[AsyncSession, Depends(get_session)]
Config = Annotated[Settings, Depends(get_settings_dep)]

ERRORS: dict[int | str, dict[str, object]] = {
    code: {"model": ErrorResponse} for code in (400, 401, 404, 409, 413, 422, 500, 503)
}

health_router = APIRouter(tags=["health"])
router = APIRouter(responses=ERRORS)


@health_router.get("/health", response_model=HealthResponse)
async def health(service: Service, session: Session) -> HealthResponse:
    try:
        await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    version = service.predictor.info().model_version if service.predictor else None
    return HealthResponse(
        status="ok" if db_ok and version else "degraded",
        database=db_ok,
        model_loaded=version is not None,
        model_version=version,
    )


@router.post("/emails", status_code=202, response_model=EmailDetail, tags=["emails"])
async def submit_email(
    body: EmailSubmission, service: Service, session: Session, tasks: BackgroundTasks
) -> EmailDetail:
    detail, schedule = await service.submit(session, body)
    if schedule:
        tasks.add_task(service.run_agents, detail.id)
    return detail


@router.post("/classify", response_model=ClassifyResponse, tags=["emails"])
async def classify(body: EmailSubmission, service: Service) -> ClassifyResponse:
    return await service.classify_only(body)


@router.get("/emails", response_model=Page[EmailSummary], tags=["emails"])
async def list_emails(
    session: Session,
    label: Label | None = None,
    risk_level: RiskLevel | None = None,
    likely_phishing: bool | None = None,
    status: EmailStatus | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    created_from: Annotated[datetime | None, Query(alias="from")] = None,
    created_to: Annotated[datetime | None, Query(alias="to")] = None,
    sort: repo.SortKey = "-created_at",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[EmailSummary]:
    filters = repo.ListFilters(
        label=label,
        risk_level=risk_level,
        likely_phishing=likely_phishing,
        status=status,
        q=q,
        created_from=created_from,
        created_to=created_to,
    )
    rows, total = await repo.list_emails(session, filters, sort, page, page_size)
    return Page[EmailSummary](
        items=[stats_service.summary(r) for r in rows], page=page, page_size=page_size, total=total
    )


@router.get("/emails/{email_id}", response_model=EmailDetail, tags=["emails"])
async def get_email(email_id: uuid.UUID, service: Service, session: Session) -> EmailDetail:
    return await service.get_detail(session, email_id)


@router.post(
    "/emails/{email_id}/investigate", status_code=202, response_model=EmailDetail, tags=["emails"]
)
async def investigate(
    email_id: uuid.UUID, service: Service, session: Session, tasks: BackgroundTasks
) -> EmailDetail:
    detail = await service.request_investigation(session, email_id)
    tasks.add_task(service.run_agents, email_id)
    return detail


@router.post(
    "/emails/{email_id}/explain", status_code=202, response_model=EmailDetail, tags=["emails"]
)
async def explain(
    email_id: uuid.UUID, service: Service, session: Session, tasks: BackgroundTasks
) -> EmailDetail:
    detail = await service.request_explanation(session, email_id)
    tasks.add_task(service.run_explanation, email_id)
    return detail


@router.get("/stats", response_model=DashboardStats, tags=["dashboard"])
async def stats(session: Session) -> DashboardStats:
    return await stats_service.dashboard_stats(session)


@router.get("/models/current", response_model=ModelInfo, tags=["model"])
async def current_model(service: Service) -> ModelInfo:
    if service.predictor is None:
        raise ModelUnavailableError("The classification model is not loaded")
    return service.predictor.info()


@router.get("/metrics", response_model=MetricsReport, tags=["model"])
async def metrics(settings: Config, response: Response) -> MetricsReport:
    response.headers["Cache-Control"] = "no-cache"
    return metrics_service.load_metrics(settings.metrics_dir)
