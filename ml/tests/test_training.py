"""ML-3: train → artifact → load_predictor → predict, on synthetic data (no real dataset needed)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from contracts import EmailInput, MLPrediction
from ml.features.text import TfidfConfig
from ml.inference import SklearnPredictor, load_predictor
from ml.models.train import (
    TrainConfig,
    evaluate,
    measure_latency,
    model_version,
    subsample,
    train,
    write_artifact,
)
from ml.scripts.train import update_comparison

SPAM = ["win cash prize now", "verify your password urgent", "cheap meds online offer"]
HAM = ["meeting notes attached", "lunch tomorrow with the team", "quarterly report draft"]


def _frame(n: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        label = i % 2
        words = SPAM if label else HAM
        body = " ".join(rng.choice(words, 3)) + f" filler{rng.integers(5)}"
        rows.append(
            {
                "row_hash": f"{seed}-{i}",
                "source": "S" if label else "H",
                "label": label,
                "subject_clean": "hello",
                "body_clean": body,
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def splits() -> dict[str, pd.DataFrame]:
    return {"train": _frame(200, 1), "val_cal": _frame(80, 2), "val_sel": _frame(80, 3)}


@pytest.fixture(scope="module")
def cfg() -> TrainConfig:
    return TrainConfig(name="t", tfidf=TfidfConfig(min_df=1))


def test_config_from_yaml_matches_repo_config() -> None:
    cfg = TrainConfig.from_yaml(Path(__file__).parents[1] / "configs" / "lr_text.yaml")
    assert cfg.family == "logreg" and cfg.feature_set == "text" and cfg.seed == 42
    assert cfg.tfidf.ngram_max == 2 and cfg.tfidf.min_df == 3


def test_config_rejects_unimplemented_family(tmp_path: Path) -> None:
    p = tmp_path / "c.yaml"
    p.write_text("name: x\nfamily: random_forest\n")
    with pytest.raises(ValueError):
        TrainConfig.from_yaml(p)


def test_subsample_is_stratified_and_seeded(splits: dict[str, pd.DataFrame]) -> None:
    a = subsample(splits["train"], 0.5, 7)
    assert len(a) == 100 and a["label"].mean() == 0.5
    assert a.equals(subsample(splits["train"], 0.5, 7))


def test_train_evaluate_artifact_roundtrip(
    tmp_path: Path, splits: dict[str, pd.DataFrame], cfg: TrainConfig
) -> None:
    tm = train(cfg, splits)
    m = evaluate(tm, splits["val_sel"])
    assert m["macro_f1"] > 0.9  # trivially separable synthetic data
    assert 0.0 <= tm.routing_legit_threshold <= 1.0

    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"data_sha256": "d", "split_sha256": "s", "raw_files": {}}))
    now = datetime(2026, 1, 2, tzinfo=UTC)
    version = model_version(cfg, "abcdef1234", now)
    assert version == "logreg-text-20260102-abcdef1"
    out = tmp_path / version
    info = write_artifact(
        tm, m, out_dir=out, version=version, sha="abcdef1234", trained_at=now,
        split_manifest=manifest,
    )  # fmt: skip
    expected = ["model.joblib", "featurizer.joblib", "calibrator.joblib", "config.yaml"]
    expected += ["model_info.json", "metrics_val.json", "data_manifest.json", "env.json"]
    for name in expected:
        assert (out / name).is_file(), name

    pred = load_predictor(out)
    assert isinstance(pred, SklearnPredictor)
    assert pred.info() == info
    spam = pred.predict(EmailInput(subject="hello", body="win cash prize now verify your password"))
    ham = pred.predict(EmailInput(body="meeting notes attached for the team"))
    for p in (spam, ham):
        MLPrediction.model_validate(p.model_dump())
        assert p.probabilities["spam"] + p.probabilities["legitimate"] == pytest.approx(1.0)
        assert all(f.contribution and f.contribution > 0 for f in p.relevant_features)
        assert all(f.name.startswith("token:") for f in p.relevant_features)
    assert spam.label == "spam" and ham.label == "legitimate"
    assert spam.model_version == version
    # sanity: missing optional fields and empty body are fine
    pred.predict(EmailInput(body=""))

    lat = measure_latency(pred, splits["val_sel"], n=20, warmup=2)
    assert lat["latency_n"] == 20 and lat["latency_ms_p95"] >= lat["latency_ms_p50"] > 0

    with pytest.raises(FileExistsError):  # artifacts are never overwritten
        write_artifact(tm, m, out_dir=out, version=version, sha="x", trained_at=now,
                       split_manifest=manifest)  # fmt: skip


def test_update_comparison_replaces_same_version_and_refuses_mixed_data(tmp_path: Path) -> None:
    path = tmp_path / "model_comparison.json"
    update_comparison(path, {"model_version": "a", "metrics": {"x": 1}}, "D")
    update_comparison(path, {"model_version": "b", "metrics": {}}, "D")
    update_comparison(path, {"model_version": "a", "metrics": {"x": 2}}, "D")
    doc = json.loads(path.read_text())
    assert doc["is_placeholder"] is False and doc["split"] == "validation"
    assert [r["model_version"] for r in doc["runs"]] == ["b", "a"]
    assert doc["runs"][1]["metrics"] == {"x": 2}
    with pytest.raises(ValueError):
        update_comparison(path, {"model_version": "c"}, "OTHER")
