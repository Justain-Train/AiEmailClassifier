"""Feature-set assembly (ML.md §4.3): text, metadata, or combined.

- ``text``: TF-IDF (optionally reduced by SVD).
- ``metadata``: structured features only (``ml.features.vector``).
- ``combined``: TF-IDF ⊕ MaxAbs-scaled structured features (sparse), or SVD(TF-IDF) ⊕ structured
  (dense) when ``svd_components`` is set (Random Forest; ML.md §5).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, hstack
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import MaxAbsScaler

from ml.features.text import TfidfConfig, make_vectorizer, tfidf_text
from ml.features.vector import STRUCTURED_NAMES, structured_matrix

FeatureSet = Literal["text", "metadata", "combined"]
FEATURE_SETS: tuple[FeatureSet, ...] = ("text", "metadata", "combined")


@dataclass
class ModelInputs:
    """Precomputed per-row inputs, so grids and hold-outs don't redo stripping/extraction."""

    texts: list[str] | None
    struct: np.ndarray | None

    def subset(self, mask: np.ndarray) -> ModelInputs:
        return self.take(np.flatnonzero(mask))

    def take(self, idx: np.ndarray) -> ModelInputs:
        return ModelInputs(
            texts=[self.texts[i] for i in idx] if self.texts is not None else None,
            struct=self.struct[idx] if self.struct is not None else None,
        )


def make_inputs(df: pd.DataFrame, feature_set: str, tfidf: TfidfConfig) -> ModelInputs:
    need_text = feature_set in ("text", "combined")
    need_struct = feature_set in ("metadata", "combined")
    return ModelInputs(
        texts=[
            tfidf_text(s, b, tfidf)
            for s, b in zip(df["subject_clean"], df["body_clean"], strict=True)
        ]
        if need_text
        else None,
        struct=structured_matrix(df, tfidf.max_chars) if need_struct else None,
    )


@dataclass
class Featurizer:
    feature_set: str
    tfidf: TfidfConfig
    svd_components: int | None = None
    seed: int = 42
    vectorizer: TfidfVectorizer | None = field(default=None, repr=False)
    scaler: MaxAbsScaler | None = field(default=None, repr=False)
    svd: TruncatedSVD | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.feature_set not in FEATURE_SETS:
            raise ValueError(f"unknown feature_set {self.feature_set!r}")

    @property
    def uses_text(self) -> bool:
        return self.feature_set in ("text", "combined")

    @property
    def uses_struct(self) -> bool:
        return self.feature_set in ("metadata", "combined")

    def fit_transform(self, inputs: ModelInputs) -> Any:
        if self.uses_text:
            self.vectorizer = make_vectorizer(self.tfidf)
            self.vectorizer.fit(inputs.texts)
            if self.svd_components:
                self.svd = TruncatedSVD(self.svd_components, random_state=self.seed)
                self.svd.fit(self.vectorizer.transform(inputs.texts))
        if self.uses_struct:
            self.scaler = MaxAbsScaler().fit(inputs.struct)
        return self.transform(inputs)

    def transform(self, inputs: ModelInputs) -> Any:
        parts: list[Any] = []
        if self.uses_text:
            assert self.vectorizer is not None and inputs.texts is not None
            x = self.vectorizer.transform(inputs.texts)
            parts.append(self.svd.transform(x) if self.svd is not None else x)
        if self.uses_struct:
            assert self.scaler is not None and inputs.struct is not None
            parts.append(self.scaler.transform(inputs.struct))
        if len(parts) == 1:
            return parts[0]
        if self.svd is not None:
            return np.hstack([np.asarray(p) for p in parts])
        return csr_matrix(hstack([parts[0], csr_matrix(parts[1])], format="csr"))

    def feature_names(self) -> list[str]:
        names: list[str] = []
        if self.uses_text:
            assert self.vectorizer is not None
            if self.svd is not None:
                names += [f"svd:{i}" for i in range(self.svd.n_components)]
            else:
                names += [f"token:{t}" for t in self.vectorizer.get_feature_names_out()]
        if self.uses_struct:
            names += list(STRUCTURED_NAMES)
        return names
