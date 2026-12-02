"""Final test of the served model (ML.md §7.4, §9; TASKS ML-10). The only reader of the test split.

    uv run python -m ml.scripts.final_test                 # the model CURRENT points at
    uv run python -m ml.scripts.final_test --model <version>

Writes ``artifacts/metrics/test_report.json`` and ``artifacts/metrics/error_analysis.json`` and
appends one line to ``artifacts/metrics/test_access_log.jsonl`` *before* the split is read.

The test split is read once per final candidate (ML.md §1). If the log already has a run for this
model, the script refuses unless ``--rerun-reason`` explains why (the reason is logged).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import yaml

from contracts import EmailInput
from ml.data.splits import load_split
from ml.eval.final import build_error_analysis, build_test_report
from ml.features.text import TfidfConfig
from ml.inference import load_predictor
from ml.models.featurize import make_inputs
from ml.models.train import (
    METRICS_DIR,
    MODELS_DIR,
    PROCESSED_PATH,
    SPLIT_FILE,
    SPLIT_MANIFEST,
    eval_rows,
    git_sha,
    measure_latency,
)

log = logging.getLogger("ml.final_test")

TEST_ACCESS_LOG = METRICS_DIR / "test_access_log.jsonl"
SCRIPT = "ml.scripts.final_test"
SEED = 42
SERVED_PATH_N = 200
COLUMNS = ["row_hash", "source", "label", "subject_clean", "body_clean", "sender"]


def resolve_model(models_dir: Path, version: str | None) -> Path:
    d = models_dir / (version or "CURRENT")
    if not (d / "model_info.json").is_file():
        raise FileNotFoundError(f"{d} is not a model artifact (no model_info.json)")
    return d.resolve()


def previous_runs(log_path: Path, version: str) -> list[dict[str, Any]]:
    if not log_path.is_file():
        return []
    entries = [json.loads(line) for line in log_path.read_text().splitlines() if line.strip()]
    return [e for e in entries if e.get("script") == SCRIPT and e.get("model_version") == version]


def log_access(log_path: Path, entry: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def batch_scorer(model_dir: Path) -> tuple[Callable[[pd.DataFrame], np.ndarray], str]:
    """P(spam) for a frame, through the same featurizer + calibrator as training's ``evaluate``."""
    cfg = yaml.safe_load((model_dir / "config.yaml").read_text())
    feature_set: str = cfg["feature_set"]
    tfidf = TfidfConfig(**cfg["tfidf"])
    featurizer = joblib.load(model_dir / "featurizer.joblib")
    calibrator = joblib.load(model_dir / "calibrator.joblib")

    def score(df: pd.DataFrame) -> np.ndarray:
        x = featurizer.transform(make_inputs(df, feature_set, tfidf))
        return np.asarray(calibrator.predict_proba(x)[:, 1])

    return score, feature_set


def served_path_check(model_dir: Path, df: pd.DataFrame, p_batch: np.ndarray) -> dict[str, Any]:
    """Compare batch scores with ``load_predictor().predict()`` (what the backend serves)."""
    predictor = load_predictor(model_dir)
    rows = df.head(SERVED_PATH_N)
    p_served = np.array(
        [
            predictor.predict(
                EmailInput(subject=s, body=b, sender=snd if isinstance(snd, str) else None)
            ).probabilities["spam"]
            for s, b, snd in zip(
                rows["subject_clean"], rows["body_clean"], rows["sender"], strict=True
            )
        ]
    )
    diff = np.abs(p_served - p_batch[: len(rows)])
    same_label = (p_served >= 0.5) == (p_batch[: len(rows)] >= 0.5)
    return {
        "n": len(rows),
        "max_abs_diff_p_spam": float(diff.max()) if len(rows) else None,
        "label_agreement": float(same_label.mean()) if len(rows) else None,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--model", help="model_version under artifacts/models (default: CURRENT)")
    ap.add_argument("--rerun-reason", help="required if this model was already tested; logged")
    ap.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    ap.add_argument("--metrics-dir", type=Path, default=METRICS_DIR)
    ap.add_argument("--processed", type=Path, default=PROCESSED_PATH)
    ap.add_argument("--split-file", type=Path, default=SPLIT_FILE)
    ap.add_argument("--split-manifest", type=Path, default=SPLIT_MANIFEST)
    ap.add_argument("--access-log", type=Path, default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    access_log: Path = args.access_log or args.metrics_dir / "test_access_log.jsonl"

    model_dir = resolve_model(args.models_dir, args.model)
    info = json.loads((model_dir / "model_info.json").read_text())
    version: str = info["model_version"]
    manifest = json.loads(args.split_manifest.read_text())
    if info.get("split_sha256") != manifest["split_sha256"]:
        print(f"{version} was trained on a different split file; refusing.", file=sys.stderr)
        return 2
    earlier = previous_runs(access_log, version)
    if earlier and not args.rerun_reason:
        print(
            f"{version} was already tested ({len(earlier)} run(s) in {access_log}). The test split "
            "is read once per final candidate; pass --rerun-reason '...' to run it again.",
            file=sys.stderr,
        )
        return 1

    sha = git_sha()
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    provenance = {
        "generated_at": now,
        "git_sha": sha,
        "split_sha256": manifest["split_sha256"],
        "data_sha256": manifest["data_sha256"],
    }
    log_access(
        access_log,
        {
            "timestamp": now,
            "script": SCRIPT,
            "purpose": "final test of the served model (ML-10)",
            "split": "test",
            "model_version": version,
            "run": len(earlier) + 1,
            "rerun_reason": args.rerun_reason,
            "split_sha256": manifest["split_sha256"],
            "git_sha": sha,
        },
    )

    log.info("reading the test split (logged in %s)", access_log)
    processed = pd.read_parquet(args.processed, columns=COLUMNS)
    score, feature_set = batch_scorer(model_dir)
    test = eval_rows(load_split(processed, args.split_file, "test", allow_test=True), feature_set)
    log.info("scoring %s on %d test emails", version, len(test))
    p_spam = score(test)

    metrics_val_path = model_dir / "metrics_val.json"
    metrics_val = json.loads(metrics_val_path.read_text()) if metrics_val_path.is_file() else None
    report = build_test_report(
        test,
        p_spam,
        model_info=info,
        metrics_val=metrics_val,
        latency=measure_latency(load_predictor(model_dir), test),
        served_path_check=served_path_check(model_dir, test, p_spam),
        provenance=provenance,
    )
    errors = build_error_analysis(
        test, p_spam, model_version=version, provenance=provenance, seed=SEED
    )
    args.metrics_dir.mkdir(parents=True, exist_ok=True)
    (args.metrics_dir / "test_report.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.metrics_dir / "error_analysis.json").write_text(json.dumps(errors, indent=2) + "\n")

    m = report["metrics"]
    spam = m["per_class"]["spam"]
    log.info(
        "test: macro-F1 %.4f | spam P %.4f R %.4f | FPR %.4f FNR %.4f | recall@FPR≤1%% %.4f | "
        "routed %.1f%% | spam skipping agents %.2f%%",
        m["macro_f1"], spam["precision"], spam["recall"], m["fpr_legitimate"], m["fnr_spam"],
        m["spam_recall_at_fpr_1pct"], 100 * report["routing"]["routed_share"],
        100 * report["routing"]["spam_skip_rate"],
    )  # fmt: skip
    log.info(
        "errors: %d FP, %d FN; served-path max |Δp| %.2e",
        errors["summary"]["false_positive"]["count"],
        errors["summary"]["false_negative"]["count"],
        report["served_path_check"]["max_abs_diff_p_spam"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
