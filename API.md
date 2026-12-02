# API — Backend Endpoints (Dev 3)

Base URL: `/api/v1`. JSON only. Payload schemas reuse the contracts in ARCHITECTURE.md §4. Once the code
exists, FastAPI's `/openapi.json` is authoritative and the frontend generates its TS types from it
(`openapi-typescript`). This file covers behaviour, conventions and errors.

---

## 1. Conventions

- IDs are UUIDv4. Timestamps are ISO-8601 UTC.
- Lists are paginated: `?page=1&page_size=25` (max 100) → `{ items, page, page_size, total }`.
- Every response carries an `X-Request-ID` header (generated if the client doesn't send one).
- Auth: if `API_KEY` is set, every endpoint except `/health` requires `X-API-Key`. Otherwise it returns `401`.
- Route handlers stay thin: validate → call a service → map to a response. No prompts, no model code, no SQL in routes.

## 2. Response models (API-only)

```python
class EmailSummary(BaseModel):
    id: UUID
    sender: str | None
    subject: str
    status: EmailStatus
    label: Label | None
    confidence: float | None
    risk_level: RiskLevel | None
    likely_phishing: bool | None      # agent finding; null if not investigated
    created_at: datetime

class AgentSection[T](BaseModel):
    result: T | None
    meta: AgentRunMeta | None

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

class DashboardStats(BaseModel):
    total: int
    by_label: dict[Label, int]              # legitimate / spam (ML)
    likely_phishing_count: int              # spam emails the agent flagged as likely phishing (agent finding)
    by_risk: dict[RiskLevel, int]
    by_status: dict[EmailStatus, int]
    routed_to_agents_pct: float
    agent_failure_pct: float
    avg_ml_latency_ms: float
    avg_agent_latency_ms: float | None
    total_llm_cost_usd: float
    recent_suspicious: list[EmailSummary]   # latest 10 with label == spam or risk ∈ {medium, high}

class MetricsReport(BaseModel):              # read from artifacts/metrics/*.json; each section null if absent
    model_comparison: dict | None
    training_size: dict | None
    test_report: dict | None
    feature_analysis: dict | None
    error_analysis: dict | None
```

## 3. Endpoints

| Method & path | Purpose | Success |
|---|---|---|
| `GET /health` | Liveness + DB ping + model loaded + `model_version` | 200 |
| `POST /emails` | Submit: store, classify synchronously, route, schedule agents | **202** `EmailDetail` |
| `POST /classify` | Classify only. Stateless, nothing stored (demo/testing) | 200 `{classification, features, routing}` |
| `GET /emails` | List. Filters: `label`, `risk_level`, `likely_phishing`, `status`, `q` (subject/sender search), `from`, `to`; `sort=created_at\|-created_at\|confidence\|-confidence` | 200 `Page[EmailSummary]` |
| `GET /emails/{id}` | Full detail (frontend polls this while agents run) | 200 `EmailDetail` |
| `POST /emails/{id}/investigate` | Re-run both agents (`reason="manual"`), even if routing skipped them | 202 `EmailDetail` |
| `POST /emails/{id}/explain` | Re-run only the explanation on the latest successful investigation | 202 `EmailDetail` |
| `GET /stats` | Dashboard statistics | 200 `DashboardStats` |
| `GET /models/current` | Served model info | 200 `ModelInfo` |
| `GET /metrics` | Offline evaluation results | 200 `MetricsReport` |

Request body for `POST /emails` and `POST /classify`: `EmailInput`, plus an optional `content_type: "text"|"html"`
(HTML is converted to text server-side; the original HTML is not stored).

`POST /emails/{id}/investigate` returns `409` if agents are already running for that email.

## 4. Errors

```json
{ "error": { "code": "validation_error", "message": "body must not be empty",
             "details": [{"field": "body", "issue": "empty"}], "request_id": "..." } }
```

| HTTP | code | When |
|---|---|---|
| 400 | `bad_request` | Malformed JSON |
| 401 | `unauthorized` | Missing or wrong API key |
| 404 | `not_found` | Unknown email id |
| 409 | `conflict` | Agents already running |
| 413 | `payload_too_large` | Body > `MAX_EMAIL_BYTES` |
| 422 | `validation_error` | Schema validation failed |
| 503 | `model_unavailable` | Predictor failed to load |
| 500 | `internal_error` | Anything else. The message is generic; details go to the logs only |

Agent failures are **not** HTTP errors: they appear as `status: "agent_failed"` with `meta.error`.

## 5. Backend structure

```
backend/app/
  main.py            app factory, CORS, middleware (request id, size limit, auth), exception handlers
  settings.py        pydantic-settings
  api/routes/*.py    thin routers
  services/          analysis_service.py (submit/classify/rerun), stats_service.py, metrics_service.py
  db/                models.py (SQLAlchemy), session.py, repositories/*.py
  deps.py            DI: get_predictor(), get_orchestrator(), get_session()
backend/scripts/seed.py   submit N emails from a CSV (e.g. a test-split sample) for the demo
```

The predictor and orchestrator are created once at startup and injected through `Depends`. Tests override
them with `MockPredictor` / `FakeLLMClient`.

## 6. Logging

JSON logs with `request_id`, `email_id`, route, status code and latency. Never log email bodies or API keys.
Agent runs log the prompt_version, tokens, cost and latency.

## 7. Implementation notes (BE-2/BE-3/BE-5)

- Run with Docker (BE-7): `docker compose up --build` starts Postgres + the API on http://localhost:8000 (migrations run on start).
  Mocks are on by default until the real model/agents exist; set `USE_MOCK_PREDICTOR=false` / `USE_FAKE_LLM=false` in `.env` for real runs.
  The frontend service is added once `frontend/` has a Dockerfile.
- Run locally without Docker: `docker compose up -d db`, `cd backend && uv run alembic upgrade head`, then
  `USE_MOCK_PREDICTOR=true USE_FAKE_LLM=true uv run uvicorn app.main:app_factory --factory --reload`.
  `app_factory` loads the repo-root `.env` (searching upwards from the working directory) into the process
  environment, so `LLM_MODEL`, `GEMINI_API_KEY` etc. reach the agents package too; variables already set in the
  shell win (PRD D-23).
- `routed_to_agents_pct` and `agent_failure_pct` are percentages (0–100). `agent_failure_pct` = routed emails
  whose status is `agent_failed` / routed emails. `avg_agent_latency_ms` is the mean latency of a single agent
  run. Empty DB → percentages are `0.0`, `avg_agent_latency_ms` is `null`.
- `AgentSection.meta` is the **latest** run of that agent (any status, so failures show `meta.error`);
  `AgentSection.result` is the output of the latest **successful** run.
- `POST /emails/{id}/investigate` marks the latest classification's routing as `manual` / `run_agents=true`
  (the classification itself is not re-run). It returns `409` if agents are running or the email was never classified.
- `POST /emails/{id}/explain` returns `409` if there is no successful investigation to explain.
- `GET /metrics`: a file that is not valid JSON, or not a JSON object, is returned as `null` and logged.
- Bodies without `Content-Length` (chunked) are buffered up to `MAX_EMAIL_BYTES`, then rejected with `413`.
- Startup recovery re-runs agents for emails in `investigating`/`explaining` with `updated_at` older than
  `STUCK_AFTER_MINUTES` (default 10).
- **Pending request to Dev 2:** `Orchestrator.explain(prediction, investigation) -> AgentOutcome` (re-run only the
  explanation). Until AG-2 lands, `backend/app/stubs.py` provides temporary stand-ins for `MockPredictor` and the
  fake-LLM orchestrator; `deps.py` switches to the real packages automatically once they are importable.
