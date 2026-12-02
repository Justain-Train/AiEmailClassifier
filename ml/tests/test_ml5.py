"""ML-5: structured vectors, feature sets, model families, grid + held-out evaluation."""

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from contracts import EmailInput, MLPrediction
from ml.features.text import TfidfConfig
from ml.features.vector import (
    STRUCTURED_NAMES,
    has_sender,
    structured_matrix,
    structured_vector,
)
from ml.inference import load_predictor
from ml.models.estimators import check_family
from ml.models.experiments import (
    Experiment,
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
from ml.models.featurize import Featurizer, make_inputs
from ml.models.train import TrainConfig, model_version, write_artifact

V = dict(zip(STRUCTURED_NAMES, range(len(STRUCTURED_NAMES)), strict=True))


# --- structured vector --------------------------------------------------------------------


def test_structured_vector_values() -> None:
    v = structured_vector(
        "URGENT verify",
        "Pay $5 at http://1.2.3.4/x and https://bit.ly/a now!!",
        "PayPal (paypal.com) <user77@evil.ru>",
        20_000,
    )
    assert v.dtype == np.float32 and v.shape == (len(STRUCTURED_NAMES),)
    assert v[V["has_ip_url"]] == 1 and v[V["has_shortener_url"]] == 1
    assert v[V["has_plain_http_url"]] == 1
    assert v[V["sender_display_mismatch"]] == 1 and v[V["sender_local_digits"]] == 1
    assert v[V["sender_freemail"]] == 0
    assert v[V["urgency_terms"]] >= 1 and v[V["credential_terms"]] >= 1
    assert v[V["money_terms"]] >= 1 and v[V["currency_log"]] > 0


def test_missing_sender_is_neutral_not_a_feature() -> None:
    none = structured_vector("hi", "hello there", None, 20_000)
    plain = structured_vector("hi", "hello there", "bob@corp.com", 20_000)
    sender_cols = [
        V[n] for n in ("sender_freemail", "sender_display_mismatch", "sender_local_digits")
    ]
    assert np.all(none[sender_cols] == 0)
    np.testing.assert_array_equal(none, plain)  # absence is indistinguishable from "all negative"


def test_body_length_uses_full_body_but_extraction_is_capped() -> None:
    long_body = "a " * 100 + "http://late.example.com"
    capped = structured_vector("", long_body, None, max_chars=50)
    assert capped[V["num_urls_log"]] == 0
    assert capped[V["body_len_log"]] == pytest.approx(np.log1p(len(long_body)))


def test_matrix_and_has_sender_handle_nan() -> None:
    df = pd.DataFrame(
        {"subject_clean": ["a", "b"], "body_clean": ["x", "y"], "sender": [np.nan, "a@b.com"]}
    )
    assert structured_matrix(df, 100).shape == (2, len(STRUCTURED_NAMES))
    assert has_sender(df).tolist() == [False, True]


# --- families and featurizer --------------------------------------------------------------


@pytest.mark.parametrize(
    ("family", "fs", "svd"),
    [("mnb", "combined", None), ("logreg", "metadata", None), ("random_forest", "combined", None),
     ("logreg", "text", 10), ("nope", "text", None)],
)  # fmt: skip
def test_invalid_family_feature_set_combinations(family: str, fs: str, svd: int | None) -> None:
    with pytest.raises(ValueError):
        check_family(family, fs, svd)


# --- synthetic multi-source data ------------------------------------------------------------

SOURCES = {  # source -> (has spam, has legit, has sender)
    "A": (True, True, True),
    "B": (True, True, False),
    "P": (True, False, True),  # phishing-only corpus
}
SPAM = ["win cash prize now", "verify your password urgent", "cheap meds online offer"]
HAM = ["meeting notes attached", "lunch tomorrow with the team", "quarterly report draft"]


def _frame(n_per: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for src, (spam, legit, sender) in SOURCES.items():
        labels = [1] * spam * n_per + [0] * legit * n_per
        for i, label in enumerate(labels):
            words = SPAM if label else HAM
            url = " http://10.0.0.1/login" if label and src == "P" else ""
            rows.append(
                {
                    "row_hash": f"{seed}-{src}-{i}",
                    "source": src,
                    "label": label,
                    "subject_clean": "hello",
                    "body_clean": " ".join(rng.choice(words, 3)) + url,
                    "sender": f"user{i}@x.com" if sender else None,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def splits() -> dict[str, pd.DataFrame]:
    return {"train": _frame(60, 1), "val_cal": _frame(30, 2), "val_sel": _frame(30, 3)}


@pytest.fixture(scope="module")
def suite() -> Suite:
    base = {"name": "b", "seed": 42, "tfidf": {"min_df": 1, "strip_artefacts": True}}
    return Suite(
        base=base,
        experiments=[
            Experiment("logreg", "text", {"C": [0.1, 1.0]}),
            Experiment("logreg", "combined", {"C": [1.0]}),
            Experiment("mnb", "text", {"alpha": [0.1, 1.0]}),
            Experiment("random_forest", "metadata", {"max_depth": [3]}, {"n_estimators": 10}),
            Experiment("random_forest", "combined", {"max_depth": [None]}, {"n_estimators": 10}, 5),
        ],
        version_tag="t",
    )


@pytest.fixture(scope="module")
def cache(splits: dict[str, pd.DataFrame], suite: Suite) -> SplitCache:
    e = suite.experiments[0]
    return SplitCache.build(splits, suite.config(e, e.points()[0]))


def test_featurizer_shapes(splits: dict[str, pd.DataFrame]) -> None:
    tf = TfidfConfig(min_df=1)
    df = splits["train"]
    for fs, svd in [("text", None), ("metadata", None), ("combined", None), ("combined", 4)]:
        feat = Featurizer(fs, tf, svd)
        x = feat.fit_transform(make_inputs(df, fs, tf))
        assert x.shape[0] == len(df) and x.shape[1] == len(feat.feature_names())


def test_metadata_rows_need_a_sender(cache: SplitCache) -> None:
    df, inp = cache.rows("val_sel", "metadata")
    assert set(df["source"]) == {"A", "P"} and inp.texts is None
    assert inp.struct is not None and len(inp.struct) == len(df)


def test_suite_rejects_big_grids(tmp_path: Path) -> None:
    (tmp_path / "base.yaml").write_text("name: b\n")
    (tmp_path / "s.yaml").write_text(
        "base: base.yaml\nexperiments:\n  - family: mnb\n    feature_set: text\n"
        "    grid: {alpha: [1,2,3,4,5,6,7,8,9,10,11,12,13]}\n"
    )
    with pytest.raises(ValueError, match="max 12"):
        Suite.from_yaml(tmp_path / "s.yaml")


@pytest.mark.parametrize("i", range(5))
def test_every_experiment_end_to_end(
    i: int, suite: Suite, cache: SplitCache, tmp_path: Path
) -> None:
    exp = suite.experiments[i]
    grid, fitted = run_grid(suite, exp, cache)
    assert len(grid) == len(exp.points())
    best = select(grid)
    feat, x_tr = fitted[params_key(split_params(best["params"])[0])]
    cfg = suite.config(exp, best["params"])
    pipe = fit_pipeline(cfg, cache, featurizer=feat, x_train=x_tr)
    m = evaluate_pipeline(pipe, cache)
    assert m["macro_f1"] > 0.9

    # artifact -> load_predictor -> predict works for every family
    manifest = tmp_path / "m.json"
    manifest.write_text('{"data_sha256": "d", "split_sha256": "s", "raw_files": {}}')
    now = datetime(2026, 1, 1, tzinfo=UTC)
    version = model_version(cfg, "abc1234", now)
    out = tmp_path / version
    write_artifact(pipe.as_trained_model(), m, out_dir=out, version=version, sha="abc1234",
                   trained_at=now, split_manifest=manifest)  # fmt: skip
    pred = load_predictor(out).predict(
        EmailInput(
            subject="hello",
            body="verify your password urgent http://10.0.0.1/login",
            sender="user1@x.com",
        )
    )
    MLPrediction.model_validate(pred.model_dump())
    assert pred.label == "spam"
    if cfg.family == "random_forest":
        assert all(f.contribution is None for f in pred.relevant_features)
    else:
        assert all((f.contribution or 0) > 0 for f in pred.relevant_features)


def test_held_out_sources_refit_without_source(suite: Suite, cache: SplitCache) -> None:
    exp = suite.experiments[0]
    cfg = suite.config(exp, {"C": 1.0})
    full = fit_pipeline(cfg, cache)
    rows, pooled = held_out_sources(cfg, cache, full)
    assert pooled["unseen"]["n"] == 150 and 0 <= pooled["unseen"]["spam_skips_agents"] <= 1
    assert set(pooled["unseen"]["per_class"]["spam"]) == {"precision", "recall", "f1", "support"}
    assert [r["source"] for r in rows] == ["A", "B", "P"]
    p = next(r for r in rows if r["source"] == "P")
    assert p["unseen"]["macro_f1"] is None and p["unseen"]["spam_recall"] is not None
    assert p["unseen"]["spam_precision"] is None  # undefined without legitimate rows
    a = next(r for r in rows if r["source"] == "A")
    assert a["unseen"]["spam_precision"] is not None and a["unseen"]["legit_f1"] is not None
    assert 0.0 <= p["unseen"]["spam_skips_agents"] <= 1.0
    s = held_out_summary(rows)
    assert s["mean_unseen_macro_f1"] is not None and s["nazario_unseen_spam_recall"] is None


def test_config_from_suite_keeps_base_tfidf(suite: Suite) -> None:
    cfg = suite.config(suite.experiments[4], {"max_depth": None})
    assert isinstance(cfg, TrainConfig)
    assert cfg.tfidf.strip_artefacts and cfg.svd_components == 5
    assert cfg.model == {"n_estimators": 10, "max_depth": None} and cfg.version_tag == "t"


# --- source-CV selection and TF-IDF grid params --------------------------------------------------


def test_split_params_and_config_overrides(suite: Suite) -> None:
    assert split_params({"C": 1.0, "tfidf.min_df": 5}) == ({"min_df": 5}, {"C": 1.0})
    exp = Experiment("logreg", "text", {"C": [1.0], "tfidf.min_df": [1, 2]}, tag="scv")
    cfg = suite.config(exp, {"C": 1.0, "tfidf.min_df": 2})
    assert cfg.tfidf.min_df == 2 and cfg.tfidf.strip_artefacts  # base tfidf kept
    assert cfg.model == {"C": 1.0} and cfg.version_tag == "t-scv"
    assert exp.name == "logreg-text-scv"


def test_unknown_selection_method_rejected() -> None:
    with pytest.raises(ValueError, match="selection"):
        Experiment("logreg", "text", {"C": [1.0]}, selection="test_split")


def test_source_cv_uses_train_only_and_selects(suite: Suite, cache: SplitCache) -> None:
    exp = Experiment(
        "logreg", "text", {"C": [0.1, 1.0], "tfidf.min_df": [1, 2]}, selection="source_cv"
    )
    grid, fitted = run_grid(suite, exp, cache)
    assert len(fitted) == 2  # one featurizer per TF-IDF setting
    scv = source_cv(suite, exp, cache)
    assert set(scv) == {params_key(p) for p in exp.points()}
    for g in grid:
        g.update(scv[params_key(g["params"])])
        assert 0.0 <= g["source_cv_macro_f1"] <= 1.0
    best = select(grid, "source_cv")
    assert best["source_cv_macro_f1"] == max(g["source_cv_macro_f1"] for g in grid)


def test_source_cv_never_touches_validation(
    suite: Suite, cache: SplitCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    original = SplitCache.rows

    def spy(self: SplitCache, split: str, *a: object, **k: object) -> object:
        seen.append(split)
        return original(self, split, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(SplitCache, "rows", spy)
    source_cv(suite, Experiment("mnb", "text", {"alpha": [1.0]}), cache)
    assert set(seen) == {"train"}
