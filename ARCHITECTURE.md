# Architecture

Read PRD.md first. This document defines component boundaries, **the canonical cross-service
contracts (§4)**, the data flow, the database schema and deployment.

> Once `contracts/` is implemented (TASKS X-1), the Pydantic models in `contracts/src/contracts/`
> become the source of truth. §4 then becomes a short index pointing to them. Do not maintain both.

---

## 1. Components

```
┌──────────────────────┐   HTTP/JSON (OpenAPI)   ┌───────────────────────────────────────────┐
│ frontend/ (Dev 4)    │ ──────────────────────▶ │ backend/ (Dev 3) FastAPI                   │
│ React + TS + Vite    │                         │  routes → services → repositories          │
└──────────────────────┘                         │      │                │                    │
                                                 │      ▼                ▼                    │
                                                 │  ml.inference     agents.orchestrator      │
                                                 │  (Dev 1, in-proc) (Dev 2, in-proc)         │
                                                 │      │                │  ──▶ Gemini API    │
                                                 │      ▼                ▼                    │
                                                 │        PostgreSQL (SQLAlchemy)             │
                                                 └───────────────────────────────────────────┘
                     artifacts/models/<version>/  ← written offline by ml/ training scripts
                     artifacts/metrics/*.json     ← written offline, served read-only by backend
```

- ML and agents are **Python libraries imported by the backend**, not separate services. This is the simplest option for a 4-person project. The boundary is enforced by interfaces (§3), not by the network.
- `ml` and `agents` never touch the database or HTTP. `backend` never contains prompts or model code.
- `frontend` talks only to the HTTP API.

## 2. Repository layout and ownership

```
contracts/      shared Pydantic schemas             — co-owned; see §4 ownership column
ml/             data, features, training, eval      — Dev 1
  src/ml/{data,features,models,inference}/
  configs/ scripts/ tests/ notebooks/
agents/         prompts, schemas use, orchestration — Dev 2
  src/agents/  prompts/  eval/gold/  tests/
backend/        FastAPI, DB, services               — Dev 3
  app/  alembic/  scripts/  tests/
frontend/       React dashboard                     — Dev 4
data/           raw/processed (gitignored), splits/ (committed)  — Dev 1
artifacts/      models/ (gitignored), metrics/ (committed)       — Dev 1
*.md            docs — each doc's owner listed in CLAUDE.md
```

Python packaging: a `uv` workspace with members `contracts`, `ml`, `agents`, `backend`. Each member has
its own `pyproject.toml`, so dependency changes don't conflict (PRD D-7).
Dependency direction: `backend → {agents, ml} → contracts`. `agents` does **not** import `ml`.

## 3. Module interfaces (in-process)

```python
# ml/src/ml/inference/__init__.py  (Dev 1)
class Predictor(Protocol):
    def predict(self, email: EmailInput) -> MLPrediction: ...
    def extract_features(self, email: EmailInput) -> EmailFeatures: ...
    def info(self) -> ModelInfo: ...

def load_predictor(model_dir: str) -> Predictor: ...
class MockPredictor(Predictor): ...   # deterministic keyword rules; used until a real model exists

# agents/src/agents/orchestrator.py  (Dev 2)
class Orchestrator:
    def __init__(self, llm: LLMClient, config: AgentConfig): ...
    def route(self, prediction: MLPrediction) -> RoutingDecision: ...          # pure, no I/O
    def run(self, email: EmailInput, prediction: MLPrediction,
            features: EmailFeatures) -> AgentOutcome: ...                      # never raises; failures are in the outcome
    def explain(self, prediction: MLPrediction, investigation: InvestigationResult,
                email: EmailInput | None = None) -> AgentOutcome: ...          # never raises; re-runs only the Explanation Agent; email adds sender/subject

class LLMClient(Protocol): ...        # GeminiLLMClient, FakeLLMClient
```

Both mocks (`MockPredictor`, `FakeLLMClient`) exist from Phase 1, so the backend and its tests never
wait on real models or API keys.

## 4. Canonical contracts

Pseudocode for Pydantic v2 models. Enums are lowercase strings. Owners approve changes to their schemas.
**Any change to a contract needs a PR reviewed by every consumer.**

| Schema | Owner | Consumers |
|---|---|---|
| EmailInput | Dev 3 | ML, Agents, Frontend (via API) |
| EmailFeatures, MLPrediction, ModelInfo, metrics files (§4.5) | Dev 1 | Backend, Agents, Frontend |
| RoutingDecision, InvestigationResult, ExplanationResult, AgentOutcome | Dev 2 | Backend, Frontend |

### 4.1 Email

```python
class EmailInput(BaseModel):
    sender: str | None            # raw "From" value, may include display name
    receiver: str | None
    subject: str = ""
    body: str                     # plain text; HTML is converted to text by the backend before this point
    date: datetime | None
    # max sizes enforced in API layer (body ≤ MAX_EMAIL_BYTES)
```

### 4.2 ML

```python
Label = Literal["legitimate", "spam"]   # binary, PRD D-1; "spam" includes phishing

class UrlInfo(BaseModel):
    url: str                      # as found in body (exact substring)
    domain: str
    is_ip_host: bool
    is_shortener: bool
    has_at_symbol: bool
    num_subdomains: int
    tld: str

class EmailFeatures(BaseModel):   # deterministic, computed by ml.features — also given to agents
    urls: list[UrlInfo]
    sender_domain: str | None
    sender_display_name: str | None
    display_name_domain_mismatch: bool | None
    is_freemail_sender: bool | None
    num_urls: int
    body_length: int
    uppercase_ratio: float
    exclamation_count: int
    urgency_terms: list[str]      # lexicon matches found in text (exact substrings)
    credential_terms: list[str]
    money_terms: list[str]
    has_html: bool

class RelevantFeature(BaseModel):
    name: str                     # e.g. "token:verify", "num_urls", "is_ip_host"
    value: str | float | bool
    contribution: float | None    # signed weight toward predicted label; None if model can't attribute
    source: Literal["text", "url", "sender", "structure"]

class MLPrediction(BaseModel):
    label: Label
    confidence: float             # calibrated P(label)
    probabilities: dict[Label, float]
    model_version: str            # e.g. "lr-tfidf-combined-20270115-a1b2c3d"
    relevant_features: list[RelevantFeature]   # top-k, k≤10
    latency_ms: float

class ModelInfo(BaseModel):
    model_version: str
    family: str                   # "logreg" | "mnb" | "random_forest" | "distilbert"
    feature_set: str              # "text" | "metadata" | "combined"
    labels: list[Label]
    trained_at: datetime
    git_sha: str
    data_sha256: str
    split_sha256: str
    routing_legit_threshold: float
```

### 4.3 Agents

```python
RiskLevel = Literal["low", "medium", "high"]
Tactic = Literal[
  "urgency", "authority_impersonation", "brand_impersonation", "credential_request",
  "payment_request", "suspicious_link", "sender_spoofing", "reward_lure", "threat_or_fear",
  "generic_greeting", "attachment_lure", "prompt_injection_attempt", "other"]
Location = Literal["subject", "body", "sender", "url"]

class RoutingDecision(BaseModel):
    run_agents: bool
    reason: Literal["high_confidence_legitimate", "suspicious_label", "low_confidence",
                    "agents_disabled", "manual"]
    threshold: float

class Evidence(BaseModel):
    id: str                       # "e1", "e2", ...
    tactic: Tactic
    quote: str                    # MUST be an exact substring of the email field at `location`
    location: Location
    rationale: str                # ≤ 40 words

class SuspiciousElement(BaseModel):
    type: Literal["url", "sender", "phrase"]
    value: str                    # url/sender must match EmailFeatures; phrase must be substring
    reason: str

class InvestigationResult(BaseModel):
    risk_level: RiskLevel
    likely_phishing: bool                 # agent finding: credential/payment harvesting or impersonation evidence present; NOT a label
    tactics: list[Tactic]                 # each must have ≥1 evidence item
    evidence: list[Evidence]
    suspicious_elements: list[SuspiciousElement]
    agent_assessment: Literal["legitimate", "spam", "uncertain"]  # second opinion; NEVER overrides label
    summary: str                          # ≤ 60 words

class KeyPoint(BaseModel):
    text: str
    evidence_ids: list[str]               # must reference InvestigationResult.evidence ids

class ExplanationResult(BaseModel):
    headline: str                         # ≤ 15 words
    summary: str                          # ≤ 120 words
    key_points: list[KeyPoint]            # 1–5
    confidence_statement: str             # restates ML confidence + risk level; no new numbers

class AgentRunMeta(BaseModel):
    agent: Literal["investigation", "explanation"]
    status: Literal["succeeded", "failed", "invalid_output"]
    prompt_version: str                   # e.g. "investigation@v3"
    llm_model: str
    attempts: int
    grounding_rejected: int               # items removed by grounding validation
    latency_ms: float
    input_tokens: int
    output_tokens: int
    cost_usd: float
    error: str | None

class AgentOutcome(BaseModel):
    investigation: InvestigationResult | None
    explanation: ExplanationResult | None
    runs: list[AgentRunMeta]
```

### 4.4 Email status lifecycle

```
received → classified ──(run_agents=false)──────────────────────▶ completed
                     └─(run_agents=true)→ investigating → explaining → completed
                                              └───────────┴─(error)──▶ agent_failed
```

### 4.5 Metrics files (`artifacts/metrics/`, committed, written only by ML scripts)

```jsonc
// model_comparison.json
{ "schema_version": 1, "generated_at": "...", "split": "validation", "data_sha256": "...",
  "is_placeholder": false,
  "runs": [ { "model_version": "...", "family": "logreg", "feature_set": "combined",
              "train_fraction": 1.0, "seed": 42,
              "metrics": { "accuracy": 0.0, "macro_f1": 0.0,
                           "per_class": { "spam": {"precision":0,"recall":0,"f1":0,"support":0}, "legitimate": {...} },
                           "confusion_matrix": { "labels": ["legitimate","spam"], "matrix": [[..],[..]] },
                           "roc_auc": 0.0, "pr_auc": 0.0,
                           "fpr_legitimate": 0.0, "fnr_spam": 0.0,
                           "spam_recall_at_fpr_1pct": 0.0,
                           "latency_ms_p50": 0.0, "latency_ms_p95": 0.0 } } ] }

// Optional per-run keys written by ML-5 (consumers must ignore unknown keys):
//   "eval_subset": "all" | "sender_present", "train_macro_f1": 0.0, "routing_legit_threshold": 0.0,
//   "held_out": { "summary": {...}, "sources": [ { "source": "...", "seen": {...}, "unseen": {...} } ] },
//   "selection": { "metric": "spam_recall_at_fpr_1pct", "params": {...}, "grid": [...] }
// leakage.json — ML-4 source probe + cross-source results (ml/reports/leakage.md); not served by the API
// training_size.json — same run objects, multiple train_fraction / seed values
// test_report.json  — final served model on test split; written once by ml.scripts.final_test (ML-10):
//   { model_version, split: "test", n, n_by_label, metrics: {<run metrics>, brier, fnr_by_source, latency_*},
//     validation: {<val_sel metrics>}, by_source: [...], routing: {...}, reliability: [...], served_path_check }
// error_analysis.json — { summary: { false_positive|false_negative: { count, by_source, by_category } },
//   category_method: "rules", items: [ { id, kind, source, true_label, pred_label, p_spam, confidence,
//   category, subject, text (≤500 chars) } ] }   (ML.md §9)
```

`is_placeholder: true` is allowed **only** in fixtures under `frontend/src/mocks/`. Committed files in
`artifacts/metrics/` must come from a real run.

## 5. Request flow: `POST /api/v1/emails`

1. Validate the request (size, fields) and convert HTML to text. Insert `emails` (status `received`).
2. `predictor.extract_features` + `predictor.predict` run synchronously. Insert `classifications` and set status `classified`.
3. `orchestrator.route(prediction)` → store the routing decision on the classification row.
4. Return `202` with the EmailDetail (status `classified`, or `investigating` if agents will run).
5. Background task: `orchestrator.run(...)` → insert one `agent_runs` row per agent run, update status → `completed` or `agent_failed`.
6. On startup, the backend re-queues emails stuck in `investigating`/`explaining` for more than 10 minutes (server-restart recovery).

The frontend polls `GET /emails/{id}` every 2 s while the status is `investigating`/`explaining`.

## 6. Database schema (PostgreSQL)

```sql
CREATE TYPE email_status AS ENUM ('received','classified','investigating','explaining','completed','agent_failed');

CREATE TABLE emails (
  id            UUID PRIMARY KEY,
  sender        TEXT,
  receiver      TEXT,
  subject       TEXT NOT NULL DEFAULT '',
  body          TEXT NOT NULL,
  body_sha256   CHAR(64) NOT NULL,
  email_date    TIMESTAMPTZ,
  origin        TEXT NOT NULL CHECK (origin IN ('api','seed')),
  status        email_status NOT NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON emails (status);
CREATE INDEX ON emails (created_at DESC);

CREATE TABLE classifications (
  id                 UUID PRIMARY KEY,
  email_id           UUID NOT NULL REFERENCES emails(id) ON DELETE CASCADE,
  label              TEXT NOT NULL,
  confidence         REAL NOT NULL,
  probabilities      JSONB NOT NULL,
  model_version      TEXT NOT NULL,
  relevant_features  JSONB NOT NULL,
  features           JSONB NOT NULL,           -- EmailFeatures
  run_agents         BOOLEAN NOT NULL,
  routing_reason     TEXT NOT NULL,
  routing_threshold  REAL NOT NULL,
  latency_ms         REAL NOT NULL,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON classifications (email_id, created_at DESC);
CREATE INDEX ON classifications (label);

CREATE TABLE agent_runs (
  id                 UUID PRIMARY KEY,
  email_id           UUID NOT NULL REFERENCES emails(id) ON DELETE CASCADE,
  classification_id  UUID NOT NULL REFERENCES classifications(id) ON DELETE CASCADE,
  agent              TEXT NOT NULL CHECK (agent IN ('investigation','explanation')),
  status             TEXT NOT NULL,
  output             JSONB,                    -- InvestigationResult | ExplanationResult (incl. evidence)
  risk_level         TEXT,                     -- denormalised from output for filtering (investigation only)
  likely_phishing    BOOLEAN,                  -- denormalised from output (investigation only)
  prompt_version     TEXT NOT NULL,
  llm_model          TEXT NOT NULL,
  attempts           INT NOT NULL,
  grounding_rejected INT NOT NULL DEFAULT 0,
  latency_ms         REAL NOT NULL,
  input_tokens       INT NOT NULL DEFAULT 0,
  output_tokens      INT NOT NULL DEFAULT 0,
  cost_usd           NUMERIC(10,6) NOT NULL DEFAULT 0,
  error              TEXT,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON agent_runs (email_id, agent, created_at DESC);
CREATE INDEX ON agent_runs (risk_level);
```

- "Current" analysis for an email = latest classification + latest successful run per agent.
- Re-running keeps history (append-only), which is useful for comparing prompt versions.
- Search: `ILIKE` on subject/sender in v1. Add `pg_trgm` only if it is too slow.
- Migrations: Alembic, owned by Dev 3. Other workstreams request schema changes through a PR to Dev 3.

## 7. Configuration

All configuration comes from environment variables (see `.env.example`), loaded via `pydantic-settings` in
each package. No secrets in code, config files or tests.

`.env` is loaded **once, by the server entry point** (`app.main:app_factory` → `app.settings.load_env_file`): it
finds the nearest `.env` from the working directory upwards and copies it into `os.environ` without overriding
variables that are already set. That way `agents.config` and the google-genai SDK (`GEMINI_API_KEY`) see the same
values as the backend. Library packages (`agents`, `ml`, `contracts`) never read `.env` themselves. In Docker,
compose injects the variables and no `.env` is read in the container (PRD D-23). Relative `MODEL_DIR` / `METRICS_DIR`
are resolved against the repo root (`app.settings.REPO_ROOT`), never the working directory.

## 8. Security

- Email content is untrusted everywhere: in prompts (AGENTS.md §6), in the UI (rendered as text, links defanged), and in logs (bodies are not logged; log email_id only).
- Request body cap (`MAX_EMAIL_BYTES`), CORS allow-list, optional API key.
- LLM calls have no side-effecting tools.

## 9. Deployment (v1)

`docker-compose.yml` (TASKS BE-1) runs `postgres:16`, `backend` (uvicorn) and `frontend` (Vite dev server, or
static build served by nginx). Model artifacts are mounted read-only from `artifacts/models/`. The demo
target is a single machine (PRD OQ-7). No queue, cache or orchestration platform.

## 10. Failure handling

| Failure | Behaviour |
|---|---|
| Model artifact missing at startup | Backend refuses to start unless `USE_MOCK_PREDICTOR=true` |
| ML exception on one email | 500 with `request_id`; email row kept with status `received` |
| LLM timeout / 5xx / 429 | SDK retries (`LLM_MAX_RETRIES`), then `agent_failed` |
| LLM output fails schema | 1 corrective retry, then `invalid_output` → `agent_failed` |
| Grounding failures | Bad items dropped and counted; if every evidence item is dropped → `invalid_output` |
| Metrics file absent | `/metrics` returns that section as `null`; UI shows "not yet available" |
