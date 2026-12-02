"""ML-7 training size and ML-9 feature analysis, on the synthetic multi-source data of test_ml5."""

import dataclasses

import numpy as np
import pytest
from test_ml5 import _frame

from ml.eval.feature_analysis import (
    ALL_STRUCTURED,
    GROUPS,
    ablation,
    feature_ref,
    rf_importance,
    top_coefficients,
    zero_groups,
)
from ml.features.text import TfidfConfig
from ml.features.vector import STRUCTURED_GROUPS, STRUCTURED_NAMES
from ml.models.estimators import make_estimator
from ml.models.experiments import SplitCache
from ml.models.featurize import Featurizer
from ml.models.train import TrainConfig
from ml.models.training_size import run_point, summarise, train_mask
from ml.scripts.training_size import seeds_for

TF = TfidfConfig(min_df=1, strip_artefacts=True)


@pytest.fixture(scope="module")
def cache() -> SplitCache:
    splits = {"train": _frame(80, 1), "val_cal": _frame(30, 2), "val_sel": _frame(30, 3)}
    return SplitCache.build(splits, TrainConfig(name="b", tfidf=TF))


def _cfg(family: str, fs: str, **model: object) -> TrainConfig:
    return TrainConfig(name="x", family=family, feature_set=fs, tfidf=TF, model=dict(model))


# --- ML-7 ---------------------------------------------------------------------------------


def test_train_mask_is_stratified_and_seeded(cache: SplitCache) -> None:
    df = cache.frames["train"]
    m = train_mask(cache, 0.25, 7)
    assert m.sum() == pytest.approx(0.25 * len(df), abs=len(df) * 0.03)
    sub = df[m]
    assert set(sub["source"]) == set(df["source"]) and set(sub["label"]) == {0, 1}
    assert (m == train_mask(cache, 0.25, 7)).all()
    assert not (m == train_mask(cache, 0.25, 8)).all()
    assert train_mask(cache, 1.0, 1).all()


def test_run_point_and_summary(cache: SplitCache) -> None:
    cfg = _cfg("logreg", "text", C=1.0)
    runs = [run_point("lr", dataclasses.replace(cfg, seed=s), cache, 0.5, s) for s in (1, 2)]
    runs.append(run_point("lr", cfg, cache, 1.0, 42))
    assert runs[0]["n_train"] < runs[2]["n_train"] == len(cache.frames["train"])
    assert 0 <= runs[0]["metrics"]["macro_f1"] <= 1 and "train_macro_f1" in runs[0]
    s = summarise(runs)
    assert [(r["train_fraction"], r["n_seeds"]) for r in s] == [(0.5, 2), (1.0, 1)]
    vals = [r["metrics"]["macro_f1"] for r in runs[:2]]
    assert s[0]["macro_f1"]["mean"] == pytest.approx(np.mean(vals))
    assert s[1]["macro_f1"]["std"] == 0


def test_deterministic_families_run_one_seed_at_full_size() -> None:
    assert seeds_for("logreg", 1.0, (1, 2, 3)) == (1,)
    assert seeds_for("logreg", 0.5, (1, 2, 3)) == (1, 2, 3)
    assert seeds_for("random_forest", 1.0, (1, 2, 3)) == (1, 2, 3)


# --- ML-9 ---------------------------------------------------------------------------------


def test_feature_ref_display() -> None:
    assert feature_ref("token:click zzurl") == {
        "name": "token:click zzurl",
        "display": "click [link]",
        "group": "text",
    }
    assert feature_ref("has_ip_url")["group"] == "url"


def test_top_coefficients() -> None:
    names = ["token:a", "token:b", "token:c", "has_ip_url"]
    out = top_coefficients(names, np.array([2.0, -3.0, 0.0, 0.5]), k=2)
    assert [r["display"] for r in out["spam"]] == ["a", "has_ip_url"]
    assert [r["display"] for r in out["legitimate"]] == ["b"]  # zero weight is neither side
    assert out["structured"] == [{**feature_ref("has_ip_url"), "weight": 0.5}]
    with pytest.raises(ValueError):
        top_coefficients(names, np.zeros(3))


def test_zero_groups_only_touches_that_group(cache: SplitCache) -> None:
    z = zero_groups(cache, ("url",))
    url = [i for i, n in enumerate(STRUCTURED_NAMES) if STRUCTURED_GROUPS[n] == "url"]
    other = [i for i in range(len(STRUCTURED_NAMES)) if i not in url]
    before, after = cache.inputs["train"].struct, z.inputs["train"].struct
    assert before is not None and after is not None
    assert (after[:, url] == 0).all() and (after[:, other] == before[:, other]).all()
    assert before[:, url].any()  # the original is untouched


def test_rf_importance(cache: SplitCache) -> None:
    sel, in_sel = cache.rows("val_sel", "metadata")
    tr, in_tr = cache.rows("train", "metadata")
    feat = Featurizer("metadata", TF)
    rf = make_estimator("random_forest", {"n_estimators": 20}, 0)
    rf.fit(feat.fit_transform(in_tr), tr["label"].to_numpy())
    out = rf_importance(
        rf, feat.transform(in_sel), sel["label"].to_numpy(), feat.feature_names(), n_repeats=2
    )
    assert len(out["features"]) == len(STRUCTURED_NAMES)
    means = [r["permutation_mean"] for r in out["features"]]
    assert means == sorted(means, reverse=True)
    assert sum(r["impurity"] for r in out["features"]) == pytest.approx(1.0)
    assert 0 <= out["baseline_macro_f1"] <= 1


def test_ablation_rows(cache: SplitCache) -> None:
    out = ablation(_cfg("logreg", "combined", C=1.0), cache, "lr")
    assert [r["dropped"] for r in out["drops"]] == [*GROUPS, ALL_STRUCTURED]
    assert out["drops"][-1]["n_features"] == len(STRUCTURED_NAMES)
    r = out["drops"][0]
    assert r["delta_macro_f1"] == pytest.approx(r["macro_f1"] - out["baseline"]["macro_f1"])
    rf = ablation(_cfg("random_forest", "metadata", n_estimators=10), cache, "rf")
    assert len(rf["drops"]) == len(GROUPS)
    with pytest.raises(ValueError):
        ablation(_cfg("logreg", "text"), cache, "x")


def test_reports_render() -> None:
    from ml.scripts import feature_analysis as fa
    from ml.scripts import training_size as ts

    s = summarise(
        [
            {
                "name": "lr", "family": "logreg", "feature_set": "text", "train_fraction": 1.0,
                "seed": 1, "n_train": 10, "train_macro_f1": 1.0,
                "metrics": {"macro_f1": 0.9, "spam_recall_at_fpr_1pct": 0.8, "fpr_legitimate": 0.1,
                            "per_class": {"spam": {"recall": 0.9, "f1": 0.9}}},
            }
        ]
    )  # fmt: skip
    assert "| lr | 100% |" in ts.render_report({"generated_at": "t", "summary": s})
    ref = feature_ref("token:a")
    doc = {
        "generated_at": "t",
        "coefficients": [
            {"model_version": "m", "spam": [{**ref, "weight": 1.0}], "legitimate": []}
        ],
        "permutation_importance": {
            "model_version": "rf", "n_rows": 5, "n_repeats": 2, "baseline_macro_f1": 0.5,
            "features": [{**ref, "permutation_mean": 0.1, "permutation_std": 0.0, "impurity": 0.2}],
        },
        "ablation": [],
        "figures": ["f.png"],
    }  # fmt: skip
    assert "RF permutation importance" in fa.render_report(doc)
