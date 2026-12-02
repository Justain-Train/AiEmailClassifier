"""ML-1 tests, including the leakage checks of TESTING.md §2.

The last group runs against the committed ``data/splits/v1.json`` and its manifest. It reads
only row hashes and split names, never the test split's emails.
"""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from ml.data.splits import (
    SPLITS,
    assign_splits,
    clean_frame,
    dedup,
    load_split,
    serialise_splits,
    sha256_bytes,
)
from ml.scripts.prepare_data import main as prepare_main

REPO = Path(__file__).resolve().parents[2]
SPLIT_FILE = REPO / "data" / "splits" / "v1.json"
MANIFEST_FILE = REPO / "data" / "splits" / "v1.manifest.json"


def _raw(rows: list[dict[str, Any]]) -> pd.DataFrame:
    base = {"sender": None, "receiver": None, "date": None, "subject": None, "urls": None}
    return pd.DataFrame([{**base, **r} for r in rows])


def _synthetic(n_per_stratum: int = 40) -> pd.DataFrame:
    rows = []
    for source in ("A", "B"):
        for label in (0, 1):
            for i in range(n_per_stratum):
                rows.append(
                    {
                        "source": source,
                        "label": label,
                        "subject": f"s{i}",
                        "body": f"{source} {label} body {i}",
                    }
                )
    return clean_frame(_raw(rows))


# ---- cleaning frame ------------------------------------------------------------------------


def test_clean_frame_keeps_original_and_fills_missing_subject() -> None:
    out = clean_frame(
        _raw([{"source": "Enron", "label": 0, "subject": None, "body": "Hello   World"}])
    )
    row = out.iloc[0]
    assert row["subject"] == "" and row["subject_clean"] == ""
    assert row["body"] == "Hello   World"  # original kept for the agents
    assert row["body_clean"] == "Hello World"
    assert row["sender"] is None and row["date"] is None
    assert pd.isna(row["urls_flag"])


# ---- dedup ---------------------------------------------------------------------------------


def test_dedup_drops_empty_conflicts_and_duplicates() -> None:
    raw = _raw(
        [
            {"source": "A", "label": 0, "subject": "x", "body": "same"},
            {"source": "B", "label": 0, "subject": "X", "body": "SAME"},  # dup, cross-source
            {"source": "A", "label": 0, "subject": "c", "body": "conflict"},
            {"source": "A", "label": 1, "subject": "c", "body": "conflict"},
            {"source": "A", "label": 1, "subject": "e", "body": "   "},  # empty after cleaning
            {"source": "A", "label": 1, "subject": "u", "body": "unique"},
        ]
    )
    out, report = dedup(clean_frame(raw))
    assert report.rows_in == 6
    assert report.empty_body_dropped == 1
    assert report.conflicting_hashes == 1 and report.conflicting_rows_dropped == 2
    assert report.duplicate_rows_dropped == 1 and report.cross_source_duplicate_rows == 1
    assert report.rows_out == 2 == len(out)
    assert list(out["source"]) == ["A", "A"]  # first occurrence kept
    assert out["row_hash"].is_unique


def test_dedup_is_idempotent() -> None:
    raw = _raw(
        [{"source": "A", "label": i % 2, "subject": "s", "body": f"b{i % 5}"} for i in range(20)]
    )
    once, _ = dedup(clean_frame(raw))
    twice, report = dedup(once)
    pd.testing.assert_frame_equal(once, twice)
    assert report.duplicate_rows_dropped == report.empty_body_dropped == 0


# ---- split assignment ----------------------------------------------------------------------


def test_assign_splits_covers_every_row_once_with_stratified_ratios() -> None:
    df = _synthetic(40)
    assignment = assign_splits(df)
    assert set(assignment) == set(df["row_hash"])
    frame = df.assign(split=df["row_hash"].map(assignment))
    for _, group in frame.groupby(["source", "label"]):
        counts = Counter(group["split"])
        assert counts == {"train": 28, "test": 6, "val_cal": 3, "val_sel": 3}


def test_assign_splits_is_deterministic_and_order_independent() -> None:
    df = _synthetic(30)
    first = assign_splits(df, seed=42)
    shuffled = df.sample(frac=1.0, random_state=7)
    assert assign_splits(shuffled, seed=42) == first
    assert assign_splits(df, seed=43) != first


def test_serialised_split_file_is_stable() -> None:
    assignment = assign_splits(_synthetic(10))
    assert serialise_splits(assignment) == serialise_splits(dict(reversed(assignment.items())))


def test_load_split_locks_the_test_split(tmp_path: Path) -> None:
    df = _synthetic(20)
    split_file = tmp_path / "v1.json"
    split_file.write_bytes(serialise_splits(assign_splits(df)))
    train = load_split(df, split_file, "train")
    assert len(train) == 4 * 14
    with pytest.raises(PermissionError):
        load_split(df, split_file, ["val_sel", "test"])
    assert len(load_split(df, split_file, "test", allow_test=True)) == 4 * 3


def test_prepare_data_end_to_end_and_refuses_to_overwrite(tmp_path: Path) -> None:
    raw_dir, processed, splits = tmp_path / "raw", tmp_path / "processed", tmp_path / "splits"
    raw_dir.mkdir()
    for name in ("CEAS_08", "Enron", "Ling", "Nazario", "Nigerian_Fraud", "SpamAssasin"):
        rows = [
            {"subject": f"{name} {i}", "body": f"body {i} of {name}", "label": i % 2}
            for i in range(20)
        ]
        pd.DataFrame(rows).to_csv(raw_dir / f"{name}.csv", index=False)
    args = [
        "--raw-dir",
        str(raw_dir),
        "--processed-dir",
        str(processed),
        "--splits-dir",
        str(splits),
    ]

    assert prepare_main(args) == 0
    manifest = json.loads((splits / "v1.manifest.json").read_text())
    assert manifest["split_sha256"] == sha256_bytes((splits / "v1.json").read_bytes())
    assert manifest["rows"] == 120
    assert (processed / "emails_v1.parquet").exists()

    assert prepare_main(args) == 0  # identical rerun → verified
    assert prepare_main([*args, "--seed", "1"]) == 1  # different split → refused
    assert prepare_main([*args, "--seed", "1", "--force"]) == 0


# ---- committed split file (TESTING.md §2 leakage) ------------------------------------------

committed = pytest.mark.skipif(
    not SPLIT_FILE.exists() or not MANIFEST_FILE.exists(), reason="split v1 not generated yet"
)


def _no_duplicate_keys(pairs: list[tuple[str, str]]) -> dict[str, str]:
    keys = [k for k, _ in pairs]
    dupes = [k for k, n in Counter(keys).items() if n > 1]
    assert not dupes, f"row_hash appears more than once in the split file: {dupes[:3]}"
    return dict(pairs)


@committed
def test_committed_split_hash_matches_manifest() -> None:
    manifest = json.loads(MANIFEST_FILE.read_text())
    assert sha256_bytes(SPLIT_FILE.read_bytes()) == manifest["split_sha256"]


@committed
def test_committed_split_has_each_row_hash_in_exactly_one_split() -> None:
    assignment = json.loads(SPLIT_FILE.read_text(), object_pairs_hook=_no_duplicate_keys)
    assert set(assignment.values()) == set(SPLITS)
    manifest = json.loads(MANIFEST_FILE.read_text())
    assert len(assignment) == manifest["rows"]
    per_split = Counter(assignment.values())
    for split in SPLITS:
        assert per_split[split] == manifest["counts"][split]["total"]


@committed
def test_committed_split_ratios_per_stratum() -> None:
    counts = json.loads(MANIFEST_FILE.read_text())["counts"]
    strata = {
        (s, lbl)
        for split in SPLITS
        for s in counts[split]["by_source"]
        for lbl in ("legitimate", "spam")
    }
    for source, label in strata:
        n = {sp: counts[sp]["by_source"].get(source, {}).get(label, 0) for sp in SPLITS}
        total = sum(n.values())
        if total == 0:
            continue
        assert abs(n["test"] - 0.15 * total) <= 1
        assert abs(n["val_cal"] + n["val_sel"] - 0.15 * total) <= 1
        assert abs(n["val_cal"] - n["val_sel"]) <= 1
