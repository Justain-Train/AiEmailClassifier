"""Corpus-leakage controls (ML.md §2.3, TASKS ML-4).

- ``source_probe``: within one class, how well can the model's text input identify the source
  corpus? Near-perfect accuracy means corpus artefacts are present.
- ``cross_source``: train with one source held out, evaluate on that source's ``val_sel`` rows,
  and compare with the model that saw it. The gap is the corpus-identity effect.

Only train and val_sel are used; the test split is never read.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score

from ml.eval.metrics import label_metrics
from ml.features.text import make_vectorizer
from ml.models.train import TrainConfig, texts

TEXT = "_model_text"


def with_text(df: pd.DataFrame, cfg: TrainConfig) -> pd.DataFrame:
    """Attach the model input text once, so repeated fits don't recompute stripping."""
    return df.assign(**{TEXT: texts(df, cfg.tfidf)})


def _fit(cfg: TrainConfig, train: pd.DataFrame, target: str) -> tuple[Any, LogisticRegression]:
    vec = make_vectorizer(cfg.tfidf)
    x = vec.fit_transform(train[TEXT])
    # liblinear (as in training) is binary-only; the source probe has up to 6 classes.
    solver = "liblinear" if train[target].nunique() <= 2 else "lbfgs"
    clf = LogisticRegression(
        C=cfg.model.get("C", 1.0),
        max_iter=cfg.model.get("max_iter", 2000),
        solver=solver,
        random_state=cfg.seed,
    )
    clf.fit(x, train[target].to_numpy())
    return vec, clf


def source_probe(
    cfg: TrainConfig, train: pd.DataFrame, evaluate: pd.DataFrame, label: int, top_k: int = 15
) -> dict[str, Any]:
    """Predict the source corpus from text within one class (0 = legitimate, 1 = spam)."""
    tr, ev = train[train["label"] == label], evaluate[evaluate["label"] == label]
    vec, clf = _fit(cfg, tr, "source")
    pred = clf.predict(vec.transform(ev[TEXT]))
    terms = vec.get_feature_names_out()
    coef = np.asarray(clf.coef_)
    top: dict[str, list[str]] = {}
    for i, src in enumerate(clf.classes_):
        c = coef[i] if coef.shape[0] > 1 else coef[0] * (1 if i else -1)
        top[str(src)] = [str(t) for t in terms[np.argsort(c)[-top_k:][::-1]]]
    return {
        "class": "spam" if label else "legitimate",
        "n_sources": len(clf.classes_),
        "accuracy": float((pred == ev["source"].to_numpy()).mean()),
        "macro_f1": float(f1_score(ev["source"], pred, average="macro")),
        "majority_baseline": float(ev["source"].value_counts(normalize=True).max()),
        "top_terms": top,
    }


def _source_scores(y: np.ndarray, pred: np.ndarray) -> dict[str, float | None]:
    """Per-source scores. Precision and F1 need both classes, so they are None otherwise."""
    spam, legit = y == 1, y == 0
    both = bool(spam.any() and legit.any())
    m = label_metrics(y, pred)
    s, g = m["per_class"]["spam"], m["per_class"]["legitimate"]
    return {
        "macro_f1": m["macro_f1"] if both else None,
        "spam_precision": s["precision"] if both else None,
        "spam_recall": s["recall"] if spam.any() else None,
        "spam_f1": s["f1"] if both else None,
        "legit_precision": g["precision"] if both else None,
        "legit_recall": g["recall"] if legit.any() else None,
        "legit_f1": g["f1"] if both else None,
        "fpr_legitimate": m["fpr_legitimate"],
    }


FitPredict = Callable[[pd.DataFrame, pd.DataFrame], np.ndarray]
"""(train rows, eval rows) -> predicted labels (0/1) for the eval rows."""


def text_lr_fit_predict(cfg: TrainConfig) -> FitPredict:
    """Text-only LR on precomputed ``TEXT`` columns (the ML-4 report's models)."""

    def fit_predict(train: pd.DataFrame, evaluate: pd.DataFrame) -> np.ndarray:
        vec, clf = _fit(cfg, train, "label")
        return np.asarray(clf.predict(vec.transform(evaluate[TEXT])))

    return fit_predict


def cross_source(
    fit_predict: FitPredict, train: pd.DataFrame, evaluate: pd.DataFrame
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Per source: scores on its eval rows from a model that saw it vs one trained without it.

    Also returns pooled metrics over all eval rows: *seen* = one model trained on everything,
    *unseen* = every row predicted by the model that never saw its source.
    """
    y_all = evaluate["label"].to_numpy()
    seen_pred = fit_predict(train, evaluate)
    unseen_all = np.zeros(len(evaluate), dtype=int)
    rows = []
    for src in sorted(evaluate["source"].unique()):
        mask = (evaluate["source"] == src).to_numpy()
        ev = evaluate.loc[mask]
        y = ev["label"].to_numpy()
        unseen_pred = fit_predict(train.loc[train["source"] != src], ev)
        unseen_all[mask] = unseen_pred
        rows.append(
            {
                "source": str(src),
                "n": len(ev),
                "n_spam": int(y.sum()),
                "seen": _source_scores(y, seen_pred[mask]),
                "unseen": _source_scores(y, unseen_pred),
            }
        )
    pooled = {"seen": label_metrics(y_all, seen_pred), "unseen": label_metrics(y_all, unseen_all)}
    return rows, pooled


def summarise(cross: list[dict[str, Any]]) -> dict[str, float | None]:
    """Mean unseen macro-F1 over two-class sources; unseen spam recall on phishing corpora."""
    two_class = [r["unseen"]["macro_f1"] for r in cross if r["unseen"]["macro_f1"] is not None]
    by = {r["source"]: r for r in cross}
    return {
        "mean_unseen_macro_f1": float(np.mean(two_class)) if two_class else None,
        "mean_seen_macro_f1": float(
            np.mean([r["seen"]["macro_f1"] for r in cross if r["seen"]["macro_f1"] is not None])
        ),
        "nazario_unseen_spam_recall": by["Nazario"]["unseen"]["spam_recall"]
        if "Nazario" in by
        else None,
        "nigerian_unseen_spam_recall": by["Nigerian_Fraud"]["unseen"]["spam_recall"]
        if "Nigerian_Fraud" in by
        else None,
    }
