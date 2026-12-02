"""Model families and the feature sets each may use (ML.md §5)."""

from __future__ import annotations

from typing import Any

from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB

ALLOWED: dict[str, tuple[str, ...]] = {
    "logreg": ("text", "combined"),
    "mnb": ("text",),
    "random_forest": ("metadata", "combined"),
}


def check_family(family: str, feature_set: str, svd_components: int | None) -> None:
    if family not in ALLOWED:
        raise ValueError(f"unknown family {family!r}; expected one of {sorted(ALLOWED)}")
    if feature_set not in ALLOWED[family]:
        raise ValueError(f"{family} supports feature sets {ALLOWED[family]}, not {feature_set!r}")
    if family == "random_forest" and feature_set == "combined" and not svd_components:
        raise ValueError("random_forest + combined needs svd_components (ML.md §5)")
    if family != "random_forest" and svd_components:
        raise ValueError("svd_components is only used with random_forest")


def make_estimator(family: str, params: dict[str, Any], seed: int) -> Any:
    if family == "logreg":
        return LogisticRegression(
            C=params.get("C", 1.0),
            max_iter=params.get("max_iter", 2000),
            solver="liblinear",
            random_state=seed,
        )
    if family == "mnb":
        return MultinomialNB(alpha=params.get("alpha", 1.0))
    if family == "random_forest":
        return RandomForestClassifier(
            n_estimators=params.get("n_estimators", 300),
            max_depth=params.get("max_depth"),
            min_samples_leaf=params.get("min_samples_leaf", 1),
            n_jobs=-1,
            random_state=seed,
        )
    raise ValueError(f"unknown family {family!r}")
