"""Classification metrics (ML.md §6). Positive class = spam (label 1).

``classification_metrics`` returns the ``metrics`` object of a run in ``model_comparison.json``
(ARCHITECTURE.md §4.5), plus extra keys (``brier``, ``fnr_by_source``, ``threshold``).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
    roc_curve,
)

LABELS = ("legitimate", "spam")


def spam_recall_at_fpr(y_true: ArrayLike, p_spam: ArrayLike, max_fpr: float = 0.01) -> float:
    """Highest spam recall reachable by thresholding P(spam) with FPR ≤ ``max_fpr`` (PRD D-3)."""
    fpr, tpr, _ = roc_curve(np.asarray(y_true), np.asarray(p_spam))
    ok = fpr <= max_fpr
    return float(tpr[ok].max()) if ok.any() else 0.0


def choose_legit_threshold(
    y_true: ArrayLike, p_legit: ArrayLike, max_spam_skip_rate: float = 0.005
) -> float:
    """Lowest ``T_legit`` with at most ``max_spam_skip_rate`` of spam at P(legit) >= T (ML.md §7.3).

    Emails predicted legitimate with P(legit) ≥ T skip the agents, so this bounds the share of
    spam the agents never see.
    """
    y = np.asarray(y_true)
    spam_p = np.sort(np.asarray(p_legit, dtype=np.float64)[y == 1])[::-1]
    if spam_p.size == 0:
        raise ValueError("no spam rows to choose a threshold from")
    allowed = math.floor(max_spam_skip_rate * spam_p.size)
    if allowed >= spam_p.size:
        return 0.0
    # Strictly above the (allowed+1)-th highest spam P(legit) → at most `allowed` spam pass.
    return float(min(np.nextafter(spam_p[allowed], np.inf), 1.0))


def _safe(fn: Any, *args: Any) -> float | None:
    try:
        return float(fn(*args))
    except ValueError:  # e.g. one class only
        return None


def classification_metrics(
    y_true: ArrayLike,
    p_spam: ArrayLike,
    *,
    threshold: float = 0.5,
    sources: Sequence[str] | None = None,
) -> dict[str, Any]:
    y = np.asarray(y_true).astype(int)
    p = np.asarray(p_spam, dtype=np.float64)
    pred: NDArray[np.int_] = (p >= threshold).astype(int)
    prec, rec, f1, sup = precision_recall_fscore_support(y, pred, labels=[0, 1], zero_division=0)
    cm = confusion_matrix(y, pred, labels=[0, 1])
    tn, fp, fn, tp = (int(v) for v in cm.ravel())
    out: dict[str, Any] = {
        "accuracy": float((pred == y).mean()),
        "macro_f1": float(np.mean(f1)),
        "per_class": {
            name: {
                "precision": float(prec[i]),
                "recall": float(rec[i]),
                "f1": float(f1[i]),
                "support": int(sup[i]),
            }
            for i, name in enumerate(LABELS)
        },
        "confusion_matrix": {"labels": list(LABELS), "matrix": cm.astype(int).tolist()},
        "roc_auc": _safe(roc_auc_score, y, p),
        "pr_auc": _safe(average_precision_score, y, p),
        "fpr_legitimate": fp / (fp + tn) if fp + tn else 0.0,
        "fnr_spam": fn / (fn + tp) if fn + tp else 0.0,
        "spam_recall_at_fpr_1pct": spam_recall_at_fpr(y, p) if 0 < y.sum() < len(y) else None,
        "brier": float(brier_score_loss(y, p)),
        "threshold": threshold,
    }
    if sources is not None:
        src = np.asarray(sources)
        by_source: dict[str, dict[str, float | int]] = {}
        for s in sorted(set(src[y == 1].tolist())):
            m = (src == s) & (y == 1)
            by_source[s] = {"fnr": float((pred[m] == 0).mean()), "n_spam": int(m.sum())}
        out["fnr_by_source"] = by_source
    return out


def label_metrics(y_true: ArrayLike, pred: ArrayLike) -> dict[str, Any]:
    """Precision / recall / F1 per class, macro-F1, accuracy, FPR, FNR from hard predictions."""
    y = np.asarray(y_true).astype(int)
    p = np.asarray(pred).astype(int)
    prec, rec, f1, sup = precision_recall_fscore_support(y, p, labels=[0, 1], zero_division=0)
    legit, spam = y == 0, y == 1
    return {
        "per_class": {
            name: {
                "precision": float(prec[i]),
                "recall": float(rec[i]),
                "f1": float(f1[i]),
                "support": int(sup[i]),
            }
            for i, name in enumerate(LABELS)
        },
        "macro_f1": float(np.mean(f1)),
        "accuracy": float((p == y).mean()) if len(y) else 0.0,
        "fpr_legitimate": float((p[legit] == 1).mean()) if legit.any() else None,
        "fnr_spam": float((p[spam] == 0).mean()) if spam.any() else None,
        "n": len(y),
    }
