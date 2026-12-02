# Testing & System Evaluation

Two different things live here:
- **§1–§5 Software testing**: does the code work? Runs in CI.
- **§6 System evaluation**: how good is the system? Offline experiments that produce reported results.

---

## 1. General rules

- Write tests in the same PR as the code.
- Tests never call real LLMs or need real model artifacts: use `FakeLLMClient`, `MockPredictor`, and tiny fixture models.
- Tests never read the real test split.
- "Done" means the relevant suite passes locally (commands below) and in CI.

| Workstream | Command |
|---|---|
| contracts | `uv run pytest contracts/tests` |
| ML | `uv run pytest ml/tests` |
| Agents | `uv run pytest agents/tests` (live: `-m live`, opt-in) |
| Backend | `uv run pytest backend/tests` (needs Postgres via docker-compose, or testcontainers) |
| Frontend | `npm --prefix frontend test` · `npm --prefix frontend run e2e` |
| Lint/types | `uv run ruff check . && uv run mypy` · `npm --prefix frontend run lint typecheck` |

CI (GitHub Actions, TASKS X-3): lint, type check, and unit + integration tests per workstream, on every PR.

## 2. ML tests (`ml/tests`)

- **Leakage**: no `row_hash` appears in two splits; dedup is idempotent; the split file hash matches the manifest.
- **Determinism**: training a fixture model twice with the same seed gives identical predictions.
- **Metrics**: `metrics.py` checked against hand-computed confusion matrices (including the FPR/FNR definitions in ML.md §6).
- **Features**: URL/sender/lexicon extractors on crafted emails; returned substrings exist in the input.
- **Inference contract**: `predict()` returns a valid `MLPrediction`; probabilities sum to 1 (±1e-6); handles missing sender, date and subject, empty-ish bodies and huge bodies; `MockPredictor` honours the same contract.
- **Artifact smoke**: `load_predictor` on a tiny fixture artifact.

## 3. Agent tests (`agents/tests`)

See AGENTS.md §10: grounding unit tests, routing table, orchestrator failure paths with `FakeLLMClient`, prompt-injection fixtures, schema round-trip.

## 4. Backend tests (`backend/tests`)

- API tests through `httpx.AsyncClient` for every endpoint, covering the happy path and every error code in API.md §4.
- Status lifecycle: submit → `classified`/`investigating` → `completed`; failing FakeLLM → `agent_failed` with the ML result intact.
- Filters, search and pagination; stats aggregates on seeded rows.
- `/metrics` with present, missing and malformed files.
- Auth on/off, size limit, CORS headers.
- **Contract test**: snapshot the OpenAPI spec (`backend/tests/openapi.snapshot.json`). A diff fails CI until the snapshot is intentionally updated, which tells the frontend that the contract changed.
- Migrations: `alembic upgrade head` on an empty DB, then `downgrade -1`.

## 5. Frontend & E2E

See DASHBOARD.md §6. One Playwright happy path and one `agent_failed` path run against docker-compose with mocks.

---

## 6. System evaluation (cross-workstream, Phase 3)

Report **classification performance** and **investigation/explanation quality** in separate tables. Do not merge them into one score.

### 6.1 Systems

| System | What runs | What it can be measured on |
|---|---|---|
| A | ML classifier only | Classification metrics (ML.md §6), ML latency |
| B | ML + Investigation Agent (routed emails) | A's classification metrics (identical by construction, since agents don't change labels) + investigation quality + B's experiment in §6.2 + added latency and cost |
| C | ML + Investigation + Explanation | B + explanation relevance/usefulness + added latency and cost |

### 6.2 Does the investigation agent help classification? (experiment, not a claim)

On the routed emails in the **agent test set** (the AG-8 test-split sample; the true labels are the dataset labels, so no gold set is needed):
- Compare the ML label accuracy vs the `agent_assessment` accuracy on (a) all routed emails and (b) the low-confidence bucket only.
- Evaluate one simple combination rule chosen on the **dev** set beforehand (e.g. "if ML says legitimate with confidence < T and the agent says spam → spam"). Report the result on test with a confidence interval (bootstrap).
- Conclude only what the numbers support. If the gain is not significant, say so. A label override would only be added to the product after a team decision based on this result.

### 6.3 B vs C: dropped (PRD D-21)

No rater study. Whether the explanation adds value over the raw investigation is not measured.

### 6.4 Metrics summary

| Area | Metrics |
|---|---|
| Classification (A) | P/R/F1 per class, macro-F1, accuracy, ROC-AUC, 2×2 confusion matrix, FP/FN counts, FPR, FNR (overall and by source corpus), spam recall @1 % FPR, latency p50/p95 |
| Investigation (B) | grounding rate, evidence correctness, hallucination rate, injection robustness. Tactic P/R/F1, risk κ and `likely_phishing` P/R are not measured: there is no gold set (PRD D-20) |
| Explanation (C) | faithfulness (evidence-id and quote checks), length, failure rate. Relevance and usefulness are not measured (PRD D-21) |
| Operational | % routed, agent latency p50/p95, cost per routed email, projected cost per 1k emails, failure rate |

### 6.5 Reporting rules

- Every reported number links to its source file (`artifacts/metrics/*.json`, `agents/eval/results/*.json`) and the run config.
- Report the test-set numbers once per final candidate. Development numbers are labelled "validation".
- Report the known limitations: corpus leakage (ML.md §2.3), no human gold set so agent accuracy is not measured (PRD D-20), no rater study for explanations (PRD D-21).
