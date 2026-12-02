"""Feature analysis (ML.md §8; TASKS ML-9): coefficients, permutation importance, ablations.

- LR: the largest coefficients toward spam and toward legitimate (tokens and structured features).
  Tokens are TF-IDF columns and structured features are MaxAbs-scaled, so both live on a 0..1-ish
  scale, but a coefficient is still per unit of the feature, not a share of the decision.
- RF: permutation importance on val_sel (drop in macro-F1 when one column is shuffled), with the
  impurity importance alongside for comparison.
- Ablation: refit the whole pipeline with one structured-feature group zeroed (a constant column
  carries no information, so this equals dropping it) and report the change on val_sel.

Uses train, val_cal and val_sel only.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from sklearn.inspection import permutation_importance
from sklearn.metrics import f1_score

from ml.features.vector import STRUCTURED_GROUPS, STRUCTURED_NAMES
from ml.inference.sklearn_predictor import _token_display
from ml.models.experiments import SplitCache, evaluate_pipeline, fit_pipeline
from ml.models.featurize import ModelInputs
from ml.models.train import TrainConfig

log = logging.getLogger("ml.feature_analysis")

TOP_K = 30
GROUPS = ("url", "sender", "structure", "lexicon")
ALL_STRUCTURED = "all structured"


def feature_ref(name: str) -> dict[str, str]:
    """Featurizer column → display name and group (``text`` for tokens)."""
    if name.startswith("token:"):
        return {
            "name": name,
            "display": _token_display(name).removeprefix("token:"),
            "group": "text",
        }
    return {"name": name, "display": name, "group": STRUCTURED_GROUPS.get(name, "other")}


def top_coefficients(names: list[str], coef: np.ndarray, k: int = TOP_K) -> dict[str, Any]:
    """Top-k weights toward spam (largest positive) and legitimate (most negative)."""
    w = np.asarray(coef, dtype=np.float64).ravel()
    if len(names) != len(w):
        raise ValueError(f"{len(names)} names for {len(w)} coefficients")
    order = np.argsort(w)

    def rows(idx: np.ndarray) -> list[dict[str, Any]]:
        return [{**feature_ref(names[i]), "weight": float(w[i])} for i in idx]

    pos = order[::-1][:k]
    neg = order[:k]
    out: dict[str, Any] = {
        "spam": rows(pos[w[pos] > 0]),
        "legitimate": rows(neg[w[neg] < 0]),
        "n_features": len(w),
    }
    struct = [i for i, n in enumerate(names) if n in STRUCTURED_GROUPS]
    if struct:
        out["structured"] = sorted(rows(np.array(struct)), key=lambda r: -abs(r["weight"]))
    return out


def rf_importance(
    model: Any,
    x: np.ndarray,
    y: np.ndarray,
    names: list[str],
    *,
    n_repeats: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """Permutation importance (macro-F1 drop) on held-back rows, plus impurity importance."""
    pi = permutation_importance(
        model, x, y, scoring="f1_macro", n_repeats=n_repeats, random_state=seed, n_jobs=-1
    )
    impurity = np.asarray(model.feature_importances_)
    rows = [
        {
            **feature_ref(n),
            "permutation_mean": float(pi.importances_mean[i]),
            "permutation_std": float(pi.importances_std[i]),
            "impurity": float(impurity[i]),
        }
        for i, n in enumerate(names)
    ]
    pred = model.predict(x)
    return {
        "scoring": "macro_f1",
        "n_repeats": n_repeats,
        "n_rows": len(y),
        "baseline_macro_f1": float(f1_score(y, pred, average="macro")),
        "features": sorted(rows, key=lambda r: -r["permutation_mean"]),
    }


def zero_groups(cache: SplitCache, groups: tuple[str, ...]) -> SplitCache:
    """A copy of ``cache`` whose structured columns in ``groups`` are all zero."""
    cols = [i for i, n in enumerate(STRUCTURED_NAMES) if STRUCTURED_GROUPS[n] in groups]
    inputs = {}
    for split, inp in cache.inputs.items():
        struct = None
        if inp.struct is not None:
            struct = inp.struct.copy()
            struct[:, cols] = 0
        inputs[split] = ModelInputs(texts=inp.texts, struct=struct)
    return SplitCache(cache.frames, inputs)


def _scores(m: dict[str, Any]) -> dict[str, float | None]:
    return {
        "macro_f1": m["macro_f1"],
        "spam_recall": m["per_class"]["spam"]["recall"],
        "spam_recall_at_fpr_1pct": m["spam_recall_at_fpr_1pct"],
        "fpr_legitimate": m["fpr_legitimate"],
    }


def _delta(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def ablation(cfg: TrainConfig, cache: SplitCache, name: str) -> dict[str, Any]:
    """Refit with each structured group zeroed (and, for ``combined``, all of them)."""
    if cfg.feature_set not in ("combined", "metadata"):
        raise ValueError("ablation needs structured features (combined or metadata)")
    base = _scores(evaluate_pipeline(fit_pipeline(cfg, cache), cache))
    drops: list[tuple[str, tuple[str, ...]]] = [(g, (g,)) for g in GROUPS]
    if cfg.feature_set == "combined":
        drops.append((ALL_STRUCTURED, GROUPS))
    rows = []
    for label, groups in drops:
        s = _scores(evaluate_pipeline(fit_pipeline(cfg, zero_groups(cache, groups)), cache))
        log.info(
            "[%s] without %s: macro-F1 %.4f (base %.4f)",
            name,
            label,
            s["macro_f1"],
            base["macro_f1"],
        )
        rows.append(
            {
                "dropped": label,
                "n_features": sum(STRUCTURED_GROUPS[n] in groups for n in STRUCTURED_NAMES),
                **s,
                **{f"delta_{k}": _delta(s[k], base[k]) for k in s},
            }
        )
    return {"name": name, "feature_set": cfg.feature_set, "baseline": base, "drops": rows}
