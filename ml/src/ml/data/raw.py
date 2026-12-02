"""Raw dataset access (ML.md §2): source registry, uniform loading, file hashes.

The raw CSVs come from Kaggle ``naserabdullahalam/phishing-email-dataset`` and live in
``data/raw/`` (gitignored). ML-0 inspects them; ML-1 (``prepare_data``) builds on the same loader.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

KAGGLE_DATASET = "naserabdullahalam/phishing-email-dataset"

#: Per-source corpora, in the file names the Kaggle dataset uses (note "SpamAssasin").
SOURCES: tuple[str, ...] = (
    "CEAS_08",
    "Enron",
    "Ling",
    "Nazario",
    "Nigerian_Fraud",
    "SpamAssasin",
)

#: The pre-merged file. Its text is already lowercased and stripped, and it has no source column.
COMBINED = "phishing_email"

#: Columns every loaded source frame has. Missing columns are filled with ``pd.NA``.
CANONICAL_COLUMNS: tuple[str, ...] = (
    "source",
    "sender",
    "receiver",
    "date",
    "subject",
    "body",
    "urls",
    "label",
)

#: Columns that may be absent from a source file (``source`` is added by the loader).
OPTIONAL_COLUMNS: tuple[str, ...] = ("sender", "receiver", "date", "subject", "urls")


@dataclass(frozen=True)
class SourceFrame:
    """A loaded source plus which canonical columns were really present in the file."""

    name: str
    frame: pd.DataFrame
    present_columns: frozenset[str]


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def load_source(raw_dir: Path, name: str) -> SourceFrame:
    """Load one per-source CSV into the canonical column layout.

    Values are kept exactly as in the file (no cleaning). ``label`` must be 0/1.
    """
    path = raw_dir / f"{name}.csv"
    df = pd.read_csv(path, dtype={"label": "int64"}, keep_default_na=True)
    if "body" not in df.columns or "label" not in df.columns:
        raise ValueError(
            f"{path.name}: expected 'body' and 'label' columns, got {list(df.columns)}"
        )
    bad = set(df["label"].unique()) - {0, 1}
    if bad:
        raise ValueError(f"{path.name}: unexpected label values {sorted(bad)}")
    present = frozenset(c for c in CANONICAL_COLUMNS if c in df.columns) | {"source"}
    for column in OPTIONAL_COLUMNS:
        if column not in df.columns:
            df[column] = pd.NA
    df["source"] = name
    return SourceFrame(name=name, frame=df[list(CANONICAL_COLUMNS)], present_columns=present)


def load_all_sources(raw_dir: Path) -> list[SourceFrame]:
    return [load_source(raw_dir, name) for name in SOURCES]


def load_combined(raw_dir: Path) -> pd.DataFrame:
    return pd.read_csv(raw_dir / f"{COMBINED}.csv", dtype={"label": "int64"})


def build_manifest(raw_dir: Path) -> dict[str, Any]:
    """SHA-256, size and row count of every raw CSV (ML.md §2)."""
    files: dict[str, Any] = {}
    for path in sorted(raw_dir.glob("*.csv")):
        rows = len(pd.read_csv(path, usecols=["label"]))
        files[path.name] = {
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "rows": rows,
        }
    return {"dataset": KAGGLE_DATASET, "files": files}


def write_manifest(raw_dir: Path) -> dict[str, Any]:
    manifest = build_manifest(raw_dir)
    (raw_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
