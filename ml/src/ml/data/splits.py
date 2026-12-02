"""Cleaning pipeline, dedup and the train / val_cal / val_sel / test split (ML.md §3).

The test split is locked (ML.md §1): :func:`load_split` refuses ``"test"`` unless the caller
passes ``allow_test=True``, which only ``ml.scripts.final_test`` may do.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from ml.data.clean import clean_text, row_hash

Split = Literal["train", "val_cal", "val_sel", "test"]
SPLITS: tuple[Split, ...] = ("train", "val_cal", "val_sel", "test")

SEED = 42
TEST_FRACTION = 0.15
VAL_FRACTION = 0.15  # then halved into val_cal / val_sel

#: Columns of the processed table. ``subject``/``body`` are the original text (missing subject
#: becomes ""); ``*_clean`` are the normalised text that models use.
PROCESSED_COLUMNS: tuple[str, ...] = (
    "row_hash",
    "source",
    "label",
    "sender",
    "receiver",
    "date",
    "urls_flag",
    "subject",
    "body",
    "subject_clean",
    "body_clean",
)


@dataclass
class DedupReport:
    rows_in: int = 0
    empty_body_dropped: int = 0
    duplicate_rows_dropped: int = 0
    conflicting_hashes: int = 0
    conflicting_rows_dropped: int = 0
    cross_source_duplicate_rows: int = 0
    rows_out: int = 0
    empty_body_by_source: dict[str, int] = field(default_factory=dict)
    duplicates_by_source: dict[str, int] = field(default_factory=dict)


def clean_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw canonical frame (``ml.data.raw``) → processed columns, before dedup."""
    subject = raw["subject"].astype("object").where(raw["subject"].notna(), "")
    body = raw["body"].astype("object").where(raw["body"].notna(), "")
    out = pd.DataFrame(
        {
            "source": raw["source"].astype(str).values,
            "label": raw["label"].astype("int64").values,
            "sender": raw["sender"].astype("object").where(raw["sender"].notna(), None).values,
            "receiver": raw["receiver"]
            .astype("object")
            .where(raw["receiver"].notna(), None)
            .values,
            "date": raw["date"].astype("object").where(raw["date"].notna(), None).values,
            "urls_flag": raw["urls"].astype("Int64").values,
            "subject": subject.astype(str).values,
            "body": body.astype(str).values,
        }
    )
    out["subject_clean"] = [clean_text(s) for s in out["subject"]]
    out["body_clean"] = [clean_text(b) for b in out["body"]]
    out["row_hash"] = [
        row_hash(s, b) for s, b in zip(out["subject_clean"], out["body_clean"], strict=True)
    ]
    return out[list(PROCESSED_COLUMNS)]


def dedup(df: pd.DataFrame) -> tuple[pd.DataFrame, DedupReport]:
    """Drop empty bodies, drop every row of a hash seen with both labels, keep the first of the
    remaining duplicates (input order, i.e. source order then file order)."""
    report = DedupReport(rows_in=len(df))
    empty = df["body_clean"].eq("")
    report.empty_body_dropped = int(empty.sum())
    report.empty_body_by_source = _count_by_source(df.loc[empty])
    df = df.loc[~empty]

    labels_per_hash = df.groupby("row_hash")["label"].nunique()
    conflicting = labels_per_hash.index[labels_per_hash > 1]
    in_conflict = df["row_hash"].isin(conflicting)
    report.conflicting_hashes = len(conflicting)
    report.conflicting_rows_dropped = int(in_conflict.sum())
    df = df.loc[~in_conflict]

    duplicate = df["row_hash"].duplicated(keep="first")
    first_source = df.loc[~duplicate].set_index("row_hash")["source"]
    dropped = df.loc[duplicate]
    report.duplicate_rows_dropped = int(duplicate.sum())
    report.duplicates_by_source = _count_by_source(dropped)
    report.cross_source_duplicate_rows = int(
        (dropped["source"].values != first_source.loc[dropped["row_hash"]].values).sum()
    )
    df = df.loc[~duplicate].reset_index(drop=True)
    report.rows_out = len(df)
    return df, report


def _count_by_source(df: pd.DataFrame) -> dict[str, int]:
    return {str(k): int(v) for k, v in df["source"].value_counts().sort_index().items()}


def assign_splits(df: pd.DataFrame, seed: int = SEED) -> dict[str, Split]:
    """Stratified by label x source. Deterministic for a given seed and set of rows, whatever
    the input order: hashes are sorted within each stratum before shuffling."""
    rng = np.random.default_rng(seed)
    assignment: dict[str, Split] = {}
    for _, group in sorted(df.groupby(["label", "source"]), key=lambda kv: kv[0]):
        hashes = np.array(sorted(group["row_hash"]))
        hashes = hashes[rng.permutation(len(hashes))]
        n = len(hashes)
        n_test = round(n * TEST_FRACTION)
        n_val = round(n * VAL_FRACTION)
        n_cal = n_val // 2
        cuts: list[tuple[Split, int]] = [
            ("test", n_test),
            ("val_cal", n_cal),
            ("val_sel", n_val - n_cal),
        ]
        start = 0
        for split, size in cuts:
            for h in hashes[start : start + size]:
                assignment[str(h)] = split
            start += size
        for h in hashes[start:]:
            assignment[str(h)] = "train"
    return dict(sorted(assignment.items()))


def split_counts(df: pd.DataFrame, assignment: dict[str, Split]) -> dict[str, Any]:
    """{split: {source: {"legitimate": n, "spam": n}}} plus per-split totals."""
    frame = df.assign(split=df["row_hash"].map(assignment))
    out: dict[str, Any] = {}
    for split in SPLITS:
        part = frame.loc[frame["split"] == split]
        table = pd.crosstab(part["source"], part["label"])
        by_source = {
            str(src): {
                "legitimate": int(row.get(0, 0)),
                "spam": int(row.get(1, 0)),
            }
            for src, row in table.iterrows()
        }
        out[split] = {
            "total": len(part),
            "legitimate": int((part["label"] == 0).sum()),
            "spam": int((part["label"] == 1).sum()),
            "by_source": by_source,
        }
    return out


# --------------------------------------------------------------------------------------------
# Split file I/O
# --------------------------------------------------------------------------------------------


def serialise_splits(assignment: dict[str, Split]) -> bytes:
    """Stable bytes: sorted keys, one entry per line (diff-friendly)."""
    return (json.dumps(dict(sorted(assignment.items())), indent=0) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_split_file(path: Path) -> dict[str, Split]:
    data: dict[str, Split] = json.loads(path.read_text())
    unknown = set(data.values()) - set(SPLITS)
    if unknown:
        raise ValueError(f"{path}: unknown split names {sorted(unknown)}")
    return data


def load_split(
    processed: pd.DataFrame,
    split_file: Path,
    splits: Split | list[Split],
    *,
    allow_test: bool = False,
) -> pd.DataFrame:
    """Rows of the processed table that belong to ``splits``.

    ``"test"`` raises unless ``allow_test=True`` (only ``ml.scripts.final_test``; ML.md §1).
    """
    wanted = [splits] if isinstance(splits, str) else list(splits)
    if "test" in wanted and not allow_test:
        raise PermissionError("The test split is locked; only ml.scripts.final_test reads it.")
    assignment = read_split_file(split_file)
    mask = processed["row_hash"].map(assignment).isin(wanted)
    return processed.loc[mask].reset_index(drop=True)
