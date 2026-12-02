"""Predictor for scikit-learn artifacts: logreg / mnb / random_forest (ML.md §10-§11).

``relevant_features`` (at most 10, toward the predicted label):
- logreg: largest ``coef * value`` over tokens and structured features present in the email.
- mnb: largest ``(log P(term|spam) - log P(term|legit)) * tf-idf`` over tokens present.
- random_forest: no per-email attribution; the structured features that are non-zero in this
  email, with ``contribution=None`` (ML.md §11).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import yaml

from contracts import EmailFeatures, EmailInput, MLPrediction, ModelInfo, RelevantFeature
from ml.features.structured import extract_features
from ml.features.text import TfidfConfig, tfidf_text_raw
from ml.features.vector import STRUCTURED_GROUPS, STRUCTURED_NAMES, structured_vector_raw
from ml.models.featurize import Featurizer, ModelInputs

TOP_K = 10


# Placeholders written by `strip_artefacts` (data/clean.py); shown by what they stand for.
_PLACEHOLDER_DISPLAY = {"zzurl": "[link]", "zzemail": "[email address]"}


def _token_display(name: str) -> str:
    words = name.removeprefix("token:").split(" ")
    return "token:" + " ".join(_PLACEHOLDER_DISPLAY.get(w, w) for w in words)


def _feature_ref(name: str, value: float) -> tuple[str, str, str | float | bool]:
    """(display name, RelevantFeature.source, value) for a featurizer column name."""
    if name.startswith("token:"):
        return _token_display(name), "text", round(value, 4)
    group = STRUCTURED_GROUPS[name]
    return f"{group}:{name}", "text" if group == "lexicon" else group, round(value, 4)


class SklearnPredictor:
    def __init__(self, model_dir: str | Path) -> None:
        d = Path(model_dir)
        self._info = ModelInfo.model_validate_json((d / "model_info.json").read_text())
        cfg = yaml.safe_load((d / "config.yaml").read_text())
        self._tfidf = TfidfConfig(**cfg["tfidf"])
        self._model: Any = joblib.load(d / "model.joblib")
        self._calibrator: Any = joblib.load(d / "calibrator.joblib")
        if (d / "featurizer.joblib").is_file():
            self._featurizer: Featurizer = joblib.load(d / "featurizer.joblib")
        else:  # ML-3 artifacts: text-only LR with a bare vectorizer
            self._featurizer = Featurizer("text", self._tfidf)
            self._featurizer.vectorizer = joblib.load(d / "vectorizer.joblib")
        self._names = np.array(self._featurizer.feature_names())
        self._weights = self._attribution_weights()

    def _attribution_weights(self) -> np.ndarray | None:
        if self._info.family == "logreg":
            return np.asarray(self._model.coef_).ravel()
        if self._info.family == "mnb":
            lp = np.asarray(self._model.feature_log_prob_)
            return np.asarray(lp[1] - lp[0])
        return None

    def info(self) -> ModelInfo:
        return self._info

    def extract_features(self, email: EmailInput) -> EmailFeatures:
        return extract_features(email)

    def predict(self, email: EmailInput) -> MLPrediction:
        start = time.perf_counter()
        f = self._featurizer
        struct = (
            structured_vector_raw(email.subject, email.body, email.sender, self._tfidf.max_chars)
            if f.uses_struct
            else None
        )
        inputs = ModelInputs(
            texts=[tfidf_text_raw(email.subject, email.body, self._tfidf)] if f.uses_text else None,
            struct=struct[None, :] if struct is not None else None,
        )
        x = f.transform(inputs)
        p_spam = float(self._calibrator.predict_proba(x)[0, 1])
        label = "spam" if p_spam >= 0.5 else "legitimate"
        return MLPrediction(
            label=label,
            confidence=p_spam if label == "spam" else 1 - p_spam,
            probabilities={"spam": p_spam, "legitimate": 1 - p_spam},
            model_version=self._info.model_version,
            relevant_features=self._relevant(x, struct, toward_spam=label == "spam"),
            latency_ms=(time.perf_counter() - start) * 1000,
        )

    def _relevant(
        self, x: Any, struct: np.ndarray | None, *, toward_spam: bool
    ) -> list[RelevantFeature]:
        if self._weights is None:  # random_forest: structured features present, unattributed
            if struct is None:
                return []
            return [
                RelevantFeature(name=n, value=v, contribution=None, source=src)
                for n, src, v in (
                    _feature_ref(name, float(val))
                    for name, val in zip(STRUCTURED_NAMES, struct, strict=True)
                    if val != 0
                )
            ][:TOP_K]
        row = x.tocsr()
        idx, vals = row.indices, row.data
        contrib = vals * self._weights[idx] * (1.0 if toward_spam else -1.0)
        raw = dict(zip(STRUCTURED_NAMES, struct, strict=True)) if struct is not None else {}
        out = []
        for i in np.argsort(-contrib)[:TOP_K]:
            if contrib[i] <= 0:
                break
            name = str(self._names[idx[i]])
            shown = float(raw[name]) if name in raw else float(vals[i])  # unscaled value
            display, src, value = _feature_ref(name, shown)
            out.append(
                RelevantFeature(
                    name=display,
                    value=value,
                    contribution=round(float(contrib[i]), 4),
                    source=src,
                )
            )
        return out
