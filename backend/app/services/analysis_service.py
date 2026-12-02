"""Submit / classify / re-run (ARCHITECTURE.md §5). Agents never change the stored label."""

import hashlib
import logging
import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.concurrency import run_in_threadpool

from app.db import repositories as repo
from app.db.models import AgentRun, Classification, Email
from app.errors import ConflictError, ModelUnavailableError, NotFoundError
from app.html import html_to_text
from app.ports import Orchestrator, Predictor
from app.schemas import AgentSection, ClassifyResponse, EmailDetail, EmailSubmission
from contracts import (
    AgentOutcome,
    AgentRunMeta,
    EmailFeatures,
    EmailInput,
    ExplanationResult,
    InvestigationResult,
    MLPrediction,
    RelevantFeature,
    RoutingDecision,
)

log = logging.getLogger("app.analysis")


def to_email_input(sub: EmailSubmission) -> EmailInput:
    body = html_to_text(sub.body) if sub.content_type == "html" else sub.body
    subject = html_to_text(sub.subject) if sub.content_type == "html" else sub.subject
    return EmailInput(
        sender=sub.sender, receiver=sub.receiver, subject=subject, body=body, date=sub.date
    )


def _prediction(c: Classification) -> MLPrediction:
    return MLPrediction.model_validate(
        {
            "label": c.label,
            "confidence": c.confidence,
            "probabilities": c.probabilities,
            "model_version": c.model_version,
            "relevant_features": [RelevantFeature.model_validate(f) for f in c.relevant_features],
            "latency_ms": c.latency_ms,
        }
    )


def _routing(c: Classification) -> RoutingDecision:
    return RoutingDecision.model_validate(
        {"run_agents": c.run_agents, "reason": c.routing_reason, "threshold": c.routing_threshold}
    )


def _meta(run: AgentRun | None) -> AgentRunMeta | None:
    if run is None:
        return None
    return AgentRunMeta.model_validate(
        {
            "agent": run.agent,
            "status": run.status,
            "prompt_version": run.prompt_version,
            "llm_model": run.llm_model,
            "attempts": run.attempts,
            "grounding_rejected": run.grounding_rejected,
            "latency_ms": run.latency_ms,
            "input_tokens": run.input_tokens,
            "output_tokens": run.output_tokens,
            "cost_usd": float(run.cost_usd),
            "error": run.error,
        }
    )


def _email_input(e: Email) -> EmailInput:
    return EmailInput(
        sender=e.sender, receiver=e.receiver, subject=e.subject, body=e.body, date=e.email_date
    )


class AnalysisService:
    def __init__(
        self,
        predictor: Predictor | None,
        orchestrator: Orchestrator,
        sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        self.predictor = predictor
        self.orchestrator = orchestrator
        self.sessionmaker = sessionmaker

    def _require_predictor(self) -> Predictor:
        if self.predictor is None:
            raise ModelUnavailableError("The classification model is not loaded")
        return self.predictor

    async def _classify(self, email: EmailInput) -> tuple[MLPrediction, EmailFeatures]:
        predictor = self._require_predictor()
        features = await run_in_threadpool(predictor.extract_features, email)
        prediction = await run_in_threadpool(predictor.predict, email)
        return prediction, features

    # --- read -------------------------------------------------------------------------------

    async def get_detail(self, session: AsyncSession, email_id: uuid.UUID) -> EmailDetail:
        email = await repo.get_email(session, email_id)
        if email is None:
            raise NotFoundError(f"Email {email_id} not found")
        cls = await repo.latest_classification(session, email_id)
        inv_meta = await repo.latest_run(session, email_id, "investigation", succeeded_only=False)
        inv_ok = await repo.latest_run(session, email_id, "investigation", succeeded_only=True)
        exp_meta = await repo.latest_run(session, email_id, "explanation", succeeded_only=False)
        exp_ok = await repo.latest_run(session, email_id, "explanation", succeeded_only=True)
        return EmailDetail(
            id=email.id,
            email=_email_input(email),
            status=email.status,
            classification=_prediction(cls) if cls else None,
            routing=_routing(cls) if cls else None,
            features=EmailFeatures.model_validate(cls.features) if cls else None,
            investigation=AgentSection[InvestigationResult](
                result=InvestigationResult.model_validate(inv_ok.output)
                if inv_ok and inv_ok.output
                else None,
                meta=_meta(inv_meta),
            ),
            explanation=AgentSection[ExplanationResult](
                result=ExplanationResult.model_validate(exp_ok.output)
                if exp_ok and exp_ok.output
                else None,
                meta=_meta(exp_meta),
            ),
            created_at=email.created_at,
            updated_at=email.updated_at,
        )

    # --- write ------------------------------------------------------------------------------

    async def classify_only(self, sub: EmailSubmission) -> ClassifyResponse:
        email = to_email_input(sub)
        prediction, features = await self._classify(email)
        routing = self.orchestrator.route(prediction)
        return ClassifyResponse(classification=prediction, features=features, routing=routing)

    async def submit(
        self, session: AsyncSession, sub: EmailSubmission, origin: str = "api"
    ) -> tuple[EmailDetail, bool]:
        """Store, classify synchronously, route. Returns (detail, schedule_agents)."""
        self._require_predictor()
        email = to_email_input(sub)
        row = await repo.insert_email(
            session,
            sender=email.sender,
            receiver=email.receiver,
            subject=email.subject,
            body=email.body,
            body_sha256=hashlib.sha256(email.body.encode()).hexdigest(),
            email_date=email.date,
            origin=origin,
        )
        # Commit first: if ML fails, the email row stays with status "received" (ARCHITECTURE §10).
        await session.commit()
        log.info("email stored", extra={"email_id": str(row.id)})

        prediction, features = await self._classify(email)
        routing = self.orchestrator.route(prediction)
        await repo.insert_classification(session, row.id, prediction, features, routing)
        await repo.set_status(
            session, row.id, "investigating" if routing.run_agents else "completed"
        )
        await session.commit()
        return await self.get_detail(session, row.id), routing.run_agents

    async def request_investigation(
        self, session: AsyncSession, email_id: uuid.UUID
    ) -> EmailDetail:
        email = await repo.get_email(session, email_id)
        if email is None:
            raise NotFoundError(f"Email {email_id} not found")
        cls = await repo.latest_classification(session, email_id)
        if cls is None:
            raise ConflictError("Email has not been classified yet")
        if not await repo.claim_for_agents(session, email_id, "investigating"):
            raise ConflictError("Agents are already running for this email")
        await repo.set_manual_routing(session, cls.id)
        await session.commit()
        return await self.get_detail(session, email_id)

    async def request_explanation(self, session: AsyncSession, email_id: uuid.UUID) -> EmailDetail:
        email = await repo.get_email(session, email_id)
        if email is None:
            raise NotFoundError(f"Email {email_id} not found")
        inv = await repo.latest_run(session, email_id, "investigation", succeeded_only=True)
        if inv is None:
            raise ConflictError("No successful investigation to explain")
        if not await repo.claim_for_agents(session, email_id, "explaining"):
            raise ConflictError("Agents are already running for this email")
        await session.commit()
        return await self.get_detail(session, email_id)

    # --- background -------------------------------------------------------------------------

    async def _store_outcome(
        self,
        session: AsyncSession,
        email_id: uuid.UUID,
        classification_id: uuid.UUID,
        outcome: AgentOutcome,
    ) -> bool:
        outputs = {
            "investigation": outcome.investigation.model_dump(mode="json")
            if outcome.investigation
            else None,
            "explanation": outcome.explanation.model_dump(mode="json")
            if outcome.explanation
            else None,
        }
        for meta in outcome.runs:
            output = outputs[meta.agent] if meta.status == "succeeded" else None
            await repo.insert_agent_run(session, email_id, classification_id, meta, output)
            log.info(
                "agent run",
                extra={
                    "email_id": str(email_id),
                    "agent": meta.agent,
                    "agent_status": meta.status,
                    "prompt_version": meta.prompt_version,
                    "input_tokens": meta.input_tokens,
                    "output_tokens": meta.output_tokens,
                    "cost_usd": meta.cost_usd,
                    "latency_ms": meta.latency_ms,
                },
            )
        return bool(outcome.runs) and all(m.status == "succeeded" for m in outcome.runs)

    async def run_agents(self, email_id: uuid.UUID) -> None:
        """Background task: investigation + explanation. Never raises."""
        async with self.sessionmaker() as session:
            try:
                email = await repo.get_email(session, email_id)
                cls = await repo.latest_classification(session, email_id)
                if email is None or cls is None:
                    return
                outcome = await run_in_threadpool(
                    self.orchestrator.run,
                    _email_input(email),
                    _prediction(cls),
                    EmailFeatures.model_validate(cls.features),
                )
                ok = await self._store_outcome(session, email_id, cls.id, outcome)
                await repo.set_status(session, email_id, "completed" if ok else "agent_failed")
                await session.commit()
            except Exception:
                log.exception("agent task crashed", extra={"email_id": str(email_id)})
                await session.rollback()
                await repo.set_status(session, email_id, "agent_failed")
                await session.commit()

    async def run_explanation(self, email_id: uuid.UUID) -> None:
        """Background task: explanation only, on the latest successful investigation."""
        async with self.sessionmaker() as session:
            try:
                cls = await repo.latest_classification(session, email_id)
                inv = await repo.latest_run(session, email_id, "investigation", succeeded_only=True)
                if cls is None or inv is None or inv.output is None:
                    await repo.set_status(session, email_id, "agent_failed")
                    await session.commit()
                    return
                outcome = await run_in_threadpool(
                    self.orchestrator.explain,
                    _prediction(cls),
                    InvestigationResult.model_validate(inv.output),
                )
                ok = await self._store_outcome(session, email_id, cls.id, outcome)
                await repo.set_status(session, email_id, "completed" if ok else "agent_failed")
                await session.commit()
            except Exception:
                log.exception("explanation task crashed", extra={"email_id": str(email_id)})
                await session.rollback()
                await repo.set_status(session, email_id, "agent_failed")
                await session.commit()

    async def recover_stuck(self, older_than: timedelta) -> list[uuid.UUID]:
        """Startup recovery (ARCHITECTURE §5.6): re-run agents for emails stuck mid-run."""
        async with self.sessionmaker() as session:
            ids = await repo.stuck_email_ids(session, older_than)
            for email_id in ids:
                await repo.set_status(session, email_id, "investigating")
            await session.commit()
        for email_id in ids:
            log.warning("re-queuing stuck email", extra={"email_id": str(email_id)})
            await self.run_agents(email_id)
        return ids
