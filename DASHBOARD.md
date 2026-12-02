# Dashboard — React/TypeScript Frontend (Dev 4)

The frontend consumes **only** the HTTP API (API.md). It never imports ML or agent code and never touches the DB.

---

## 1. Stack (PRD D-7)

Vite 8 + React 19 + TypeScript 5.9 (strict) · React Router 7 · TanStack Query 5 (all server state) · MSW 3 (mock API) ·
Tailwind 4 · Vitest + Testing Library · Playwright (E2E) · `openapi-typescript` for API types. React 19 is required by
affectUI. Recharts is installed but not used yet: the overview charts are small custom components (DotMatrix,
MiniBars, Distribution), so the Evaluation charts can still use it.
`noUncheckedIndexedAccess` is off, because the unmodified affectUI files do not compile with it.

**UI components: [affectUI](https://affectui.com) (PRD D-19, accepted 2026-12-02).** affectUI is not an npm
package. Each component is a single `.tsx` file with its styles inside, added with the shadcn CLI or by copying the
file. Rules for using it here:
- Put the copied files in `frontend/src/components/ui/` and do not edit them. Our own components in `components/`
  (LabelBadge, RiskBadge, …) wrap them, so a library update means re-copying a file, not merging edits.
- **Use free (MIT) items only.** Using a Pro item needs a team decision and a purchased licence first.
  Record each copied item and its version or date in `frontend/src/components/ui/README.md`.
- Free items in use (checked 2026-12-02): Badge, Button, Card, Skeleton, Tooltip, Text Field, Spinner, Dialog, Select,
  Segmented Control, Empty State, Pagination. Data Table, Stat Card, Usage Meter, Toaster and Command Menu are **Pro**
  and are not used. The email table, StatCard and ConfidenceBar are our own components built on plain elements.
- Security rules still apply: email content is rendered as plain text. Before wrapping an affectUI component that
  receives email-derived text, check that it never uses `dangerouslySetInnerHTML` or renders markdown or HTML.
- Theming is done with affectUI's CSS variables, including dark mode. Tailwind stays for page layout. affectUI does
  not need Tailwind, so the two don't conflict.
- Install command: `npx shadcn@latest add https://www.affectui.com/r/<slug>.json` (registry configured in
  `frontend/components.json`). The look is themed in `src/index.css` through `--aui-*` tokens and the components' own
  `--ui-*` variables (flat cards, violet primary button), never by editing the copied files.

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
  pages/               Overview, Emails (review), EmailDetail (investigation), Evaluation, NotFound
  mocks/               MSW handlers + fixtures typed against schema.d.ts (invented data, example.* domains)
e2e/                   Playwright specs; screenshots go to e2e/screenshots/ (git-ignored, MOCK data)
```

Layout: a left sidebar (search, nav with live counts, ML-label counts, a "routed to agents" meter and the served
model) and a top bar (breadcrumb, Live/Offline pill from `/health`, "Updated Ns ago", a 24h/7d/30d range kept in the
URL as `?range=`). Data refreshes every 15 s; refreshes never animate. Only first paint uses a short entrance.

Rule: **no business logic in components.** Data fetching lives in `api/hooks.ts`, and transformations live in `lib/`.

## 3. Pages

### 3.1 Overview `/`
- StatCards: total analysed, legitimate, spam, "likely phishing" (with an "agent finding" tag, because it is not an ML label), % routed to agents, agent failures.
- Model card: served `model_version` plus headline test metrics (macro-F1, spam recall, FPR, FNR) from `/metrics.test_report`. If that is null, show "Final evaluation not yet run".
- Chart: label distribution (bar). Risk distribution (bar).
- Activity: a dot-column chart of emails per hour/6 h/day by ML label for the selected range. The API has no
  time-series endpoint, so it is built from the latest ≤ 100 emails of `GET /emails?from=…`, and the caption says so.
- Spam share: spam / classified, plus a grid of the 64 most recent emails coloured by outcome.
- Table: recent suspicious emails (`stats.recent_suspicious`) → link to the investigation page.
- A callout appears when any email is `agent_failed`, linking to the filtered list.

### 3.2 Email Review `/emails`
- Table: received time, sender, subject, label, confidence, risk, status.
- Filters: label (legitimate/spam), risk (single value, because the API takes one `risk_level`), likely phishing (yes/no), status, time range; a search box (`q`, debounced 300 ms); sorting by received time or confidence; pagination (20/50/100).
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
  *Implemented (FE-3):* `src/lib/comparison.ts` + `components/ComparisonTable.tsx`. Columns: spam P/R/F1, legitimate F1, macro-F1, ROC-AUC, spam recall at 1 % FPR, latency p95, and the ML-5 held-out columns (`held_out.pooled.unseen` macro-F1 and spam F1), which are the default sort. Each row shows its selection method (baseline / tuned on validation / tuned by dataset CV) and flags sender-only runs. Missing values show "—". Accuracy and legitimate P/R are left out for width; they remain in the JSON. Mock (`is_placeholder`) data falls back to the generic key/value view.
- Confusion matrix heatmap with a model selector, showing counts and row-normalised values.
- Training-size line chart: x = train fraction, y = macro-F1 or spam recall, one line per model, with ±std bands.
  *Implemented (ML-7):* `lib/analysis.ts` + `components/TrainingSizeChart.tsx` (Recharts). Metric switch (macro-F1,
  spam recall, recall @ 1 % FPR, train macro-F1), legend, hover tooltip, "show as table". Series colours are the
  dataviz reference palette's dark steps (validated on `--panel`), assigned by the model's order in the file.
- FP/FN analysis: FPR/FNR bars per model, FNR by source corpus, plus the `error_analysis` table (category, true/pred, confidence, truncated text).
  *Implemented (ML-10):* `src/lib/evaluation.ts` + `components/TestReport.tsx` (headline test metrics with the
  `val_sel` value and delta, confusion matrix with row shares, agent routing at `T_legit`, per-source table,
  reliability bars, a warning when the report's model differs from the served one) and
  `components/ErrorAnalysis.tsx` (FP/FN counts by category and source, a filterable list of sampled errors whose
  text expands as plain text). The Overview model card reads the same file via `headlineMetrics`.
- Feature analysis: top features per class (horizontal bars).
  *Implemented (ML-9):* `components/FeatureAnalysis.tsx`: LR top-20 weights toward spam / legitimate with a model
  switch (served text vs combined) and the combined model's structured weights; RF permutation-importance table
  with bars; ablation tables per model.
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
- E2E now (`npm run e2e`): Playwright against the Vite dev server with the MSW mock API on port 5174. Covers the overview, range toggle, list filters/search → investigation (highlights, defanged URLs, no links in the body), agent_failed → retry, and evaluation "not yet available". It saves screenshots for visual review.
- E2E later (Playwright, against the real backend with `MockPredictor` + `FakeLLMClient`): submit an email → see it in the list → open it → evidence and explanation are displayed. Not written yet, because there is no Submit page.

Run: `cd frontend && npm run typecheck && npm run lint && npm test && npm run e2e`.
