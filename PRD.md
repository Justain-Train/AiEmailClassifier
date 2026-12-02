# PRD — AI Email Spam & Phishing Detection System

Source of truth for the goal and required deliverables: `Project Proposal-1.pdf`.
This document turns that proposal into requirements. Where the proposal is silent, implementation
choices are listed as **Decisions (D-x)** with a status. Anything marked *Proposed* must be confirmed
by the team before Phase 1 ends.

---

## 1. Goal

Build a system that combines **supervised ML classification** with **LLM agents** to detect, classify
and explain unwanted email.

```
Email → preprocessing/features → ML classifier → label + calibrated confidence
      → routing → (suspicious/uncertain only) Investigation Agent → Explanation Agent
      → stored → React dashboard
```

- The **ML model classifies** (legitimate vs spam). Agents never produce or override the stored label.
- The **agents investigate and explain**. The ML model never writes natural-language explanations.
- **Labels (binary, D-1): `legitimate`, `spam`.** `spam` is the dataset's positive label and covers all
  unwanted email, *including phishing*. Phishing is **not** a separate ML class: the Investigation Agent
  looks for phishing / social-engineering tactics and reports `likely_phishing` as an investigation
  finding. That finding is never a label.

## 2. Users

| User | Needs |
|---|---|
| Security analyst (primary) | See what was flagged, why, how confident the system is, and what evidence supports it |
| Project evaluators / instructors | Model comparison, training-size study, feature analysis, FP/FN analysis, honest agent evaluation |
| Developers | Stable contracts between ML, agents, backend and frontend |

## 3. Scope

**In scope**
- Offline training and evaluation of several ML models on the Kaggle dataset.
- One served model behind a stable `predict()` interface.
- Investigation and Explanation agents with structured, validated output.
- FastAPI backend + PostgreSQL storage.
- React/TypeScript dashboard with four views (Overview, Email Review, Email Investigation, Model Evaluation).
- System-level evaluation comparing Systems A / B / C (see §6).

**Out of scope (v1)**
- Live mailbox integration (IMAP/Gmail/Outlook). Emails enter through the API or a seed script. *(See OQ-4: the proposal says agents "grab" emails.)*
- Attachments, image-based spam, multi-language support.
- Automatic deletion or quarantine of real mail.
- User accounts and roles beyond a single API key.
- Online learning or retraining from analyst feedback.

## 4. Functional requirements

### 4.1 Classification (owner: ML)
- **FR-ML-1** `predict(email) -> {label, confidence, probabilities, model_version, relevant_features}` (contract: ARCHITECTURE.md §4).
- **FR-ML-2** The confidence is a **calibrated** probability. Calibration is checked on validation data (reliability curve, Brier score).
- **FR-ML-3** At least four model families are trained and compared: LR+TF-IDF, MNB+TF-IDF, RF+structured features, a DistilBERT-class transformer.
- **FR-ML-4** Feature-set experiments: text-only, metadata-only, combined.
- **FR-ML-5** Training-size experiments at 10 / 25 / 50 / 75 / 100 % of the training split.
- **FR-ML-6** Feature analysis: identify which email characteristics are most predictive of spam (proposal deliverable 2). Phishing-specific indicators are covered by the agent evaluation (tactic detection), not by the ML feature analysis.
- **FR-ML-7** Evaluation: precision, recall and F1 (per class and macro), accuracy, confusion matrix, FPR, FNR, inference latency. Includes FP/FN error analysis (proposal deliverable 3).
- **FR-ML-8** The test set is used only for final reporting, never for selection or tuning.
- **FR-ML-9** Every model artifact records its version, data hash, split hash, config, git SHA and library versions.

### 4.2 Routing (owner: Agents)
- **FR-RT-1** An email goes to the agents unless it is a **high-confidence legitimate** prediction: `label == legitimate` and `P(legitimate) ≥ T_legit`.
- **FR-RT-2** `T_legit` is chosen on validation data, stored with the model artifact, and can be overridden by an env var.
- **FR-RT-3** The routing decision and its reason are stored for every email.
- **FR-RT-4** A global kill switch (`AGENTS_ENABLED=false`) stores ML results only.

### 4.3 Investigation Agent (owner: Agents)
- **FR-IA-1** Input: email, ML prediction, extracted features.
- **FR-IA-2** Output is schema-validated JSON: `risk_level`, `likely_phishing`, `tactics[]`, `evidence[]`, `suspicious_elements[]`, `agent_assessment`, `summary`.
- **FR-IA-3** Every evidence quote must appear verbatim in the email. This is checked in code, and ungrounded items are rejected (AGENTS.md §5).
- **FR-IA-4** The email content is treated as untrusted data. Prompt-injection attempts are neutralised and reported as a tactic.

### 4.4 Explanation Agent (owner: Agents)
- **FR-EA-1** Input: ML prediction + validated InvestigationResult. It does **not** receive the raw body, so it can only cite evidence that has already been validated.
- **FR-EA-2** Output: headline, summary of at most 120 words, key points linked to evidence IDs, confidence statement.
- **FR-EA-3** It must not state facts that are absent from its inputs. Quotes are checked against the evidence list.

### 4.5 Storage & API (owner: Backend)
- **FR-BE-1** Store email metadata, classification, confidence, model version, routing decision, risk level, investigation, explanation, evidence, agent metadata (prompt version, latency, tokens, cost) and timestamps.
- **FR-BE-2** Endpoints for: submission, classify-only, (re)investigate, (re)explain, list/filter/search, detail, dashboard stats, model info, model metrics, health (API.md).
- **FR-BE-3** ML runs synchronously at submission. Agents run in the background and the email status shows progress (D-5).
- **FR-BE-4** A failed agent never loses the ML result. The status becomes `agent_failed` and the error is stored.

### 4.6 Dashboard (owner: Frontend)
- **FR-FE-1** Overview: totals by label (legitimate / spam), count of spam emails the agents flagged as `likely_phishing` (labelled as an agent finding), model performance, FP/FN metrics, recent suspicious emails.
- **FR-FE-2** Email Review: browse, filter by label and risk, search, open detail.
- **FR-FE-3** Email Investigation: label, confidence, risk, suspicious elements, tactics, evidence (highlighted in the body), explanation, model version.
- **FR-FE-4** Model Evaluation: P/R/F1/accuracy, confusion matrix, model comparison, training-size curves, FP/FN analysis.
- **FR-FE-5** Email bodies are rendered as **plain text only**. Links are shown defanged and are not clickable.
- **FR-FE-6** Mock data is visibly labelled "MOCK" and is never presented as a project result.

### 4.7 Evaluation (owners: ML + Agents)
- **FR-EV-1** Classification metrics and investigation/explanation quality are reported **separately**.
- **FR-EV-2** Systems A / B / C are compared as defined in TESTING.md §6.
- **FR-EV-3** No claim that agents improve classification unless the experiment in TESTING.md §6.2 shows it.

## 5. Non-functional requirements

| ID | Requirement | Target (initial; confirm after baseline) |
|---|---|---|
| NFR-1 | ML inference latency, single email, CPU | p95 ≤ 100 ms for the served model |
| NFR-2 | Agent path end to end | p95 ≤ 60 s; timeouts handled |
| NFR-3 | LLM cost | Tracked per email; budget cap is OQ-3 |
| NFR-4 | Reproducibility | Same config + seed + data hash → same metrics (classical models: exact; transformer: within noise) |
| NFR-5 | Security | No secrets in code; env config; request-size limit; CORS allow-list; untrusted email content never executed or rendered as HTML |
| NFR-6 | Observability | Structured JSON logs with request_id; agent runs log tokens, latency, cost |
| NFR-7 | Simplicity | No message queues, Kubernetes or MLOps platforms in v1 |

## 6. Mapping to proposal deliverables

| Proposal deliverable | Where it is satisfied |
|---|---|
| 1. Model development: several algorithms, pick the most accurate, investigate training sizes | ML.md §5–§7, TASKS ML-3…ML-7 |
| 2. Feature analysis: most predictive characteristics | ML.md §8, TASKS ML-8 |
| 3a. Generalisation: P/R/F1, confusion matrices | ML.md §6, §9 |
| 3b. FP/FN analysis | ML.md §9.3, Dashboard Model Evaluation view |
| Pipeline step 2: Investigation agent | AGENTS.md §3 |
| Pipeline step 3: Explanation agent | AGENTS.md §4 |
| Pipeline step 4: Dashboard | DASHBOARD.md |

"Picking the most accurate model" is refined in D-3: spam recall at a fixed false-positive rate is weighted more heavily than plain accuracy. This needs team sign-off.

## 7. Decisions

| ID | Decision | Status |
|---|---|---|
| D-1 | **Binary labels `legitimate` / `spam`**, taken directly from the dataset's label (spam includes phishing). No class is derived from the source corpus. Phishing is an agent finding (`likely_phishing`), not an ML class. | **Accepted (2026-12-01)** |
| D-2 | Calibrated probabilities. Routing rule FR-RT-1, with `T_legit` tuned on validation. | Proposed |
| D-3 | Selection metric: **spam recall at legitimate-FPR ≤ 1 %** on validation. Tie-break: macro-F1. Constraint: NFR-1. | Proposed |
| D-4 | LLM provider: **Google Gemini** via the official `google-genai` Python SDK with JSON-schema structured output, for both agents. Model set by `LLM_MODEL` (exact model chosen under OQ-3). Provider code is isolated behind `LLMClient`, so switching later touches one class. | **Accepted (2026-12-01)** |
| D-5 | Submission is synchronous for ML; agents run as a FastAPI background task and the UI polls status. No Celery or Redis. | Proposed |
| D-6 | Shared typed contracts live in `contracts/` (Pydantic v2). FastAPI's OpenAPI spec generates the frontend TS types. Markdown docs link to them and do not duplicate field lists once the code exists. | Accepted |
| D-7 | Stack: Python 3.12, `uv` workspace, SQLAlchemy 2 + Alembic + psycopg 3, React + TS + Vite, TanStack Query, Recharts, MSW. | Proposed |
| D-8 | Model metrics shown in the dashboard come from versioned JSON files written by the ML pipeline (`artifacts/metrics/`), not computed by the backend. | Accepted |
| D-9 | Auth: a single optional API key (`X-API-Key`). | Proposed |
| D-10 | The Investigation Agent is a single structured LLM call over precomputed deterministic signals (URL/sender analysis done in code). A multi-step tool-using loop is a stretch goal, adopted only if evaluation shows it helps. | Proposed |
| D-11 | Grounding check details (AGENTS.md §5, AG-1). Quotes are matched against the **original** email fields, not the sanitized prompt text. Both sides are NFC-normalised, non-breaking spaces and other Unicode whitespace become plain spaces, and runs of whitespace collapse to one. Matching stays **case-sensitive**. A quote's claimed location must match where it is found. A `url` element is matched against the URL list extracted into `EmailFeatures`, not the raw body. | Proposed (Dev 2) |
| D-12 | Routing (AG-1): an `MLPrediction` without `probabilities["legitimate"]` is an error. The router does not assume a value. | Proposed (Dev 2) |
| D-13 | When grounding drops evidence or elements, the agent's `risk` and `likely_phishing` are kept as-is, and the dropped items are recorded in the grounding report. They are not recalculated, because the spec defines no recalculation rule. | Proposed (Dev 2) |
| D-14 | If the Explanation Agent fails or returns invalid output, the grounded `InvestigationResult` is still stored. `explanation` is `null`, and only the explanation's `AgentRunMeta` is marked `failed` / `invalid_output`. The explanation is never run when the investigation did not succeed. | Proposed (Dev 2) |
| D-15 | Risk rubric (AGENTS.md §3): any credential or payment request is `high`, with or without a link, because asking for the secret is itself the harvest. Spoofing is `high` only together with a link. Prompts `investigation@v1`/`@v2` and `agents/eval/ANNOTATION.md` use the same rule. | Proposed (Dev 2) |

## 8. Assumptions to validate

| ID | Assumption | How to validate | Owner |
|---|---|---|---|
| A-1 | The dataset's label is binary (legitimate = 0, spam/phishing = 1), with ~42.9k positive and ~39.6k legitimate emails as stated in the proposal. Our understanding is that it merges several corpora (CEAS_08, Enron, Ling, Nazario, Nigerian_Fraud, SpamAssassin). | ML-0 inspection report | Dev 1 |
| A-2 | Sender / receiver / date / URL fields exist for only some sources. The `urls` column may be a 0/1 flag rather than the URLs themselves. | ML-0 | Dev 1 |
| A-3 | After calibration, enough emails fall above `T_legit` that agent cost stays manageable. | Routing rate on validation | Dev 1 + Dev 2 |
| A-4 | Four hand-labelling volunteers can annotate ~200 emails for the agent gold set. | Plan in Phase 1 | Dev 2 |
| A-5 | A GPU (Colab or similar) is available for transformer fine-tuning. | Dev 1 confirms | Dev 1 |

## 9. Open questions

| ID | Question | Needed by | Blocks |
|---|---|---|---|
| OQ-1 | How strongly do corpus artefacts (era, formatting, Enron vocabulary) predict the label? Some corpora are mostly one class, so the model may learn "which corpus" rather than "is this spam". | End of Phase 1 | Trustworthiness of ML metrics (R-1) |
| OQ-2 | ~~Three-class labels / Nigerian_Fraud mapping~~ | — | Resolved by D-1 (binary) |
| OQ-3 | LLM budget for development and evaluation, and which Gemini model to use (a cheaper Flash-tier model vs a Pro-tier model). Decide by comparing quality on the agent dev set. Also confirm whether the free tier's data-use terms are acceptable (the dataset is public, but submitted demo emails may not be). | Phase 2 start | Agents |
| OQ-4 | Does "agents grab emails" (proposal) require a mailbox connector, or is API/seed submission acceptable? | Phase 1 | Scope |
| OQ-5 | Project timeline: how many weeks each phase lasts. | Now | TASKS |
| OQ-6 | Who are the human raters for explanation quality, and how many? | Phase 2 | TESTING §6 |
| OQ-7 | Deployment target for the demo: a laptop with docker-compose, or a hosted service? | Phase 3 | Deployment |

## 10. Risks

| ID | Risk | Impact | Mitigation |
|---|---|---|---|
| R-1 | **Corpus leakage**: the label is correlated with the source corpus (e.g. phishing-only corpora), so the model may learn corpus artefacts (era, formatting, Enron vocabulary). Reported metrics would be inflated. | High | Source-probe test, artefact stripping, cross-source evaluation, honest limitations section (ML.md §2.3) |
| R-2 | Metadata is missing for some sources, and its *missingness* reveals the source | High | No missingness features; metadata-only experiments run on the subset that has metadata (ML.md §4.3) |
| R-3 | Dates reveal the corpus era | Medium | Date features excluded from models |
| R-4 | Near-duplicates across splits inflate scores | Medium | Dedup on normalised text before splitting; split-overlap test |
| R-5 | LLM hallucinated evidence | High | Substring grounding check, retry, drop and count (AGENTS.md §5) |
| R-6 | Prompt injection inside an email | Medium | Delimited untrusted input, no side-effecting tools, injection test fixtures |
| R-7 | LLM cost or latency is too high | Medium | Routing, model choice (`LLM_MODEL`), cost tracking, kill switch |
| R-8 | Agent quality cannot be measured without labels | High | Gold set (AGENTS.md §8) scheduled as an explicit task |
| R-9 | Contract drift between workstreams | Medium | `contracts/` package, OpenAPI-generated TS types, contract tests |
| R-10 | Transformer training is slow or unavailable | Low | Classical models are the baseline; transformer results are reported if feasible |
