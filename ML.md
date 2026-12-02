# ML — Data, Features, Training, Evaluation (Dev 1)

Contracts produced here: `EmailFeatures`, `MLPrediction`, `ModelInfo`, metrics files (ARCHITECTURE.md §4).
Everything else in this workstream is internal and can change without coordination.

---

## 1. Principles

- The **test split is locked.** It is read only by `scripts/final_test.py`, run once per final candidate. Each run is logged in `artifacts/metrics/test_access_log.jsonl`. One exception (PRD D-17): `agents/eval/sample_gold.py --allow-test` selects the agent-test gold emails, and logs each run to the same file.
- Every number in a report or in the dashboard comes from a script run whose config, seed, data hash and git SHA are recorded. No hand-typed metrics.
- Simple first: get LR+TF-IDF end to end (including `predict()` and a metrics file) before anything else.

## 2. Dataset

Kaggle `naserabdullahalam/phishing-email-dataset`. Download it with the Kaggle CLI into `data/raw/` (gitignored).
Record the SHA-256 of every CSV in `data/raw/MANIFEST.json`.

### 2.1 Verification first (TASKS ML-0)

Our current understanding, which **must be checked** before anything is built on it:

- A combined file (`phishing_email.csv`, ~82.5k rows, `text_combined` + binary `label`). The proposal's counts (42,891 / 39,595) match this **binary** label.
- Per-source files: `CEAS_08`, `Enron`, `Ling`, `Nazario`, `Nigerian_Fraud`, `SpamAssasin`. Some have `sender, receiver, date, subject, body, urls, label`; Enron and Ling may only have `subject, body, label`.
- `urls` may be a 0/1 flag, not the URL list. URLs would then have to be extracted from the body.

ML-0 produces `ml/notebooks/00_inspection.ipynb` plus a short `ml/reports/dataset_report.md` covering: row counts per source × label,
column availability per source, null rates, duplicate rates (exact and normalised), length distributions,
and the per-source composition of each label.

**Verified (ML-0, `ml/reports/dataset_report.md`):** the combined file is the union of the six source files, and
its text is preprocessed (lowercased, no punctuation, no source column). **ML-1 therefore builds from the six
per-source files**, loaded with `ml.data.raw.load_all_sources`. Enron and Ling have only `subject, body, label`, and
`urls` is a 0/1 flag. Two URL caveats for §4.2: Enron/Ling URLs are tokenised (`http : / / www . x . com`), and
most Nazario bodies no longer contain the links their `urls` flag reports.

### 2.2 Label strategy (PRD D-1, accepted)

**Binary: `label=0 → legitimate`, `label=1 → spam`.** The label is used exactly as the dataset provides it. Phishing
emails (e.g. from Nazario / Nigerian_Fraud) are simply `spam` here. Detecting phishing *tactics* is the agents' job.

ML-0 still confirms the label meaning and counts. It records the per-source breakdown of the positive class
(needed for the leakage checks in §2.3) and in `error_analysis` (so we can see whether phishing-type spam is missed
more often than bulk spam).

### 2.3 Corpus-leakage controls (PRD R-1, R-2, R-3)

When a corpus is mostly one class, the classifier can separate the classes by corpus artefacts instead of content. Required controls:

1. **Source probe.** Train an LR to predict *source corpus* within a single class (e.g. spam: CEAS vs Enron vs SpamAssassin vs Nazario). Near-perfect accuracy means artefacts are present. Report it.
2. **Artefact stripping** in preprocessing: remove corpus-specific header remnants, signatures and tokens found by inspecting the probe's top features (e.g. Enron `ect`/`hou` tokens). Keep the stripping rules in `ml/src/ml/data/clean.py` with tests.
3. **No missingness features**, and **no date features** (the era identifies the corpus).
4. **Cross-source check.** Train with one source held out and evaluate on it (e.g. hold out SpamAssassin, or hold out the phishing-only corpora to see whether phishing-type spam is still caught). Report the gap.
5. Report the remaining risk in the final write-up as a limitation. Do not hide it.

## 3. Cleaning & splitting

- Normalise: unicode NFKC, strip HTML to text (keep the URLs from `href`), collapse whitespace, lowercase *only* for the TF-IDF input (agents get the original text).
- Drop rows with an empty body after cleaning. Fill missing subject with `""`. Leave missing sender/date as `None`.
- **Dedup before splitting**: exact duplicates on `sha256(normalised subject + body)`. Rows with conflicting labels for the same hash are dropped and counted.
- Split 70 / 15 / 15, stratified by `label × source`, seed 42. Split validation into `val_cal` (calibration) and `val_sel` (model/threshold selection), 50/50 stratified.
- Write `data/splits/v1.json` = `{row_hash: "train"|"val_cal"|"val_sel"|"test"}` and commit it. Everyone uses this file.

**Implementation (ML-1, `uv run python -m ml.scripts.prepare_data`):**
- Cleaning lives in `ml/src/ml/data/clean.py`; dedup and splitting live in `ml/src/ml/data/splits.py`.
- `row_hash` = SHA-256 of the cleaned subject + `\n` + cleaned body, **casefolded**. Emails that differ only in case or whitespace are therefore duplicates and cannot land in two splits. The stored text keeps its case.
- When the same email appears more than once, the first occurrence is kept (file order: CEAS_08, Enron, Ling, Nazario, Nigerian_Fraud, SpamAssasin).
- Within each label × source stratum, hashes are sorted and then shuffled with seed 42, so the split does not depend on input order.
- `data/processed/emails_v1.parquet` (gitignored) has one row per `row_hash`. It holds the original `subject`/`body` (for the agents and the gold set), `subject_clean`/`body_clean`, `source`, `label`, `sender`, `receiver`, `date` and `urls_flag`. It has no split column: read splits with `ml.data.splits.load_split()`, which raises on `"test"` unless `allow_test=True` (only `final_test` may pass that).
- `data/splits/v1.manifest.json` (committed) records:
  - `split_sha256` (→ `ModelInfo.split_sha256`)
  - `data_sha256`, a content hash of the sorted `(row_hash, source, label)` rows (→ `ModelInfo.data_sha256`)
  - the raw CSV hashes, seed, fractions, `cleaning_version`, the dedup report and the counts per split × source × label.
- The split is frozen: if the result would differ from the existing `v1.json`, the script stops unless `--force` is given. Any change to the cleaning that alters hashes needs a new split version, agreed by the team.
- No length cap is applied here. Long bodies (up to 4.6 M characters) are capped where they are used (vectoriser, DistilBERT `max_len`, prompt builder).

## 4. Features (`ml/src/ml/features/`)

### 4.1 Text
- TF-IDF word 1–2 grams on subject + body (`min_df=3`, `max_features=200k`, sublinear tf). Char 3–5 grams as one experiment.

### 4.2 Structured (also emitted as `EmailFeatures` for the agents)
- URL: count, IP-literal host, shortener, `@` in URL, subdomain count, TLD, URL length, http vs https.
- Sender (only where present): domain, freemail provider, display-name/domain mismatch, digits in local part.
- Structure: body length, uppercase ratio, `!` count, currency symbols, HTML present.
- Lexicons (`ml/src/ml/features/lexicons.py`, versioned): urgency, credential, money terms. Return the matched **exact substrings**, because the agents quote them.

### 4.3 Feature-set experiments
| Feature set | Contents | Note |
|---|---|---|
| text | TF-IDF only | all rows |
| metadata | structured only | **run on the subset where sender is present**, otherwise the result measures missingness |
| combined | TF-IDF ⊕ scaled structured | all rows; sender features masked to neutral where absent |

## 5. Models

| # | Model | Feature sets | Notes |
|---|---|---|---|
| 1 | Logistic Regression (`C` grid) | text, combined | expected served model; gives per-token attribution |
| 2 | Multinomial NB (`alpha` grid) | text | needs non-negative features |
| 3 | Random Forest (`n_estimators`, `max_depth` grid) | metadata, combined (with TF-IDF reduced by SVD 300) | |
| 4 | DistilBERT (`distilbert-base-uncased`, max_len 256, 2–3 epochs, lr 2e-5) | text | GPU; train on Colab if needed |

- Hyperparameters are tuned on `val_sel` (or 5-fold CV inside train for the classical models). Grids stay small (≤ 12 configs per model).
- Each experiment is one YAML in `ml/configs/` (e.g. `lr_text.yaml`). `python -m ml.scripts.train --config ...` → `artifacts/models/<model_version>/`.

## 6. Metrics (`ml/src/ml/eval/metrics.py`)

Positive class = `spam`. Per class and overall: precision, recall, F1, accuracy, macro-F1, 2×2 confusion matrix, ROC-AUC, PR-AUC, plus:
- **FPR** = legitimate emails predicted spam ÷ all legitimate. *(A false positive hides real mail.)*
- **FNR** = spam predicted legitimate ÷ all spam. *(A false negative lets unwanted mail through.)*
- **Spam recall at FPR ≤ 1 %**, the primary selection metric (PRD D-3). It is computed by thresholding P(spam) on `val_sel`.
- **FNR by source corpus**, so we can see whether phishing-type spam (Nazario / Nigerian_Fraud) is missed more often than bulk spam.
- Calibration: Brier score and a reliability curve, before and after calibration.
- Latency: p50/p95 single-email `predict()` on CPU (1,000 emails, after warm-up); batch throughput; artifact size.

## 7. Experiments

1. **Model comparison**: every row of §5 × its feature sets, at 100 % of train → `model_comparison.json`.
2. **Training size**: 10/25/50/75/100 % stratified subsamples of train. Classical models: 3 seeds each, report mean ± std. Transformer: 10/25/100 %, 1 seed (cost) → `training_size.json`.
3. **Calibration + routing threshold**: calibrate the selected model on `val_cal`. On `val_sel`, choose `T_legit` as the lowest threshold where at most 0.5 % of spam emails would skip the agents. Store it in the artifact. *(The 0.5 % target is proposed; confirm with Dev 2.)*
4. **Final test** (once): the selected model on test → `test_report.json` + `error_analysis.json`.

## 8. Feature analysis (proposal deliverable 2)

- LR: top 30 coefficients toward spam and toward legitimate (tokens and structured features).
- RF: permutation importance on `val_sel` (not impurity importance alone).
- Ablation: drop one feature group at a time (URL, sender, structure, lexicons) and report the Δ macro-F1 and Δ spam recall.
- Output: `artifacts/metrics/feature_analysis.json` + plots in `ml/reports/`.

## 9. Error analysis

1. Sample up to 50 FP (legitimate → spam) and 50 FN (spam → legitimate, recording the source corpus) from `val_sel` during development, and from test for the final report.
2. Annotate each with a category (e.g. "marketing newsletter", "short body", "link-only", "corpus artefact").
3. Write `error_analysis.json` with ids, true/pred labels, confidence and category. Bodies are truncated to 500 characters.

## 10. Artifacts & versioning

`model_version = {family}-{feature_set}-{YYYYMMDD}-{git_sha7}`

```
artifacts/models/<model_version>/
  model.joblib | hf_model/          vectorizer.joblib
  calibrator.joblib                 config.yaml
  model_info.json  (ModelInfo)      metrics_val.json
  data_manifest.json  (raw CSV hashes, split file hash, row counts)
  env.json  (python + library versions)
artifacts/models/CURRENT -> <model_version>   # symlink; the served model
```

## 11. Inference interface (contract)

`ml.inference.load_predictor(MODEL_DIR) -> Predictor` (ARCHITECTURE.md §3).
- `predict()` must accept an `EmailInput` with any optional field missing.
- `relevant_features`: for LR, the top-k tokens and structured features by `coef × value` toward the predicted class that are **present in this email**. For the transformer, structured features only, with `contribution=None`.
- `MockPredictor` (Phase 1): keyword rules, deterministic, `model_version="mock-0"`. Delivered in week 1 so that Dev 2 and Dev 3 are not blocked.

## 12. Commands (to be created)

```
uv run python -m ml.scripts.inspect_data          # ML-0: MANIFEST.json + dataset report
uv run python -m ml.scripts.prepare_data          # raw → processed + splits/v1.json
uv run python -m ml.scripts.train --config ml/configs/lr_text.yaml
uv run python -m ml.scripts.run_experiments --suite comparison|training_size
uv run python -m ml.scripts.export_metrics        # → artifacts/metrics/*.json
uv run python -m ml.scripts.final_test --model <version>   # test split; logged
uv run pytest ml/tests
```
