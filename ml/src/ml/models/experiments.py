"""Classical model comparison (ML.md §5, §7.1; TASKS ML-5).

For each experiment (family x feature set): fit the featurizer once on train, run the small
hyperparameter grid scored on ``val_sel`` (selection metric: spam recall at FPR <= 1 %, PRD D-3;
tie-break macro-F1), then for the selected configuration:

- calibrate on ``val_cal``, choose ``T_legit`` on ``val_sel``, compute the full metrics, write the
  artifact, and measure ``predict()`` latency through ``load_predictor``;
- report the train-vs-val gap (classic overfitting) and a **held-out-source** evaluation: for each
  source, the whole pipeline (featurizer, model, calibration, ``T_legit``) is refit without it, and
  we record macro-F1 / spam recall on that source and the share of its spam that would **skip the
  agents** (P(legit) >= T_legit), since the agents only see routed emails.

Uses train, val_cal and val_sel only.
"""

from __future__ import annotations

import itertools
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from sklearn.metrics import f1_score

from ml.eval.leakage import _source_scores
from ml.eval.metrics import (
    choose_legit_threshold,
    classification_metrics,
    label_metrics,
    spam_recall_at_fpr,
)
from ml.features.text import tfidf_text
from ml.features.vector import has_sender, structured_matrix
from ml.models.estimators import make_estimator
from ml.models.featurize import Featurizer, ModelInputs
from ml.models.train import TrainConfig, TrainedModel, calibrate

log = logging.getLogger("ml.experiments")
SPLITS = ("train", "val_cal", "val_sel")
SELECTION_METHODS = ("val_sel", "source_cv")
TFIDF_PREFIX = "tfidf."


def split_params(params: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Grid point -> (TF-IDF overrides, estimator params), e.g. ``tfidf.min_df``."""
    tfidf = {k[len(TFIDF_PREFIX) :]: v for k, v in params.items() if k.startswith(TFIDF_PREFIX)}
    model = {k: v for k, v in params.items() if not k.startswith(TFIDF_PREFIX)}
    return tfidf, model


def params_key(params: dict[str, Any]) -> str:
    return json.dumps(params, sort_keys=True)


@dataclass(frozen=True)
class Experiment:
    family: str
    feature_set: str
    grid: dict[str, list[Any]]
    fixed: dict[str, Any] = field(default_factory=dict)
    svd_components: int | None = None
    selection: str = "val_sel"
    """``val_sel`` (score on val_sel, ML.md §5) or ``source_cv`` (leave-one-source-out on train)."""
    tag: str = ""
    """Distinguishes runs of the same family x feature set (name and model_version suffix)."""

    def __post_init__(self) -> None:
        if self.selection not in SELECTION_METHODS:
            raise ValueError(
                f"selection must be one of {SELECTION_METHODS}, not {self.selection!r}"
            )

    @property
    def name(self) -> str:
        base = f"{self.family}-{self.feature_set}"
        return f"{base}-{self.tag}" if self.tag else base

    def points(self) -> list[dict[str, Any]]:
        keys = sorted(self.grid)
        return [
            dict(zip(keys, vals, strict=True))
            for vals in itertools.product(*(self.grid[k] for k in keys))
        ]


@dataclass(frozen=True)
class Suite:
    base: dict[str, Any]
    experiments: list[Experiment]
    version_tag: str
    max_grid: int = 12

    @classmethod
    def from_yaml(cls, path: str | Path) -> Suite:
        p = Path(path)
        raw = yaml.safe_load(p.read_text())
        base = yaml.safe_load((p.parent / raw["base"]).read_text())
        suite = cls(
            base=base,
            experiments=[Experiment(**e) for e in raw["experiments"]],
            version_tag=raw.get("version_tag", ""),
        )
        for e in suite.experiments:
            if len(e.points()) > suite.max_grid:
                raise ValueError(f"{e.name}: grid has {len(e.points())} configs (max 12, ML.md §5)")
        return suite

    def config(self, exp: Experiment, params: dict[str, Any]) -> TrainConfig:
        tfidf_over, model_params = split_params(params)
        raw = {k: v for k, v in self.base.items() if k not in {"model", "version_tag"}}
        raw.update(
            name=exp.name,
            family=exp.family,
            feature_set=exp.feature_set,
            svd_components=exp.svd_components,
            tfidf={**self.base.get("tfidf", {}), **tfidf_over},
            model={**exp.fixed, **model_params},
            version_tag="-".join(t for t in (self.version_tag, exp.tag) if t),
        )
        return TrainConfig.from_dict(raw)


@dataclass
class SplitCache:
    """Model inputs for every row of every dev split, computed once (stripping, extraction)."""

    frames: dict[str, pd.DataFrame]
    inputs: dict[str, ModelInputs]

    @classmethod
    def build(cls, splits: dict[str, pd.DataFrame], cfg: TrainConfig) -> SplitCache:
        inputs = {}
        for s in SPLITS:
            df = splits[s]
            log.info("caching inputs for %s (%d rows)", s, len(df))
            inputs[s] = ModelInputs(
                texts=[
                    tfidf_text(a, b, cfg.tfidf)
                    for a, b in zip(df["subject_clean"], df["body_clean"], strict=True)
                ],
                struct=structured_matrix(df, cfg.tfidf.max_chars),
            )
        frames = {s: splits[s].reset_index(drop=True) for s in SPLITS}
        return cls(frames, inputs)

    def rows(
        self, split: str, feature_set: str, mask: np.ndarray | None = None
    ) -> tuple[pd.DataFrame, ModelInputs]:
        df = self.frames[split]
        keep = np.ones(len(df), dtype=bool) if mask is None else mask.copy()
        if feature_set == "metadata":
            keep &= has_sender(df).to_numpy()
        inp = self.inputs[split].subset(keep)
        if feature_set == "metadata":
            inp = ModelInputs(texts=None, struct=inp.struct)
        elif feature_set == "text":
            inp = ModelInputs(texts=inp.texts, struct=None)
        return df.loc[keep].reset_index(drop=True), inp


# --- one pipeline -----------------------------------------------------------------------------


@dataclass
class Pipeline:
    cfg: TrainConfig
    featurizer: Featurizer
    model: Any
    calibrator: Any
    t_legit: float
    n_train: int

    def p_spam(self, inputs: ModelInputs) -> np.ndarray:
        return np.asarray(self.calibrator.predict_proba(self.featurizer.transform(inputs))[:, 1])

    def as_trained_model(self) -> TrainedModel:
        return TrainedModel(
            self.cfg, self.featurizer, self.model, self.calibrator, self.t_legit, self.n_train
        )


def fit_pipeline(
    cfg: TrainConfig, cache: SplitCache, exclude_source: str | None = None,
    featurizer: Featurizer | None = None, x_train: Any = None,
    train_mask: np.ndarray | None = None,
) -> Pipeline:  # fmt: skip
    """Featurizer + model on train, calibration on val_cal, T_legit on val_sel (minus a source).

    ``train_mask`` restricts the training rows only (ML-7 subsamples); calibration and
    ``T_legit`` still use all of val_cal / val_sel.
    """
    fs = cfg.feature_set

    def mask(split: str) -> np.ndarray | None:
        if exclude_source is None:
            return None
        return np.asarray((cache.frames[split]["source"] != exclude_source).to_numpy())

    tr_mask = mask("train")
    if train_mask is not None:
        tr_mask = train_mask if tr_mask is None else tr_mask & train_mask
    tr, in_tr = cache.rows("train", fs, tr_mask)
    if featurizer is None:
        featurizer = Featurizer(fs, cfg.tfidf, cfg.svd_components, cfg.seed)
        x_train = featurizer.fit_transform(in_tr)
    est = make_estimator(cfg.family, cfg.model, cfg.seed).fit(x_train, tr["label"].to_numpy())
    cal_df, in_cal = cache.rows("val_cal", fs, mask("val_cal"))
    cal = calibrate(cfg, est, featurizer.transform(in_cal), cal_df["label"].to_numpy())
    sel_df, in_sel = cache.rows("val_sel", fs, mask("val_sel"))
    p = np.asarray(cal.predict_proba(featurizer.transform(in_sel))[:, 1])
    t = choose_legit_threshold(sel_df["label"].to_numpy(), 1 - p, cfg.max_spam_skip_rate)
    return Pipeline(cfg, featurizer, est, cal, t, len(tr))


def _with_skip(y: np.ndarray, p: np.ndarray, t_legit: float) -> dict[str, float | None]:
    scores = _source_scores(y, (p >= 0.5).astype(int))
    spam = y == 1
    scores["spam_skips_agents"] = float(((1 - p[spam]) >= t_legit).mean()) if spam.any() else None
    return scores


def held_out_sources(
    cfg: TrainConfig, cache: SplitCache, full: Pipeline
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Per-source rows, plus pooled seen/unseen metrics over all val_sel rows (see leakage)."""
    sel_df, in_sel = cache.rows("val_sel", cfg.feature_set)
    p_full = full.p_spam(in_sel)
    y_all = sel_df["label"].to_numpy()
    unseen_all = np.zeros(len(sel_df))
    skip_unseen = np.zeros(len(sel_df), dtype=bool)
    rows = []
    for src in sorted(sel_df["source"].unique()):
        log.info("[%s] held-out source %s", cfg.name, src)
        m = (sel_df["source"] == src).to_numpy()
        y = sel_df.loc[m, "label"].to_numpy()
        pipe = fit_pipeline(cfg, cache, exclude_source=src)
        p_unseen = pipe.p_spam(in_sel.subset(m))
        unseen_all[m] = p_unseen
        skip_unseen[m] = (1 - p_unseen) >= pipe.t_legit
        rows.append(
            {
                "source": str(src),
                "n": int(m.sum()),
                "n_spam": int(y.sum()),
                "seen": _with_skip(y, p_full[m], full.t_legit),
                "unseen": _with_skip(y, p_unseen, pipe.t_legit),
            }
        )
    spam = y_all == 1
    pooled = {
        "seen": {
            **label_metrics(y_all, (p_full >= 0.5).astype(int)),
            "spam_skips_agents": float(((1 - p_full[spam]) >= full.t_legit).mean()),
        },
        "unseen": {
            **label_metrics(y_all, (unseen_all >= 0.5).astype(int)),
            "spam_skips_agents": float(skip_unseen[spam].mean()),
        },
    }
    return rows, pooled


def held_out_summary(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    by = {r["source"]: r for r in rows}

    def mean(which: str) -> float | None:
        vals = [r[which]["macro_f1"] for r in rows if r[which]["macro_f1"] is not None]
        return float(np.mean(vals)) if vals else None

    def get(src: str, which: str, key: str) -> float | None:
        return by[src][which][key] if src in by else None

    return {
        "mean_seen_macro_f1": mean("seen"),
        "mean_unseen_macro_f1": mean("unseen"),
        "nazario_unseen_spam_recall": get("Nazario", "unseen", "spam_recall"),
        "nazario_unseen_spam_skips_agents": get("Nazario", "unseen", "spam_skips_agents"),
        "nigerian_unseen_spam_recall": get("Nigerian_Fraud", "unseen", "spam_recall"),
        "nigerian_unseen_spam_skips_agents": get("Nigerian_Fraud", "unseen", "spam_skips_agents"),
    }


# --- grid + selection -------------------------------------------------------------------------


def _groups(exp: Experiment) -> dict[str, list[dict[str, Any]]]:
    """Grid points grouped by their TF-IDF overrides (one featurizer fit per group)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for params in exp.points():
        groups.setdefault(params_key(split_params(params)[0]), []).append(params)
    return groups


Fitted = dict[str, tuple[Featurizer, Any]]
"""TF-IDF-override key -> (featurizer fitted on all of train, transformed train matrix)."""


def run_grid(
    suite: Suite, exp: Experiment, cache: SplitCache
) -> tuple[list[dict[str, Any]], Fitted]:
    """Score every grid point on val_sel (always recorded, whatever the selection method)."""
    tr, in_tr = cache.rows("train", exp.feature_set)
    sel, in_sel = cache.rows("val_sel", exp.feature_set)
    y_tr, y_sel = tr["label"].to_numpy(), sel["label"].to_numpy()
    results, fitted = [], {}
    for key, points in _groups(exp).items():
        cfg = suite.config(exp, points[0])
        log.info("[%s] fitting featurizer %s on %d rows", exp.name, key, len(tr))
        feat = Featurizer(exp.feature_set, cfg.tfidf, exp.svd_components, cfg.seed)
        x_tr = feat.fit_transform(in_tr)
        x_sel = feat.transform(in_sel)
        fitted[key] = (feat, x_tr)
        for params in points:
            model_params = suite.config(exp, params).model
            est = make_estimator(exp.family, model_params, cfg.seed).fit(x_tr, y_tr)
            p = np.asarray(est.predict_proba(x_sel)[:, 1])
            r = {
                "params": params,
                "spam_recall_at_fpr_1pct": spam_recall_at_fpr(y_sel, p),
                "macro_f1": float(f1_score(y_sel, (p >= 0.5).astype(int), average="macro")),
                "train_macro_f1": float(f1_score(y_tr, est.predict(x_tr), average="macro")),
            }
            log.info(
                "[%s] %s -> val_sel recall@FPR1%% %.4f, macro-F1 %.4f",
                exp.name, params, r["spam_recall_at_fpr_1pct"], r["macro_f1"],
            )  # fmt: skip
            results.append(r)
    return results, fitted


def source_cv(suite: Suite, exp: Experiment, cache: SplitCache) -> dict[str, dict[str, Any]]:
    """Leave-one-source-out CV on the **train split only** (no val_sel rows are used).

    For each source S and grid point: fit on train minus S, predict train rows of S (threshold
    0.5, uncalibrated). Predictions are pooled over all sources, so each train row is predicted
    by a model that never saw its source. Returns params_key -> pooled scores.
    """
    tr, _ = cache.rows("train", exp.feature_set)
    y = tr["label"].to_numpy()
    preds = {params_key(p): np.zeros(len(tr), dtype=int) for p in exp.points()}
    for src in sorted(tr["source"].unique()):
        out_mask = (tr["source"] == src).to_numpy()
        tr_in, in_in = cache.rows(
            "train", exp.feature_set, (cache.frames["train"]["source"] != src).to_numpy()
        )
        _, in_out = cache.rows(
            "train", exp.feature_set, (cache.frames["train"]["source"] == src).to_numpy()
        )
        for key, points in _groups(exp).items():
            cfg = suite.config(exp, points[0])
            log.info("[%s] source-CV: hold out %s, featurizer %s", exp.name, src, key)
            feat = Featurizer(exp.feature_set, cfg.tfidf, exp.svd_components, cfg.seed)
            x_in = feat.fit_transform(in_in)
            x_out = feat.transform(in_out)
            for params in points:
                est = make_estimator(exp.family, suite.config(exp, params).model, cfg.seed)
                est.fit(x_in, tr_in["label"].to_numpy())
                preds[params_key(params)][out_mask] = est.predict(x_out)
    out = {}
    for key, pred in preds.items():
        m = label_metrics(y, pred)
        out[key] = {
            "source_cv_macro_f1": m["macro_f1"],
            "source_cv_spam_f1": m["per_class"]["spam"]["f1"],
            "source_cv_spam_recall": m["per_class"]["spam"]["recall"],
        }
        log.info("[%s] source-CV %s -> pooled macro-F1 %.4f", exp.name, key, m["macro_f1"])
    return out


def select(results: list[dict[str, Any]], method: str = "val_sel") -> dict[str, Any]:
    if method == "source_cv":
        return max(results, key=lambda r: (r["source_cv_macro_f1"], r["macro_f1"]))
    return max(results, key=lambda r: (r["spam_recall_at_fpr_1pct"], r["macro_f1"]))


def evaluate_pipeline(pipe: Pipeline, cache: SplitCache) -> dict[str, Any]:
    sel, in_sel = cache.rows("val_sel", pipe.cfg.feature_set)
    return classification_metrics(
        sel["label"].to_numpy(), pipe.p_spam(in_sel), sources=sel["source"].tolist()
    )
