"""TF-IDF text input (ML.md §4.1). Lowercasing happens only here; agents get the original text."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from ml.data.clean import clean_text, strip_artefacts


@dataclass(frozen=True)
class TfidfConfig:
    ngram_min: int = 1
    ngram_max: int = 2
    min_df: int = 3
    max_features: int = 200_000
    sublinear_tf: bool = True
    max_chars: int = 20_000
    """Cap on subject+body length fed to the vectoriser (bodies reach 4.6 M chars; ML.md §3)."""
    strip_artefacts: bool = False
    """Remove corpus fingerprints before vectorising (ML-4; ``ml.data.clean.strip_artefacts``)."""


def tfidf_text(subject_clean: str, body_clean: str, cfg: TfidfConfig) -> str:
    """Model input from cleaned fields: subject + body, capped, optionally stripped, lowercased."""
    text = f"{subject_clean}\n{body_clean}"[: cfg.max_chars]
    if cfg.strip_artefacts:
        text = strip_artefacts(text)
    return text.lower()


def tfidf_text_raw(subject: str | None, body: str | None, cfg: TfidfConfig) -> str:
    """Same as ``tfidf_text`` for raw inference input: applies ML-1 cleaning first."""
    return tfidf_text(clean_text(subject), clean_text(body), cfg)


def make_vectorizer(cfg: TfidfConfig) -> TfidfVectorizer:
    return TfidfVectorizer(
        ngram_range=(cfg.ngram_min, cfg.ngram_max),
        min_df=cfg.min_df,
        max_features=cfg.max_features,
        sublinear_tf=cfg.sublinear_tf,
        lowercase=False,  # done in tfidf_text
        dtype=np.float32,
    )
