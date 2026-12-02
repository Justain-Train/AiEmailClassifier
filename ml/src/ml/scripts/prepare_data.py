"""TASKS ML-1: raw CSVs → cleaned, deduplicated table + the committed split file.

    uv run python -m ml.scripts.prepare_data [--force]

Writes:
- ``data/raw/MANIFEST.json``                 raw CSV hashes (gitignored dir)
- ``data/processed/emails_v1.parquet``       all kept rows, original + cleaned text (gitignored)
- ``data/splits/v1.json``                    {row_hash: split} (committed)
- ``data/splits/v1.manifest.json``           hashes, seed, dedup report, counts (committed)

The split file is frozen once committed. If ``v1.json`` exists and the new assignment differs,
the script stops unless ``--force`` is given; an identical result is reported as verified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ml.data.clean import CLEANING_VERSION
from ml.data.raw import KAGGLE_DATASET, SOURCES, load_all_sources, write_manifest
from ml.data.splits import (
    SEED,
    TEST_FRACTION,
    VAL_FRACTION,
    assign_splits,
    clean_frame,
    dedup,
    serialise_splits,
    sha256_bytes,
    split_counts,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
SPLIT_VERSION = "v1"


def data_sha256(df: pd.DataFrame) -> str:
    """Content hash of the processed rows (row_hash, source, label), independent of file
    format. Used as ``ModelInfo.data_sha256``."""
    lines = sorted(
        f"{h}\t{s}\t{lbl}"
        for h, s, lbl in zip(df["row_hash"], df["source"], df["label"], strict=True)
    )
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def git_sha() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def build_manifest(
    *,
    raw_manifest: dict[str, Any],
    processed: pd.DataFrame,
    split_bytes: bytes,
    counts: dict[str, Any],
    dedup_report: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    return {
        "split_version": SPLIT_VERSION,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_sha": git_sha(),
        "dataset": KAGGLE_DATASET,
        "sources": list(SOURCES),
        "seed": seed,
        "fractions": {
            "train": round(1 - TEST_FRACTION - VAL_FRACTION, 4),
            "val_cal": VAL_FRACTION / 2,
            "val_sel": VAL_FRACTION / 2,
            "test": TEST_FRACTION,
        },
        "stratify_by": ["label", "source"],
        "cleaning_version": CLEANING_VERSION,
        "row_hash": "sha256(casefold(clean(subject)) + '\\n' + casefold(clean(body)))",
        "split_file": f"data/splits/{SPLIT_VERSION}.json",
        "split_sha256": sha256_bytes(split_bytes),
        "data_sha256": data_sha256(processed),
        "rows": len(processed),
        "raw_files": raw_manifest["files"],
        "dedup": dedup_report,
        "counts": counts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    parser.add_argument("--processed-dir", type=Path, default=REPO_ROOT / "data" / "processed")
    parser.add_argument("--splits-dir", type=Path, default=REPO_ROOT / "data" / "splits")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument(
        "--force", action="store_true", help="overwrite a different existing split file"
    )
    args = parser.parse_args(argv)

    raw_manifest = write_manifest(args.raw_dir)
    raw = pd.concat([s.frame for s in load_all_sources(args.raw_dir)], ignore_index=True)
    processed, report = dedup(clean_frame(raw))
    assignment = assign_splits(processed, seed=args.seed)
    split_bytes = serialise_splits(assignment)

    args.processed_dir.mkdir(parents=True, exist_ok=True)
    processed_path = args.processed_dir / f"emails_{SPLIT_VERSION}.parquet"
    processed.to_parquet(processed_path, index=False)

    split_path = args.splits_dir / f"{SPLIT_VERSION}.json"
    manifest_path = args.splits_dir / f"{SPLIT_VERSION}.manifest.json"
    if split_path.exists() and split_path.read_bytes() == split_bytes and manifest_path.exists():
        print(f"Verified: {split_path} is unchanged ({len(assignment):,} rows).")
        return 0
    if split_path.exists() and not args.force:
        print(
            f"Refusing to overwrite {split_path}: the new assignment differs. The split is "
            "frozen once committed; rerun with --force only if the team agreed to change it.",
            file=sys.stderr,
        )
        return 1

    args.splits_dir.mkdir(parents=True, exist_ok=True)
    split_path.write_bytes(split_bytes)
    manifest = build_manifest(
        raw_manifest=raw_manifest,
        processed=processed,
        split_bytes=split_bytes,
        counts=split_counts(processed, assignment),
        dedup_report=asdict(report),
        seed=args.seed,
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Wrote {split_path} ({len(assignment):,} rows), {manifest_path}, {processed_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
