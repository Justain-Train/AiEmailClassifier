"""Training-size experiments (ML.md §7.2; TASKS ML-7).

    uv run python -m ml.scripts.training_size [--models <version> ...] [--fractions 0.1 0.5 1]

Refits each model (hyperparameters from its ML-5 artifact) on 10/25/50/75/100 % stratified
subsamples of train with 3 seeds, scores on val_sel, and writes
``artifacts/metrics/training_size.json``, ``ml/reports/training_size.md`` and
``ml/reports/figures/training_size.png``. Deterministic families (logreg, mnb) run one seed at
100 %, where every seed would give the same model. Never reads the test split.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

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
from ml.models.training_size import FRACTIONS, SEEDS, run_point, summarise

log = logging.getLogger("ml.training_size")

DEFAULT_MODELS = (
    "logreg-text-20261202-c8510ff-ml5-scv",
    "logreg-combined-20261202-c8510ff-ml5-scv",
    "mnb-text-20261202-c8510ff-ml5-scv",
    "random_forest-metadata-20261202-c8510ff-ml5",
    "random_forest-combined-20261202-c8510ff-ml5",
)
DETERMINISTIC = {"logreg", "mnb"}
REPORT = REPO_ROOT / "ml" / "reports" / "training_size.md"
FIGURE = REPO_ROOT / "ml" / "reports" / "figures" / "training_size.png"


def seeds_for(family: str, fraction: float, seeds: tuple[int, ...]) -> tuple[int, ...]:
    return seeds[:1] if fraction >= 1.0 and family in DETERMINISTIC else seeds


def _ms(s: dict[str, float] | None) -> str:
    return "-" if s is None else f"{s['mean']:.3f} ± {s['std']:.3f}"


def render_report(doc: dict[str, Any]) -> str:
    out = [
        "# Training size (ML-7)",
        "",
        f"_Generated from `artifacts/metrics/training_size.json` ({doc['generated_at']}). Do not "
        "edit by hand. Scores are on `val_sel` (mean ± std over seeds); the test split is not "
        "used. `metadata` runs are scored on emails with a sender only._",
        "",
        "| model | train % | n train | macro-F1 | spam recall | recall@FPR<=1% | FPR | "
        "train macro-F1 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in doc["summary"]:
        out.append(
            f"| {s['name']} | {s['train_fraction']:.0%} | {s['n_train_mean']:,.0f} | "
            f"{_ms(s['macro_f1'])} | {_ms(s['spam_recall'])} | "
            f"{_ms(s['spam_recall_at_fpr_1pct'])} | {_ms(s['fpr_legitimate'])} | "
            f"{_ms(s['train_macro_f1'])} |"
        )
    out += ["", f"Figure: `ml/reports/figures/{FIGURE.name}`.", ""]
    return "\n".join(out)


def plot(doc: dict[str, Any], path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharex=True)
    names = list(dict.fromkeys(s["name"] for s in doc["summary"]))
    for name in names:
        rows = [s for s in doc["summary"] if s["name"] == name]
        x = [100 * s["train_fraction"] for s in rows]
        for ax, key in zip(axes, ("macro_f1", "spam_recall"), strict=True):
            mean = [s[key]["mean"] for s in rows]
            std = [s[key]["std"] for s in rows]
            (line,) = ax.plot(x, mean, marker="o", label=name)
            ax.fill_between(
                x,
                [m - d for m, d in zip(mean, std, strict=True)],
                [m + d for m, d in zip(mean, std, strict=True)],
                color=line.get_color(),
                alpha=0.15,
            )
    for ax, title in zip(axes, ("Macro-F1", "Spam recall"), strict=True):
        ax.set_title(f"{title} on val_sel vs training size")
        ax.set_xlabel("% of train split")
        ax.grid(alpha=0.3)
    axes[1].legend(fontsize=8, frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", dpi=120)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    ap.add_argument("--fractions", nargs="+", type=float, default=list(FRACTIONS))
    ap.add_argument("--seeds", nargs="+", type=int, default=list(SEEDS))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    configs = {v: TrainConfig.from_yaml(MODELS_DIR / v / "config.yaml") for v in args.models}
    first = next(iter(configs.values()))
    for v, c in configs.items():
        if (c.tfidf.max_chars, c.tfidf.strip_artefacts) != (
            first.tfidf.max_chars,
            first.tfidf.strip_artefacts,
        ):
            raise ValueError(f"{v}: text input differs from {args.models[0]}; run it separately")
    cache = SplitCache.build(load_dev_splits(), first)

    runs = []
    for version, cfg in configs.items():
        name = f"{cfg.family}-{cfg.feature_set}"
        for fraction in args.fractions:
            for seed in seeds_for(cfg.family, fraction, tuple(args.seeds)):
                point_cfg = dataclasses.replace(cfg, seed=seed, train_fraction=fraction)
                run = run_point(name, point_cfg, cache, fraction, seed)
                runs.append({**run, "base_model_version": version})

    manifest = json.loads(SPLIT_MANIFEST.read_text())
    doc = {
        "schema_version": 1,
        "is_placeholder": False,
        "generated_at": datetime.now(UTC).isoformat(),
        "git_sha": git_sha(),
        "split": "validation",
        "data_sha256": manifest["data_sha256"],
        "split_sha256": manifest["split_sha256"],
        "fractions": args.fractions,
        "seeds": args.seeds,
        "models": [
            {
                "name": f"{c.family}-{c.feature_set}",
                "base_model_version": v,
                "params": c.model,
                "min_df": c.tfidf.min_df,
                "svd_components": c.svd_components,
            }
            for v, c in configs.items()
        ],
        "runs": runs,
        "summary": summarise(runs),
    }
    out = METRICS_DIR / "training_size.json"
    out.write_text(json.dumps(doc, indent=2) + "\n")
    REPORT.write_text(render_report(doc))
    plot(doc, FIGURE)
    log.info("wrote %s, %s, %s", out, REPORT, FIGURE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
