# Dashboard — React/TypeScript Frontend (Dev 4)

The frontend consumes **only** the HTTP API (API.md). It never imports ML or agent code and never touches the DB.

---

## 1. Stack (PRD D-7)

Vite + React 18 + TypeScript (strict) · React Router · TanStack Query (all server state) · Recharts ·
MSW (mock API) · Tailwind · Vitest + Testing Library · Playwright (E2E) · `openapi-typescript` for API types.

## 2. Structure

```
frontend/src/
  api/
    schema.d.ts        GENERATED from backend /openapi.json — do not edit by hand
    client.ts          fetch wrapper: base URL, X-API-Key, error → ApiError
    hooks.ts           useEmails(filters), useEmail(id) [polls while running], useStats(), useMetrics(), useModel()
  lib/                 pure, unit-tested logic: formatters, defang(url), highlightEvidence(body, evidence), filter↔query-string
  components/          presentational only (props in, JSX out): LabelBadge, RiskBadge, ConfidenceBar,
                       StatCard, ConfusionMatrix, MetricTable, EvidenceList, HighlightedBody, TacticChips,
                       EmptyState, ErrorState, MockBanner, StatusPill
  pages/               Overview, EmailReview, EmailInvestigation, ModelEvaluation, Submit (optional)
  mocks/               MSW handlers + fixtures typed against schema.d.ts
```

Rule: **no business logic in components.** Data fetching lives in `api/hooks.ts`, and transformations live in `lib/`.

## 3. Pages

### 3.1 Overview `/`
- StatCards: total analysed, legitimate, spam, "likely phishing" (with an "agent finding" tag, because it is not an ML label), % routed to agents, agent failures.
- Model card: served `model_version` plus headline test metrics (macro-F1, spam recall, FPR, FNR) from `/metrics.test_report`. If that is null, show "Final evaluation not yet run".
- Chart: label distribution (bar). Risk distribution (bar).
- Table: recent suspicious emails (`stats.recent_suspicious`) → link to the investigation page.

### 3.2 Email Review `/emails`
- Table: received time, sender, subject, label, confidence, risk, status.
- Filters: label (legitimate/spam), risk (multi), likely phishing (yes/no), status; a search box (`q`, debounced 300 ms); sorting; pagination.
- Filters are kept in the URL query string, so links can be shared and Back works.

### 3.3 Email Investigation `/emails/:id`
- Header: LabelBadge (legitimate/spam), ConfidenceBar, RiskBadge, a "Likely phishing" badge when the agent flags it, model_version, status.
- Explanation panel: headline, summary, key points (each links to its evidence), confidence statement.
- Evidence list: tactic, quote, location, rationale. Clicking an item scrolls to its highlight in the body.
- Email body: **plain text** with highlighted evidence quotes (`highlightEvidence`). Never `dangerouslySetInnerHTML`.
- Suspicious elements: URLs shown **defanged** (`hxxps://example[.]com`), never clickable. Sender analysis.
- ML panel: relevant_features with contribution bars.
- Agent meta (collapsible): prompt versions, latency, tokens, cost, attempts, grounding_rejected.
- Actions: "Re-run investigation" → `POST /emails/{id}/investigate`.
- States: `investigating`/`explaining` → skeleton + "Agents running…" while polling. `agent_failed` → ML result still shown, plus an error card with a retry button. Routed-out (high-confidence legitimate) → "No investigation needed: high-confidence legitimate", with an option to run anyway.

### 3.4 Model Evaluation `/evaluation`
- Model comparison table (from `model_comparison.json`): family, feature set, accuracy, macro-F1, per-class P/R/F1, ROC-AUC, spam recall at 1 % FPR, latency p95. Sortable. The served model is highlighted.
- Confusion matrix heatmap with a model selector, showing counts and row-normalised values.
- Training-size line chart: x = train fraction, y = macro-F1 or spam recall, one line per model, with ±std bands.
- FP/FN analysis: FPR/FNR bars per model, FNR by source corpus, plus the `error_analysis` table (category, true/pred, confidence, truncated text).
- Feature analysis: top features per class (horizontal bars).
- Each section shows "not yet available" when its section of `/metrics` is null.

## 4. Mocks (Phase 1 → Phase 2)

- `VITE_USE_MOCKS=true` starts MSW. Fixtures cover every status, every label, null metric sections, and an `agent_failed` email.
- Fixture types come from `schema.d.ts`. Until the backend is up, a hand-written `schema.d.ts` mirrors ARCHITECTURE.md §4. It is replaced by the generated file in Phase 2.
- In mock mode, a **MockBanner is always visible**. Mock metric fixtures carry `is_placeholder: true`, and the UI shows a "MOCK" badge on any chart fed by them. Mock numbers must never appear in screenshots used as results.

## 5. Shared UI states

Every data view handles: loading (skeleton), empty (`EmptyState` with guidance), error (`ErrorState` with request_id and a retry), and partial data (null sections).

## 6. Tests

- `lib/`: unit tests (defang, highlightEvidence including overlapping and repeated quotes, query-string round trip).
- Components: render tests for every status and null section.
- Pages: integration tests with MSW.
- E2E (Playwright, against the real backend with `MockPredictor` + `FakeLLMClient`): submit an email → see it in the list → open it → evidence and explanation are displayed.
