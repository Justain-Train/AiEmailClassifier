"""Training-size experiments (ML.md §7.2; TASKS ML-7).

Each model keeps the hyperparameters chosen in ML-5 (read from its artifact's ``config.yaml``) and
is refit on stratified (label x source) subsamples of train. The featurizer (TF-IDF vocabulary,
scaler, SVD) is refit on each subsample too, so a small fraction also means a smaller vocabulary.
Calibration uses all of val_cal and scores are on all of val_sel, so every point is measured on
the same rows. Uses train, val_cal and val_sel only.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

import numpy as np

from ml.eval.metrics import label_metrics
from ml.models.experiments import SplitCache, evaluate_pipeline, fit_pipeline
from ml.models.train import TrainConfig, subsample

log = logging.getLogger("ml.training_size")

FRACTIONS = (0.1, 0.25, 0.5, 0.75, 1.0)
SEEDS = (42, 43, 44)
METRIC_KEYS = (
    "macro_f1", "accuracy", "roc_auc", "pr_auc", "fpr_legitimate", "fnr_spam",
    "spam_recall_at_fpr_1pct", "brier",
)  # fmt: skip
SUMMARY_KEYS = (
    "macro_f1", "spam_recall", "spam_f1", "spam_recall_at_fpr_1pct", "fpr_legitimate",
    "train_macro_f1",
)  # fmt: skip


def train_mask(cache: SplitCache, fraction: float, seed: int) -> np.ndarray:
    """Boolean mask over the cached train rows for one stratified subsample."""
    df = cache.frames["train"]
    if fraction >= 1.0:
        return np.ones(len(df), dtype=bool)
    keep = set(subsample(df, fraction, seed)["row_hash"])
    return np.asarray(df["row_hash"].isin(keep).to_numpy())


def run_point(
    name: str, cfg: TrainConfig, cache: SplitCache, fraction: float, seed: int
) -> dict[str, Any]:
    """One (model, fraction, seed) run: fit on the subsample, score on val_sel."""
    mask = train_mask(cache, fraction, seed)
    pipe = fit_pipeline(cfg, cache, train_mask=mask)
    m = evaluate_pipeline(pipe, cache)
    tr, in_tr = cache.rows("train", cfg.feature_set, mask)
    train_m = label_metrics(tr["label"].to_numpy(), (pipe.p_spam(in_tr) >= 0.5).astype(int))
    spam = m["per_class"]["spam"]
    log.info(
        "[%s] %.0f%% seed %d (n=%d) -> macro-F1 %.4f, spam R %.4f",
        name, 100 * fraction, seed, pipe.n_train, m["macro_f1"], spam["recall"],
    )  # fmt: skip
    return {
        "name": name,
        "family": cfg.family,
        "feature_set": cfg.feature_set,
        "train_fraction": fraction,
        "seed": seed,
        "n_train": pipe.n_train,
        "metrics": {
            **{k: m[k] for k in METRIC_KEYS},
            "per_class": m["per_class"],
            "routing_legit_threshold": pipe.t_legit,
        },
        "train_macro_f1": train_m["macro_f1"],
    }


def _values(run: dict[str, Any]) -> dict[str, float | None]:
    m = run["metrics"]
    spam = m["per_class"]["spam"]
    return {
        "macro_f1": m["macro_f1"],
        "spam_recall": spam["recall"],
        "spam_f1": spam["f1"],
        "spam_recall_at_fpr_1pct": m["spam_recall_at_fpr_1pct"],
        "fpr_legitimate": m["fpr_legitimate"],
        "train_macro_f1": run["train_macro_f1"],
    }


def summarise(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mean and (population) std over seeds per (model, fraction), in input order."""
    groups: dict[tuple[str, float], list[dict[str, Any]]] = defaultdict(list)
    for r in runs:
        groups[(r["name"], r["train_fraction"])].append(r)
    out = []
    for (name, fraction), rs in groups.items():
        row: dict[str, Any] = {
            "name": name,
            "family": rs[0]["family"],
            "feature_set": rs[0]["feature_set"],
            "train_fraction": fraction,
            "n_seeds": len(rs),
            "n_train_mean": float(np.mean([r["n_train"] for r in rs])),
        }
        vals = [_values(r) for r in rs]
        for k in SUMMARY_KEYS:
            xs = [x for v in vals if (x := v[k]) is not None]
            row[k] = {"mean": float(np.mean(xs)), "std": float(np.std(xs))} if xs else None
        out.append(row)
    return out
