"""Train one model from a config and write its artifact (ML.md §5, §10; TASKS ML-3).

    uv run python -m ml.scripts.train --config ml/configs/lr_text.yaml [--set-current]

Writes ``artifacts/models/<model_version>/`` and adds/replaces the run in
``artifacts/metrics/model_comparison.json`` (validation = ``val_sel``). Never reads the test split.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ml.inference import load_predictor
from ml.models.train import (
    METRICS_DIR,
    MODELS_DIR,
    SPLIT_MANIFEST,
    TrainConfig,
    evaluate,
    git_sha,
    load_dev_splits,
    measure_latency,
    model_version,
    train,
    write_artifact,
)

log = logging.getLogger("ml.train")

RUN_METRIC_KEYS = (
    "accuracy", "macro_f1", "per_class", "confusion_matrix", "roc_auc", "pr_auc",
    "fpr_legitimate", "fnr_spam", "spam_recall_at_fpr_1pct", "latency_ms_p50", "latency_ms_p95",
)  # fmt: skip


def update_comparison(path: Path, run: dict[str, Any], data_sha256: str) -> None:
    """Add ``run`` to model_comparison.json (ARCHITECTURE §4.5), replacing a same-version run."""
    doc: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {"runs": []}
    if doc.get("data_sha256") not in (None, data_sha256):
        raise ValueError(f"{path} was built on different data; refusing to mix runs")
    runs = [r for r in doc.get("runs", []) if r["model_version"] != run["model_version"]]
    doc = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "split": "validation",
        "data_sha256": data_sha256,
        "is_placeholder": False,
        "runs": [*runs, run],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")


def set_current(models_dir: Path, version: str) -> None:
    link = models_dir / "CURRENT"
    tmp = models_dir / "CURRENT.tmp"
    if tmp.is_symlink():
        tmp.unlink()
    os.symlink(version, tmp)  # relative target, so the repo can move
    os.replace(tmp, link)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    ap.add_argument(
        "--set-current", action="store_true", help="point artifacts/models/CURRENT here"
    )
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    cfg = TrainConfig.from_yaml(args.config)
    now = datetime.now(UTC)
    sha = git_sha()
    version = model_version(cfg, sha, now)
    if sha.endswith("-dirty"):
        log.warning("working tree has uncommitted changes; git_sha recorded as %s", sha)

    log.info("loading train / val_cal / val_sel")
    splits = load_dev_splits()
    log.info("training %s on %d rows", version, len(splits["train"]))
    tm = train(cfg, splits)
    metrics = evaluate(tm, splits["val_sel"])
    out_dir = MODELS_DIR / version
    info = write_artifact(tm, metrics, out_dir=out_dir, version=version, sha=sha, trained_at=now)

    log.info("measuring predict() latency through load_predictor")
    latency = measure_latency(load_predictor(out_dir), splits["val_sel"])
    metrics.update(latency)
    (out_dir / "metrics_val.json").write_text(json.dumps(metrics, indent=2))

    run = {
        "model_version": version,
        "family": cfg.family,
        "feature_set": cfg.feature_set,
        "train_fraction": cfg.train_fraction,
        "seed": cfg.seed,
        "metrics": {k: metrics[k] for k in RUN_METRIC_KEYS},
    }
    data_sha = json.loads(SPLIT_MANIFEST.read_text())["data_sha256"]
    update_comparison(METRICS_DIR / "model_comparison.json", run, data_sha)
    if args.set_current:
        set_current(MODELS_DIR, version)

    spam = metrics["per_class"]["spam"]
    log.info(
        "val_sel: macro-F1 %.4f | spam P %.4f R %.4f F1 %.4f | recall@FPR≤1%% %.4f | "
        "T_legit %.4f | p95 %.1f ms",
        metrics["macro_f1"], spam["precision"], spam["recall"], spam["f1"],
        metrics["spam_recall_at_fpr_1pct"], info.routing_legit_threshold,
        metrics["latency_ms_p95"],
    )  # fmt: skip
    log.info("artifact: %s", out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
