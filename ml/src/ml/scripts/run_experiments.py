"""Run an experiment suite (ML.md §7; TASKS ML-5).

    uv run python -m ml.scripts.run_experiments --suite comparison

Reads ``ml/configs/comparison.yaml``. For each experiment: grid on val_sel, selected config
calibrated and written to ``artifacts/models/<model_version>/``, added to
``artifacts/metrics/model_comparison.json`` (with ``train_macro_f1``, ``held_out`` and
``selection``), and ``ml/reports/model_comparison.md`` regenerated from that file.
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, datetime
from typing import Any

from ml.inference import load_predictor
from ml.models.experiments import (
    SplitCache,
    Suite,
    evaluate_pipeline,
    fit_pipeline,
    held_out_sources,
    held_out_summary,
    params_key,
    run_grid,
    select,
    source_cv,
    split_params,
)
from ml.models.train import (
    METRICS_DIR,
    MODELS_DIR,
    REPO_ROOT,
    SPLIT_MANIFEST,
    git_sha,
    load_dev_splits,
    measure_latency,
    model_version,
    write_artifact,
)
from ml.scripts.train import RUN_METRIC_KEYS, update_comparison

log = logging.getLogger("ml.run_experiments")
SUITES = {"comparison": REPO_ROOT / "ml" / "configs" / "comparison.yaml"}
REPORT = REPO_ROOT / "ml" / "reports" / "model_comparison.md"


def _f(v: float | None, pct: bool = False) -> str:
    if v is None:
        return "-"
    return f"{v:.1%}" if pct else f"{v:.3f}"


def render_report(doc: dict[str, Any]) -> str:
    runs = doc["runs"]
    out = [
        "# Model comparison (ML-3 / ML-5)",
        "",
        f"_Generated from `artifacts/metrics/model_comparison.json` ({doc['generated_at']}). "
        "Do not edit by hand. All scores are on `val_sel` (validation); the test split is not "
        "used. Runs on the `metadata` feature set are scored only on emails with a sender._",
        "",
        "## Validation (in-distribution)",
        "",
        "| model_version | spam P | spam R | spam F1 | macro-F1 | recall@FPR<=1% | train macro-F1 "
        "| p95 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        m, spam = r["metrics"], r["metrics"]["per_class"]["spam"]
        out.append(
            f"| `{r['model_version']}` | {_f(spam['precision'])} | {_f(spam['recall'])} | "
            f"{_f(spam['f1'])} | {_f(m['macro_f1'])} | {_f(m['spam_recall_at_fpr_1pct'])} | "
            f"{_f(r.get('train_macro_f1'))} | {_f(m.get('latency_ms_p95'))} |"
        )
    out += [
        "",
        "`train macro-F1` far above `macro-F1` would mean classic overfitting.",
        "",
        "## Held-out sources (generalisation to a new corpus)",
        "",
        "Each source's `val_sel` emails, scored by the whole pipeline refit **without** that "
        "source. *Skips agents* = share of that source's spam with P(legit) >= T_legit, "
        "i.e. never seen by the agents.",
        "",
        "| model_version | mean macro-F1 seen | mean macro-F1 held out | Nazario recall held out "
        "| Nazario spam skipping agents | Nigerian recall held out |",
        "|---|---|---|---|---|---|",
    ]
    for r in runs:
        h = r.get("held_out", {}).get("summary")
        if not h:
            out.append(f"| `{r['model_version']}` | not measured | | | | |")
            continue
        out.append(
            f"| `{r['model_version']}` | {_f(h['mean_seen_macro_f1'])} | "
            f"{_f(h['mean_unseen_macro_f1'])} | {_f(h['nazario_unseen_spam_recall'], True)} | "
            f"{_f(h['nazario_unseen_spam_skips_agents'], True)} | "
            f"{_f(h['nigerian_unseen_spam_recall'], True)} |"
        )
    out += [
        "",
        "## Grids",
        "",
        "`val_sel` selection = best spam recall at FPR <= 1% on val_sel (ML.md §5). `source_cv` "
        "selection = best pooled macro-F1 in leave-one-source-out CV on the train split, so the "
        "held-out scores above stay free of selection bias.",
        "",
    ]
    for r in runs:
        sel = r.get("selection")
        if not sel:
            continue
        method = sel.get("method", "val_sel")
        out += [
            f"**`{r['model_version']}`**: selected `{sel['params']}` by `{sel['metric']}` "
            f"({method})",
            "",
            "| params | val_sel recall@FPR<=1% | val_sel macro-F1 | train macro-F1 "
            "| source-CV macro-F1 (train) |",
            "|---|---|---|---|---|",
        ]
        for g in sel["grid"]:
            out.append(
                f"| `{g['params']}` | {_f(g['spam_recall_at_fpr_1pct'])} | {_f(g['macro_f1'])} | "
                f"{_f(g['train_macro_f1'])} | {_f(g.get('source_cv_macro_f1'))} |"
            )
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--suite", choices=sorted(SUITES), required=True)
    ap.add_argument("--only", nargs="*", help="experiment names, e.g. logreg-text mnb-text")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    suite = Suite.from_yaml(SUITES[args.suite])
    exps = [e for e in suite.experiments if not args.only or e.name in args.only]
    sha, now = git_sha(), datetime.now(UTC)
    data_sha = json.loads(SPLIT_MANIFEST.read_text())["data_sha256"]
    cache = SplitCache.build(load_dev_splits(), suite.config(exps[0], exps[0].points()[0]))

    for exp in exps:
        grid, fitted = run_grid(suite, exp, cache)
        metric = "spam_recall_at_fpr_1pct"
        if exp.selection == "source_cv":
            scv = source_cv(suite, exp, cache)
            for g in grid:
                g.update(scv[params_key(g["params"])])
            metric = "source_cv_macro_f1"
        best = select(grid, exp.selection)
        feat, x_tr = fitted[params_key(split_params(best["params"])[0])]
        cfg = suite.config(exp, best["params"])
        log.info("[%s] selected %s; calibrating", exp.name, best["params"])
        pipe = fit_pipeline(cfg, cache, featurizer=feat, x_train=x_tr)
        metrics = evaluate_pipeline(pipe, cache)
        version = model_version(cfg, sha, now)
        out_dir = MODELS_DIR / version
        write_artifact(
            pipe.as_trained_model(),
            metrics,
            out_dir=out_dir,
            version=version,
            sha=sha,
            trained_at=now,
        )
        sel_df, _ = cache.rows("val_sel", cfg.feature_set)
        metrics.update(measure_latency(load_predictor(out_dir), sel_df))
        (out_dir / "metrics_val.json").write_text(json.dumps(metrics, indent=2))
        held, pooled = held_out_sources(cfg, cache, pipe)
        run = {
            "model_version": version,
            "family": cfg.family,
            "feature_set": cfg.feature_set,
            "train_fraction": cfg.train_fraction,
            "seed": cfg.seed,
            "eval_subset": "sender_present" if cfg.feature_set == "metadata" else "all",
            "metrics": {k: metrics[k] for k in RUN_METRIC_KEYS},
            "train_macro_f1": best["train_macro_f1"],
            "routing_legit_threshold": pipe.t_legit,
            "held_out": {"summary": held_out_summary(held), "pooled": pooled, "sources": held},
            "selection": {
                "method": exp.selection,
                "metric": metric,
                "params": best["params"],
                "grid": grid,
            },
        }
        path = METRICS_DIR / "model_comparison.json"
        update_comparison(path, run, data_sha)
        REPORT.write_text(render_report(json.loads(path.read_text())))
        log.info("[%s] done: %s %s", exp.name, version, json.dumps(run["held_out"]["summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
