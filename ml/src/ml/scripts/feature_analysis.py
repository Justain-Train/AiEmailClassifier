"""Feature analysis (ML.md §8; TASKS ML-9).

    uv run python -m ml.scripts.feature_analysis

- LR coefficients: the served model (``CURRENT``) and the LR combined model (tokens + structured).
- RF permutation importance on val_sel (emails with a sender) for the RF metadata model.
- Ablations: LR combined and RF metadata refit with each structured group zeroed.

Writes ``artifacts/metrics/feature_analysis.json``, ``ml/reports/feature_analysis.md`` and
figures in ``ml/reports/figures/``. Never reads the test split.
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from ml.eval.feature_analysis import ablation, rf_importance, top_coefficients
from ml.models.experiments import SplitCache
from ml.models.train import (
    METRICS_DIR,
    MODELS_DIR,
    REPO_ROOT,
    SPLIT_MANIFEST,
    TrainConfig,
    git_sha,
    load_dev_splits,
)

log = logging.getLogger("ml.feature_analysis")

LR_COMBINED = "logreg-combined-20261202-c8510ff-ml5-scv"
RF_METADATA = "random_forest-metadata-20261202-c8510ff-ml5"
REPORT = REPO_ROOT / "ml" / "reports" / "feature_analysis.md"
FIG_DIR = REPO_ROOT / "ml" / "reports" / "figures"


def _load(version: str) -> tuple[str, TrainConfig, Any, Any]:
    d = (MODELS_DIR / version).resolve()
    info = json.loads((d / "model_info.json").read_text())
    cfg = TrainConfig.from_yaml(d / "config.yaml")
    return (
        info["model_version"],
        cfg,
        joblib.load(d / "model.joblib"),
        joblib.load(d / "featurizer.joblib"),
    )


def coefficients(version: str) -> dict[str, Any]:
    v, cfg, model, feat = _load(version)
    if cfg.family != "logreg":
        raise ValueError(f"{v} is not logistic regression")
    return {
        "model_version": v,
        "family": cfg.family,
        "feature_set": cfg.feature_set,
        **top_coefficients(feat.feature_names(), model.coef_),
    }


def _f(v: float | None, signed: bool = False) -> str:
    return "-" if v is None else (f"{v:+.4f}" if signed else f"{v:.4f}")


def render_report(doc: dict[str, Any]) -> str:
    out = [
        "# Feature analysis (ML-9)",
        "",
        f"_Generated from `artifacts/metrics/feature_analysis.json` ({doc['generated_at']}). Do "
        "not edit by hand. Everything is on train / val_cal / val_sel; the test split is not "
        "used._",
        "",
    ]
    for c in doc["coefficients"]:
        out += [f"## LR coefficients: `{c['model_version']}`", ""]
        out += ["| toward spam | weight | toward legitimate | weight |", "|---|---|---|---|"]
        for a, b in zip(c["spam"], c["legitimate"], strict=False):
            out.append(
                f"| `{a['display']}` | {a['weight']:.3f} | `{b['display']}` | {b['weight']:.3f} |"
            )
        if "structured" in c:
            out += ["", "Structured features (all 18, by |weight|):", ""]
            out += ["| feature | group | weight |", "|---|---|---|"]
            out += [
                f"| {r['display']} | {r['group']} | {r['weight']:+.3f} |" for r in c["structured"]
            ]
        out.append("")
    p = doc["permutation_importance"]
    out += [
        f"## RF permutation importance: `{p['model_version']}`",
        "",
        f"Drop in macro-F1 on {p['n_rows']:,} val_sel emails with a sender when one feature is "
        f"shuffled ({p['n_repeats']} repeats). Baseline macro-F1 {p['baseline_macro_f1']:.4f} "
        "(uncalibrated RF, threshold 0.5).",
        "",
        "| feature | group | permutation Δ (mean ± std) | impurity |",
        "|---|---|---|---|",
    ]
    out += [
        f"| {r['display']} | {r['group']} | "
        f"{r['permutation_mean']:.4f} ± {r['permutation_std']:.4f} | {r['impurity']:.4f} |"
        for r in p["features"]
    ]
    out.append("")
    for a in doc["ablation"]:
        b = a["baseline"]
        out += [
            f"## Ablation: `{a['model_version']}`",
            "",
            f"Baseline on val_sel: macro-F1 {b['macro_f1']:.4f}, "
            f"spam recall {b['spam_recall']:.4f}.",
            "",
            "| dropped | n features | macro-F1 | Δ macro-F1 | spam recall | Δ spam recall |",
            "|---|---|---|---|---|---|",
        ]
        out += [
            f"| {r['dropped']} | {r['n_features']} | {_f(r['macro_f1'])} | "
            f"{_f(r['delta_macro_f1'], True)} | {_f(r['spam_recall'])} | "
            f"{_f(r['delta_spam_recall'], True)} |"
            for r in a["drops"]
        ]
        out.append("")
    out.append("Figures: " + ", ".join(f"`ml/reports/figures/{f}`" for f in doc["figures"]) + ".")
    return "\n".join(out) + "\n"


def plot(doc: dict[str, Any], fig_dir: Path) -> list[str]:
    fig_dir.mkdir(parents=True, exist_ok=True)
    files = []
    served = doc["coefficients"][0]
    fig, axes = plt.subplots(1, 2, figsize=(11, 6.5))
    for ax, side, color in zip(axes, ("spam", "legitimate"), ("#8b7cf6", "#8a8a99"), strict=True):
        rows = served[side][:20][::-1]
        ax.barh([r["display"] for r in rows], [abs(r["weight"]) for r in rows], color=color)
        ax.set_title(f"Top tokens toward {side}")
        ax.set_xlabel("|LR coefficient|")
        ax.tick_params(axis="y", labelsize=8)
    fig.suptitle(served["model_version"], fontsize=9)
    fig.tight_layout()
    files.append("feature_lr_coefficients.png")
    fig.savefig(fig_dir / files[-1], bbox_inches="tight", dpi=120)
    plt.close(fig)

    p = doc["permutation_importance"]["features"][::-1]
    fig, ax = plt.subplots(figsize=(7, 5.5))
    ax.barh(
        [r["display"] for r in p],
        [r["permutation_mean"] for r in p],
        xerr=[r["permutation_std"] for r in p],
        color="#8b7cf6",
    )
    ax.set_xlabel("macro-F1 drop when shuffled (val_sel)")
    ax.set_title("RF metadata: permutation importance")
    fig.tight_layout()
    files.append("feature_rf_permutation.png")
    fig.savefig(fig_dir / files[-1], bbox_inches="tight", dpi=120)
    plt.close(fig)

    fig, axes = plt.subplots(1, len(doc["ablation"]), figsize=(5.5 * len(doc["ablation"]), 3.6))
    for ax, a in zip(np.atleast_1d(axes), doc["ablation"], strict=True):
        rows = a["drops"]
        ax.barh(
            [r["dropped"] for r in rows], [r["delta_macro_f1"] or 0 for r in rows], color="#ff8a7a"
        )
        ax.axvline(0, color="#444", lw=0.8)
        ax.set_title(f"{a['name']}: Δ macro-F1 when dropped", fontsize=10)
    fig.tight_layout()
    files.append("feature_ablation.png")
    fig.savefig(fig_dir / files[-1], bbox_inches="tight", dpi=120)
    plt.close(fig)
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--served", default="CURRENT")
    ap.add_argument("--lr-combined", default=LR_COMBINED)
    ap.add_argument("--rf-metadata", default=RF_METADATA)
    ap.add_argument("--n-repeats", type=int, default=5)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    coefs = [coefficients(args.served), coefficients(args.lr_combined)]

    lr_v, lr_cfg, _, _ = _load(args.lr_combined)
    rf_v, rf_cfg, rf_model, rf_feat = _load(args.rf_metadata)
    cache = SplitCache.build(load_dev_splits(), lr_cfg)

    log.info("permutation importance for %s", rf_v)
    sel, in_sel = cache.rows("val_sel", "metadata")
    perm = {
        "model_version": rf_v,
        **rf_importance(
            rf_model,
            rf_feat.transform(in_sel),
            sel["label"].to_numpy(),
            rf_feat.feature_names(),
            n_repeats=args.n_repeats,
            seed=rf_cfg.seed,
        ),
    }
    abl = [
        {"model_version": v, **ablation(c, cache, f"{c.family}-{c.feature_set}")}
        for v, c in ((lr_v, lr_cfg), (rf_v, rf_cfg))
    ]

    manifest = json.loads(SPLIT_MANIFEST.read_text())
    doc: dict[str, Any] = {
        "schema_version": 1,
        "is_placeholder": False,
        "generated_at": datetime.now(UTC).isoformat(),
        "git_sha": git_sha(),
        "split": "validation",
        "data_sha256": manifest["data_sha256"],
        "split_sha256": manifest["split_sha256"],
        "coefficients": coefs,
        "permutation_importance": perm,
        "ablation": abl,
    }
    doc["figures"] = plot(doc, FIG_DIR)
    (METRICS_DIR / "feature_analysis.json").write_text(json.dumps(doc, indent=2) + "\n")
    REPORT.write_text(render_report(doc))
    log.info("wrote feature_analysis.json, %s and %d figures", REPORT, len(doc["figures"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
