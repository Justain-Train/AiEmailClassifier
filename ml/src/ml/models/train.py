"""LR + TF-IDF training, calibration and artifact writing (ML.md §5, §7, §10; TASKS ML-3).

Used by ``ml.scripts.train`` (the official, logged run) and by the training notebook, so both
produce the same model from the same config and seed. Never reads the test split.
"""

from __future__ import annotations

import json
import platform
import subprocess
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
import yaml
from scipy.sparse import csr_matrix
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression

from contracts import EmailInput, ModelInfo
from ml.data.clean import ARTEFACT_VERSION
from ml.data.splits import load_split
from ml.eval.metrics import choose_legit_threshold, classification_metrics
from ml.features.lexicons import LEXICON_VERSION
from ml.features.structured import FEATURES_VERSION
from ml.features.text import TfidfConfig, make_vectorizer, tfidf_text
from ml.features.vector import STRUCTURED_VERSION, has_sender
from ml.models.estimators import check_family, make_estimator
from ml.models.featurize import Featurizer, ModelInputs, make_inputs

REPO_ROOT = Path(__file__).resolve().parents[4]
PROCESSED_PATH = REPO_ROOT / "data" / "processed" / "emails_v1.parquet"
SPLIT_FILE = REPO_ROOT / "data" / "splits" / "v1.json"
SPLIT_MANIFEST = REPO_ROOT / "data" / "splits" / "v1.manifest.json"
MODELS_DIR = REPO_ROOT / "artifacts" / "models"
METRICS_DIR = REPO_ROOT / "artifacts" / "metrics"


@dataclass(frozen=True)
class TrainConfig:
    name: str
    family: str = "logreg"
    feature_set: str = "text"
    seed: int = 42
    train_fraction: float = 1.0
    tfidf: TfidfConfig = field(default_factory=TfidfConfig)
    model: dict[str, Any] = field(default_factory=lambda: {"C": 1.0, "max_iter": 2000})
    """Estimator hyperparameters (``ml.models.estimators.make_estimator``)."""
    svd_components: int | None = None
    """TF-IDF → SVD size; only for random_forest + combined (ML.md §5)."""
    calibration_method: str = "sigmoid"
    max_spam_skip_rate: float = 0.005
    """Routing target for T_legit (ML.md §7.3; proposed, confirm with Dev 2)."""
    version_tag: str = ""
    """Appended to model_version so two configs trained on the same day/commit don't collide."""

    def __post_init__(self) -> None:
        check_family(self.family, self.feature_set, self.svd_components)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> TrainConfig:
        return cls(
            **{k: v for k, v in raw.items() if k not in {"tfidf", "model"}},
            tfidf=TfidfConfig(**raw.get("tfidf", {})),
            model=dict(raw.get("model", {"C": 1.0, "max_iter": 2000})),
        )

    @classmethod
    def from_yaml(cls, path: str | Path) -> TrainConfig:
        return cls.from_dict(yaml.safe_load(Path(path).read_text()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- data ---------------------------------------------------------------------------------


def load_dev_splits(
    processed_path: Path = PROCESSED_PATH, split_file: Path = SPLIT_FILE
) -> dict[str, pd.DataFrame]:
    """train / val_cal / val_sel frames. The test split is never loaded here (ML.md §1)."""
    cols = ["row_hash", "source", "label", "subject_clean", "body_clean", "sender"]
    df = pd.read_parquet(processed_path, columns=cols)
    return {s: load_split(df, split_file, s) for s in ("train", "val_cal", "val_sel")}


def subsample(df: pd.DataFrame, fraction: float, seed: int) -> pd.DataFrame:
    """Stratified (label x source) subsample of the training rows (ML.md §7.2)."""
    if fraction >= 1.0:
        return df
    return (
        df.groupby(["label", "source"], group_keys=False)
        .sample(frac=fraction, random_state=seed)
        .reset_index(drop=True)
    )


def eval_rows(df: pd.DataFrame, feature_set: str) -> pd.DataFrame:
    """The ``metadata`` feature set runs only where a sender is present (ML.md §4.3)."""
    if feature_set != "metadata" or df.empty:
        return df
    return df.loc[has_sender(df)].reset_index(drop=True)


def texts(df: pd.DataFrame, cfg: TfidfConfig) -> list[str]:
    return [
        tfidf_text(s, b, cfg) for s, b in zip(df["subject_clean"], df["body_clean"], strict=True)
    ]


# --- training -----------------------------------------------------------------------------


@dataclass
class TrainedModel:
    config: TrainConfig
    featurizer: Featurizer
    model: Any
    calibrator: CalibratedClassifierCV
    routing_legit_threshold: float
    n_train: int

    def p_spam(self, df: pd.DataFrame) -> np.ndarray:
        x = self.featurizer.transform(make_inputs(df, self.config.feature_set, self.config.tfidf))
        return np.asarray(self.calibrator.predict_proba(x)[:, 1])


def fit_model(cfg: TrainConfig, inputs: ModelInputs, y: np.ndarray) -> tuple[Featurizer, Any]:
    feat = Featurizer(cfg.feature_set, cfg.tfidf, cfg.svd_components, cfg.seed)
    x = feat.fit_transform(inputs)
    est = make_estimator(cfg.family, cfg.model, cfg.seed)
    est.fit(x, y)
    return feat, est


def fit_vectorizer_and_model(
    cfg: TrainConfig, train: pd.DataFrame
) -> tuple[TfidfVectorizer, LogisticRegression, csr_matrix]:
    """Text-only LR, step by step (used by the training notebook)."""
    vec = make_vectorizer(cfg.tfidf)
    x = vec.fit_transform(texts(train, cfg.tfidf))
    clf = make_estimator("logreg", cfg.model, cfg.seed)
    clf.fit(x, train["label"].to_numpy())
    return vec, clf, x


def calibrate(cfg: TrainConfig, clf: Any, x_cal: Any, y_cal: np.ndarray) -> CalibratedClassifierCV:
    """Fit a calibrator on val_cal on top of the frozen, already-trained model."""
    cal = CalibratedClassifierCV(FrozenEstimator(clf), method=cfg.calibration_method)
    cal.fit(x_cal, y_cal)
    return cal


def train(cfg: TrainConfig, splits: dict[str, pd.DataFrame]) -> TrainedModel:
    fs = cfg.feature_set
    train_df = eval_rows(subsample(splits["train"], cfg.train_fraction, cfg.seed), fs)
    cal_df, sel_df = eval_rows(splits["val_cal"], fs), eval_rows(splits["val_sel"], fs)
    feat, est = fit_model(cfg, make_inputs(train_df, fs, cfg.tfidf), train_df["label"].to_numpy())
    cal = calibrate(
        cfg, est, feat.transform(make_inputs(cal_df, fs, cfg.tfidf)), cal_df["label"].to_numpy()
    )
    p_sel = np.asarray(cal.predict_proba(feat.transform(make_inputs(sel_df, fs, cfg.tfidf)))[:, 1])
    t_legit = choose_legit_threshold(sel_df["label"].to_numpy(), 1 - p_sel, cfg.max_spam_skip_rate)
    return TrainedModel(cfg, feat, est, cal, t_legit, len(train_df))


def evaluate(tm: TrainedModel, df: pd.DataFrame) -> dict[str, Any]:
    df = eval_rows(df, tm.config.feature_set)
    p = tm.p_spam(df)
    return classification_metrics(df["label"].to_numpy(), p, sources=df["source"].tolist())


# --- latency ------------------------------------------------------------------------------


def measure_latency(
    predictor: Any, df: pd.DataFrame, n: int = 1000, warmup: int = 20
) -> dict[str, float]:
    """p50/p95 single-email ``predict()`` latency on CPU (ML.md §6), in ms."""
    rows = df.head(n + warmup)
    senders = rows["sender"] if "sender" in rows else [None] * len(rows)
    emails = [
        EmailInput(subject=s, body=b, sender=snd if isinstance(snd, str) else None)
        for s, b, snd in zip(rows["subject_clean"], rows["body_clean"], senders, strict=True)
    ]
    for e in emails[:warmup]:
        predictor.predict(e)
    times = []
    for e in emails[warmup:]:
        t0 = time.perf_counter()
        predictor.predict(e)
        times.append((time.perf_counter() - t0) * 1000)
    return {
        "latency_ms_p50": float(np.percentile(times, 50)),
        "latency_ms_p95": float(np.percentile(times, 95)),
        "latency_n": len(times),
    }


# --- artifact -----------------------------------------------------------------------------


def git_sha() -> str:
    """Full HEAD SHA, with ``-dirty`` if the working tree has uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{sha}-dirty" if dirty else sha


def model_version(cfg: TrainConfig, sha: str, now: datetime) -> str:
    """``{family}-{feature_set}-{YYYYMMDD}-{git_sha7}[-{version_tag}]`` (ML.md §10)."""
    base = f"{cfg.family}-{cfg.feature_set}-{now:%Y%m%d}-{sha[:7]}"
    return f"{base}-{cfg.version_tag}" if cfg.version_tag else base


def write_artifact(
    tm: TrainedModel,
    metrics_val: dict[str, Any],
    *,
    out_dir: Path,
    version: str,
    sha: str,
    trained_at: datetime,
    split_manifest: Path = SPLIT_MANIFEST,
) -> ModelInfo:
    out_dir.mkdir(parents=True, exist_ok=False)
    manifest = json.loads(split_manifest.read_text())
    info = ModelInfo(
        model_version=version,
        family=tm.config.family,
        feature_set=tm.config.feature_set,
        labels=["legitimate", "spam"],
        trained_at=trained_at,
        git_sha=sha,
        data_sha256=manifest["data_sha256"],
        split_sha256=manifest["split_sha256"],
        routing_legit_threshold=tm.routing_legit_threshold,
    )
    joblib.dump(tm.model, out_dir / "model.joblib")
    joblib.dump(tm.featurizer, out_dir / "featurizer.joblib")
    joblib.dump(tm.calibrator, out_dir / "calibrator.joblib")
    (out_dir / "config.yaml").write_text(yaml.safe_dump(tm.config.to_dict(), sort_keys=False))
    (out_dir / "model_info.json").write_text(info.model_dump_json(indent=2))
    (out_dir / "metrics_val.json").write_text(json.dumps(metrics_val, indent=2))
    (out_dir / "data_manifest.json").write_text(
        json.dumps(
            {
                "split_sha256": manifest["split_sha256"],
                "data_sha256": manifest["data_sha256"],
                "raw_csv_sha256": manifest.get("raw_files"),
                "n_train": tm.n_train,
            },
            indent=2,
        )
    )
    (out_dir / "env.json").write_text(
        json.dumps(
            {
                "python": platform.python_version(),
                "sklearn": sklearn.__version__,
                "numpy": np.__version__,
                "pandas": pd.__version__,
                "features_version": FEATURES_VERSION,
                "lexicon_version": LEXICON_VERSION,
                "artefact_version": ARTEFACT_VERSION if tm.config.tfidf.strip_artefacts else None,
                "structured_version": STRUCTURED_VERSION,
            },
            indent=2,
        )
    )
    return info
