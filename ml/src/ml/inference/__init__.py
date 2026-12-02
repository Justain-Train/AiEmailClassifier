"""Inference interface (ML.md §11, ARCHITECTURE.md §3)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from contracts import EmailFeatures, EmailInput, MLPrediction, ModelInfo
from ml.inference.mock import MockPredictor
from ml.inference.sklearn_predictor import SklearnPredictor


class Predictor(Protocol):
    def predict(self, email: EmailInput) -> MLPrediction: ...
    def extract_features(self, email: EmailInput) -> EmailFeatures: ...
    def info(self) -> ModelInfo: ...


def load_predictor(model_dir: str | Path) -> Predictor:
    """Load a trained model artifact (e.g. ``artifacts/models/CURRENT``).

    Raises if none exists, so the backend refuses to start (ARCHITECTURE §10).
    """
    path = Path(model_dir)
    if not (path / "model_info.json").is_file():
        raise FileNotFoundError(f"no model artifact at {path} (missing model_info.json)")
    family = ModelInfo.model_validate_json((path / "model_info.json").read_text()).family
    if family not in ("logreg", "mnb", "random_forest"):
        raise ValueError(f"no loader for model family {family!r}")
    return SklearnPredictor(path)


__all__ = ["MockPredictor", "Predictor", "SklearnPredictor", "load_predictor"]
