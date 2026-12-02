"""Final test report and error analysis (ML.md §7.4, §9; TASKS ML-10).

Pure functions over arrays and frames: no file or split access here. ``ml.scripts.final_test`` is
the only caller that feeds them test-split rows.

Error categories are assigned by simple rules (:func:`categorise`), not by hand. ML.md §9 asks for
a manual annotation pass; the file says ``category_method: "rules"`` until that has been done.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from ml.eval.metrics import classification_metrics

SCHEMA_VERSION = 1
TEXT_CHARS = 500  # ML.md §9: bodies truncated to 500 characters
SUBJECT_CHARS = 200
MAX_PER_KIND = 50
RELIABILITY_BINS = 10

# Keys copied from the artifact's val_sel metrics so the page can show validation next to test.
VALIDATION_KEYS = (
    "accuracy", "macro_f1", "per_class", "roc_auc", "pr_auc", "fpr_legitimate", "fnr_spam",
    "spam_recall_at_fpr_1pct", "brier",
)  # fmt: skip

CATEGORIES = (
    "very short body",
    "link-only",
    "non-English or encoded text",
    "marketing / newsletter",
    "other",
)

_URL = re.compile(r"https?://|www\.|\bzzurl\b", re.IGNORECASE)
_MARKETING = re.compile(
    r"\b(unsubscribe|newsletter|opt[- ]?out|mailing list|special offer|promotion|% off|"
    r"click here|subscribe)\b",
    re.IGNORECASE,
)


def categorise(subject: str, body: str) -> str:
    """One rule-based category per misclassified email; first matching rule wins."""
    words = body.split()
    if len(words) < 15:
        return "very short body"
    if len(words) < 40 and _URL.search(body):
        return "link-only"
    letters = [c for c in body if c.isalpha()]
    if letters and sum(c.isascii() for c in letters) / len(letters) < 0.8:
        return "non-English or encoded text"
    if _MARKETING.search(f"{subject}\n{body}"):
        return "marketing / newsletter"
    return "other"


def reliability(
    y_true: ArrayLike, p_spam: ArrayLike, bins: int = RELIABILITY_BINS
) -> list[dict[str, Any]]:
    """Equal-width reliability curve on P(spam); empty bins are left out."""
    y = np.asarray(y_true).astype(int)
    p = np.asarray(p_spam, dtype=np.float64)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.any():
            out.append(
                {
                    "bin_low": b / bins,
                    "bin_high": (b + 1) / bins,
                    "n": int(m.sum()),
                    "mean_p_spam": float(p[m].mean()),
                    "frac_spam": float(y[m].mean()),
                }
            )
    return out


def by_source(
    y_true: ArrayLike, p_spam: ArrayLike, sources: Sequence[str], threshold: float = 0.5
) -> list[dict[str, Any]]:
    """Per source corpus: counts, accuracy, FPR on its legitimate mail, FNR on its spam."""
    y = np.asarray(y_true).astype(int)
    pred = (np.asarray(p_spam, dtype=np.float64) >= threshold).astype(int)
    src = np.asarray(sources)
    rows = []
    for s in sorted(set(src.tolist())):
        m = src == s
        legit, spam = m & (y == 0), m & (y == 1)
        rows.append(
            {
                "source": s,
                "n": int(m.sum()),
                "n_legitimate": int(legit.sum()),
                "n_spam": int(spam.sum()),
                "accuracy": float((pred[m] == y[m]).mean()),
                "fpr": float(pred[legit].mean()) if legit.any() else None,
                "fnr": float((pred[spam] == 0).mean()) if spam.any() else None,
                "errors": int((pred[m] != y[m]).sum()),
            }
        )
    return rows


def routing(y_true: ArrayLike, p_spam: ArrayLike, t_legit: float) -> dict[str, Any]:
    """How the served threshold routes test emails (agents/orchestrator.route).

    An email skips the agents only when P(legit) ≥ ``t_legit``; everything else is investigated.
    """
    y = np.asarray(y_true).astype(int)
    p_legit = 1 - np.asarray(p_spam, dtype=np.float64)
    skip = p_legit >= t_legit
    spam = y == 1
    return {
        "routing_legit_threshold": t_legit,
        "routed_share": float((~skip).mean()) if len(y) else None,
        "n_routed": int((~skip).sum()),
        "spam_skip_rate": float(skip[spam].mean()) if spam.any() else None,
        "n_spam_skipped": int((skip & spam).sum()),
    }


def build_test_report(
    df: pd.DataFrame,
    p_spam: np.ndarray,
    *,
    model_info: dict[str, Any],
    metrics_val: dict[str, Any] | None,
    latency: dict[str, Any],
    served_path_check: dict[str, Any],
    provenance: dict[str, Any],
    threshold: float = 0.5,
) -> dict[str, Any]:
    """``test_report.json`` (ARCHITECTURE §4.5): one run of the served model on the test split."""
    y = df["label"].to_numpy()
    metrics = classification_metrics(y, p_spam, threshold=threshold, sources=df["source"].tolist())
    metrics.update(latency)
    return {
        "schema_version": SCHEMA_VERSION,
        "is_placeholder": False,
        "split": "test",
        **provenance,
        "model_version": model_info["model_version"],
        "family": model_info["family"],
        "feature_set": model_info["feature_set"],
        "trained_at": model_info.get("trained_at"),
        "model_git_sha": model_info.get("git_sha"),
        "n": len(df),
        "n_by_label": {
            "legitimate": int((y == 0).sum()),
            "spam": int((y == 1).sum()),
        },
        "metrics": metrics,
        "validation": (
            {k: metrics_val[k] for k in VALIDATION_KEYS if k in metrics_val}
            if metrics_val
            else None
        ),
        "by_source": by_source(y, p_spam, df["source"].tolist(), threshold),
        "routing": routing(y, p_spam, float(model_info["routing_legit_threshold"])),
        "reliability": reliability(y, p_spam),
        "served_path_check": served_path_check,
    }


def _truncate(text: object, n: int) -> str:
    s = text if isinstance(text, str) else ""
    return s if len(s) <= n else s[: n - 1] + "…"


def build_error_analysis(
    df: pd.DataFrame,
    p_spam: np.ndarray,
    *,
    model_version: str,
    provenance: dict[str, Any],
    seed: int,
    threshold: float = 0.5,
    max_per_kind: int = MAX_PER_KIND,
) -> dict[str, Any]:
    """``error_analysis.json`` (ML.md §9): category counts over all errors + a seeded sample."""
    y = df["label"].to_numpy().astype(int)
    p = np.asarray(p_spam, dtype=np.float64)
    pred = (p >= threshold).astype(int)
    cats = [
        categorise(s if isinstance(s, str) else "", b if isinstance(b, str) else "")
        for s, b in zip(df["subject_clean"], df["body_clean"], strict=True)
    ]
    kinds = {"false_positive": (y == 0) & (pred == 1), "false_negative": (y == 1) & (pred == 0)}
    rng = np.random.default_rng(seed)
    items: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    for kind, mask in kinds.items():
        idx = np.flatnonzero(mask)
        summary[kind] = {
            "count": int(idx.size),
            "by_source": dict(Counter(df["source"].iloc[idx].tolist()).most_common()),
            "by_category": dict(Counter(cats[i] for i in idx).most_common()),
        }
        picked = np.sort(rng.choice(idx, size=min(max_per_kind, idx.size), replace=False))
        for i in picked:
            pi = float(p[i])
            items.append(
                {
                    "id": str(df["row_hash"].iloc[i]),
                    "kind": kind,
                    "source": str(df["source"].iloc[i]),
                    "true_label": "spam" if y[i] else "legitimate",
                    "pred_label": "spam" if pred[i] else "legitimate",
                    "p_spam": pi,
                    "confidence": pi if pred[i] else 1 - pi,
                    "category": cats[i],
                    "subject": _truncate(df["subject_clean"].iloc[i], SUBJECT_CHARS),
                    "text": _truncate(df["body_clean"].iloc[i], TEXT_CHARS),
                }
            )
    return {
        "schema_version": SCHEMA_VERSION,
        "is_placeholder": False,
        "split": "test",
        **provenance,
        "model_version": model_version,
        "threshold": threshold,
        "seed": seed,
        "max_per_kind": max_per_kind,
        "category_method": "rules",
        "categories": list(CATEGORIES),
        "n": len(df),
        "summary": summary,
        "items": items,
    }
