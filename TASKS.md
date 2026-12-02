# Tasks — Four Parallel Workstreams

| Dev | Workstream | Owns |
|---|---|---|
| Dev 1 | ML / Data / Evaluation | `ml/`, `data/`, `artifacts/`, ML.md |
| Dev 2 | Agents / Orchestration | `agents/`, AGENTS.md |
| Dev 3 | Backend / API / DB / infra | `backend/`, workspace scaffold, CI, docker-compose, API.md |
| Dev 4 | Frontend / Dashboard | `frontend/`, DASHBOARD.md |

`contracts/` is co-owned (ownership per schema: ARCHITECTURE.md §4). Phase lengths are TBD (PRD OQ-5).
Each task: **ID · owner · depends on · acceptance criteria.** A task is done only when its tests pass.

---

## Phase 1 — Interfaces, mocks, baselines

| ID | Owner | Depends | Task | Acceptance criteria |
|---|---|---|---|---|
| X-0 | All | — | Kick-off: review PRD §7–§9; confirm or amend D-2…D-10; set the timeline | Decisions table updated with status *Accepted* or changed; OQ-5 answered |
| X-1 | All (Dev 3 scaffolds) | X-2 | Implement `contracts/` Pydantic models from ARCHITECTURE.md §4 | Package importable; round-trip JSON tests; each owner approved their schemas; ARCHITECTURE §4 replaced by links |
| X-2 | Dev 3 | — | `uv` workspace (4 members), ruff, mypy, pre-commit, `git init`, branch protection | `uv sync` works on a clean clone; lint passes on an empty project |
| X-3 | Dev 3 | X-2 | CI workflow: lint + types + tests per workstream | CI green on main; runs on every PR |
| ML-0 | Dev 1 | — | Download and inspect the dataset; write `ml/reports/dataset_report.md` | Binary label meaning and counts confirmed; counts per source × label; column availability, null and duplicate rates |
| ML-1 | Dev 1 | ML-0 | Cleaning, dedup, splits (`prepare_data`) | `data/splits/v1.json` committed; leakage tests pass; manifest with hashes |
| ML-2 | Dev 1 | X-1 | `extract_features()` → `EmailFeatures`; `MockPredictor` | Contract tests pass; **MockPredictor delivered in week 1** |
| ML-3 | Dev 1 | ML-1, ML-2 | LR+TF-IDF baseline end to end: train → artifact → `load_predictor` → `predict()` → validation metrics file | Real `model_comparison.json` with 1 run; `predict()` p95 measured |
| AG-1 | Dev 2 | X-1 | `route()`, `grounding.py`, `sanitize.py` with full unit tests | AGENTS.md §10 unit tests green |
| AG-2 | Dev 2 | AG-1 | `LLMClient` protocol, `FakeLLMClient`, `Orchestrator.run()` over the fake | All failure paths tested; `run()` never raises |
| AG-3 | Dev 2 | — | Draft `investigation@v1.md`, `explanation@v1.md`; write `agents/eval/ANNOTATION.md` | Reviewed by one other dev |
| BE-1 | Dev 3 | X-2 | docker-compose Postgres; SQLAlchemy models; first Alembic migration (ARCHITECTURE §6) | `alembic upgrade head` on an empty DB; downgrade works |
| BE-2 | Dev 3 | X-1, BE-1, ML-2, AG-2 | All endpoints from API.md wired to MockPredictor + FakeLLM; background agent task | API tests for every endpoint; OpenAPI snapshot committed and **shared with Dev 4** |
| BE-3 | Dev 3 | BE-2 | Middleware: request id, error format, auth, size limit, CORS, JSON logging | Tests for each error code in API.md §4 |
| FE-1 | Dev 4 | — | Vite/TS scaffold, router, layout, TanStack Query, MSW, hand-written types from ARCHITECTURE §4 | `npm run dev` shows the shell with MockBanner; lint and typecheck pass |
| FE-2 | Dev 4 | FE-1 | Skeletons of all four pages over mock fixtures, covering every state | Every status/null-section state renders; component tests |

**Gate G1 (end of Phase 1)**: ML-0 confirms the binary label (D-1); contracts v1 frozen (later changes go through a PR reviewed by every consumer); OpenAPI snapshot v1 published.

## Phase 2 — Real models, real LLM, real API

| ID | Owner | Depends | Task | Acceptance criteria |
|---|---|---|---|---|
| ML-4 | Dev 1 | ML-3 | Leakage controls: source probe, artefact stripping, cross-source evaluation (ML.md §2.3) | Probe results + cross-source gap reported in `ml/reports/leakage.md` |
| ML-5 | Dev 1 | ML-4 | MNB, RF; text / metadata / combined experiments; small grids on val_sel | `model_comparison.json` updated with all classical runs |
| ML-6 | Dev 1 | ML-4 | DistilBERT fine-tune (GPU) | Run added to the comparison; latency measured on CPU |
| ML-7 | Dev 1 | ML-5 | Training-size experiments (10–100 %, 3 seeds classical) | `training_size.json` |
| ML-8 | Dev 1 | ML-5, ML-6 | Calibrate, choose `T_legit`, select the served model by D-3; set `CURRENT` | `model_info.json` has the threshold; selection rationale written; Dev 2 agrees with the routing rate |
| ML-9 | Dev 1 | ML-5 | Feature analysis (coefficients, permutation importance, ablations) | `feature_analysis.json` + plots |
| AG-4 | Dev 2 | AG-2 | `GeminiLLMClient`: JSON-schema output + Pydantic re-validation, retries, timeouts, safety-block handling, cost | Live smoke test passes; tokens and cost recorded |
| AG-5 | Dev 2 | AG-4 | Injection fixtures + hardening (AGENTS.md §6) | All injection fixtures behave as specified |
| AG-6 | Dev 2 (all annotate) | ML-1, AG-3 | ~~Build the 200-email gold set (50 dev / 150 test); double-annotate 50~~ **Dropped (PRD D-20).** The 50-email `val_sel` selection is kept as the AG-7 eval sample | — |
| AG-7 | Dev 2 | AG-4 | Eval runner over the fixed 50-email `val_sel` sample with label-free metrics only (PRD D-20); iterate prompts on it | `agents/eval/RESULTS.md` has validation rows per prompt version |
| BE-4 | Dev 3 | BE-2, ML-3, AG-4 | Swap in the real predictor and orchestrator via settings; startup recovery of stuck emails | Integration tests pass with fixture artifacts; manual test with a real key |
| BE-5 | Dev 3 | BE-2 | `/stats`, `/metrics` (reads the real files), filters and search | Tests with seeded DB and fixture metrics files |
| BE-6 | Dev 3 | BE-4, ML-1 | `seed.py`: submit a sample of the test split for the demo | Seeds N emails; idempotent on `body_sha256` |
| FE-3 | Dev 4 | BE-2 (snapshot) | Generate `schema.d.ts` from OpenAPI; switch hooks to the real API; polling | Works against a local backend with `VITE_USE_MOCKS=false` |
| FE-4 | Dev 4 | FE-2, ML-3 | Evaluation page charts against real metrics file formats | Renders the real `model_comparison.json`; null-safe |

**Gate G2**: served model chosen (ML-8) → Dev 2 and Dev 3 pin the `model_version`. **Gate G3**: prompt versions frozen before any test-set agent evaluation.

## Phase 3 — Integration & evaluation

| ID | Owner | Depends | Task | Acceptance criteria |
|---|---|---|---|---|
| ML-10 | Dev 1 | ML-8 | Final test run + error analysis (ML.md §9) | `test_report.json`, `error_analysis.json`; test access logged once |
| AG-8 | Dev 2 | G3, AG-7 | Final label-free agent evaluation on a test-split sample (AGENTS.md §8.2, PRD D-20) | Results file + RESULTS.md row |
| X-4 | Dev 1 + Dev 2 | ML-10, AG-8 | System A/B/C evaluation incl. §6.2 experiment (TESTING.md §6) | Separate classification and quality tables; CI on any claimed gain |
| X-5 | All | AG-8 | ~~Rater study B vs C (TESTING.md §6.3)~~ **Dropped (PRD D-21)** | — |
| BE-7 | Dev 3 | BE-4 | Full docker-compose (db, backend, frontend) | `docker compose up` brings up a working demo from a clean clone + `.env` |
| FE-5 | Dev 4 | BE-7 | Playwright E2E: happy path + agent_failed path | Passes in CI against compose with mocks |

## Phase 4 — Hardening & demo

| ID | Owner | Task | Acceptance criteria |
|---|---|---|---|
| X-6 | All | Bug bash; each dev tests another workstream's features | Issues triaged; criticals fixed |
| X-7 | All | Update every doc to match reality; final report with limitations | No doc describes behaviour that doesn't exist |
| X-8 | All | Demo script + seeded demo DB; rehearsal | 10-minute demo runs end to end twice without intervention |

---

## Dependencies (critical path)

```
ML-0 ─▶ ML-1 ─▶ ML-3 ─▶ ML-4 ─▶ ML-5 ─▶ ML-8 ─▶ ML-10 ─┐
 X-2 ─▶ X-1 ─▶ ML-2 (MockPredictor) ─┐                   ├─▶ X-4 ─▶ X-7/X-8
             └▶ AG-1 ─▶ AG-2 ────────┼▶ BE-2 ─▶ BE-4      │
                         AG-4 ─▶ AG-7 ─▶ (G3) ─▶ AG-8 ────┘
 FE-1 ─▶ FE-2 (mocks; independent until BE-2's OpenAPI snapshot) ─▶ FE-3
```

Unblocking deliverables that should land early: **MockPredictor (ML-2)**, **FakeLLMClient (AG-2)**, **OpenAPI snapshot (BE-2)**, **first real metrics file (ML-3)**.

## Avoiding merge conflicts

- Work only inside your own directory. Shared files (`contracts/`, root `pyproject.toml`, `docker-compose.yml`, `.env.example`, `CLAUDE.md`, ARCHITECTURE.md, PRD.md) change only via a PR reviewed by the affected owners.
- One feature branch per task ID (`ml-3-lr-baseline`). Small PRs.
- DB schema changes: request them from Dev 3. Only Dev 3 writes Alembic migrations.
- New env vars: add them to `.env.example` in the same PR.

## Open items tracked here (see PRD §8–§10 for detail)

| Item | Resolved by |
|---|---|
| OQ-1 corpus leakage severity | ML-0 + ML-4 |
| A-1 binary label confirmed | ML-0 → G1 |
| OQ-3 LLM budget/model | X-0, revisited after AG-7 |
| OQ-4 mailbox ingestion | X-0 |
| OQ-5 timeline | X-0 |
| ~~OQ-6 raters~~ | moot (PRD D-21) |
| OQ-7 demo deployment target | Phase 3 start |
| `T_legit` miss-rate target (0.5 %) | ML-8 with Dev 2 |
