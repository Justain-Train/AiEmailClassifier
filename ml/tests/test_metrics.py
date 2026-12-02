"""ML-3: metrics (ML.md §6) and routing threshold (ML.md §7.3)."""

import numpy as np
import pytest

from ml.eval.metrics import (
    choose_legit_threshold,
    classification_metrics,
    label_metrics,
    spam_recall_at_fpr,
)


def test_perfect_classifier() -> None:
    y = [0, 0, 1, 1]
    m = classification_metrics(y, [0.1, 0.2, 0.8, 0.9], sources=["a", "a", "b", "c"])
    assert m["accuracy"] == m["macro_f1"] == m["roc_auc"] == 1.0
    assert m["confusion_matrix"] == {"labels": ["legitimate", "spam"], "matrix": [[2, 0], [0, 2]]}
    assert m["fpr_legitimate"] == m["fnr_spam"] == 0.0
    assert m["fnr_by_source"] == {"b": {"fnr": 0.0, "n_spam": 1}, "c": {"fnr": 0.0, "n_spam": 1}}


def test_hand_computed_errors() -> None:
    # legit: 1 of 4 flagged; spam: 1 of 2 missed
    y = [0, 0, 0, 0, 1, 1]
    p = [0.1, 0.2, 0.3, 0.7, 0.9, 0.4]
    m = classification_metrics(y, p, sources=["x"] * 4 + ["n", "z"])
    spam = m["per_class"]["spam"]
    assert spam["precision"] == pytest.approx(0.5)
    assert spam["recall"] == pytest.approx(0.5)
    assert spam["support"] == 2
    assert m["fpr_legitimate"] == pytest.approx(0.25)
    assert m["fnr_spam"] == pytest.approx(0.5)
    assert m["fnr_by_source"]["z"]["fnr"] == 1.0
    assert m["confusion_matrix"]["matrix"] == [[3, 1], [1, 1]]


def test_recall_at_fpr() -> None:
    y = np.array([0] * 100 + [1] * 10)
    p = np.concatenate([np.linspace(0, 0.5, 100), np.linspace(0.45, 0.95, 10)])
    # Any threshold catching the 0.45 spam would let through >1% of legit, so recall < 1.
    r = spam_recall_at_fpr(y, p, 0.01)
    assert 0.8 <= r < 1.0
    assert spam_recall_at_fpr(y, p, 1.0) == 1.0


def test_legit_threshold_bounds_spam_skips() -> None:
    rng = np.random.default_rng(0)
    y = np.array([0] * 500 + [1] * 1000)
    p_legit = np.concatenate([rng.uniform(0.5, 1, 500), rng.uniform(0, 0.9, 1000)])
    t = choose_legit_threshold(y, p_legit, 0.005)
    skipped = ((p_legit >= t) & (y == 1)).sum()
    assert skipped <= 5
    # lowest such threshold: going just below admits more spam
    assert ((p_legit >= np.nextafter(t, 0) - 1e-9) & (y == 1)).sum() > 5


def test_legit_threshold_requires_spam() -> None:
    with pytest.raises(ValueError):
        choose_legit_threshold([0, 0], [0.9, 0.8])


def test_label_metrics_hand_computed() -> None:
    m = label_metrics([0, 0, 0, 0, 1, 1], [0, 0, 0, 1, 1, 0])
    assert m["per_class"]["spam"] == {"precision": 0.5, "recall": 0.5, "f1": 0.5, "support": 2}
    assert m["per_class"]["legitimate"]["recall"] == pytest.approx(0.75)
    assert m["fpr_legitimate"] == pytest.approx(0.25) and m["fnr_spam"] == pytest.approx(0.5)
    assert m["n"] == 6
