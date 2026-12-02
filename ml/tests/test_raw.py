import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from ml.data.raw import CANONICAL_COLUMNS, load_source, sha256_file, write_manifest


def _write(path: Path, rows: list[dict[str, object]]) -> None:
    pd.DataFrame(rows).to_csv(path, index=False)


def test_load_source_with_metadata_keeps_values(tmp_path: Path) -> None:
    _write(
        tmp_path / "CEAS_08.csv",
        [
            {
                "sender": "a@x.com",
                "receiver": "b@y.com",
                "date": "Tue, 05 Aug 2008",
                "subject": "Hi",
                "body": "Hello There",
                "label": 0,
                "urls": 1,
            },
        ],
    )
    loaded = load_source(tmp_path, "CEAS_08")
    assert list(loaded.frame.columns) == list(CANONICAL_COLUMNS)
    row = loaded.frame.iloc[0]
    assert row["source"] == "CEAS_08"
    assert row["body"] == "Hello There"  # no cleaning at load time
    assert loaded.present_columns >= {"sender", "date", "urls", "source"}


def test_load_source_without_metadata_fills_missing_columns(tmp_path: Path) -> None:
    _write(tmp_path / "Enron.csv", [{"subject": "s", "body": "b", "label": 1}])
    loaded = load_source(tmp_path, "Enron")
    assert list(loaded.frame.columns) == list(CANONICAL_COLUMNS)
    assert loaded.frame["sender"].isna().all()
    assert loaded.frame["urls"].isna().all()
    assert "sender" not in loaded.present_columns
    assert "urls" not in loaded.present_columns


def test_load_source_rejects_non_binary_labels(tmp_path: Path) -> None:
    _write(tmp_path / "Ling.csv", [{"subject": "s", "body": "b", "label": 2}])
    with pytest.raises(ValueError, match="unexpected label"):
        load_source(tmp_path, "Ling")


def test_load_source_requires_body_and_label(tmp_path: Path) -> None:
    _write(tmp_path / "Ling.csv", [{"subject": "s", "text": "b", "label": 0}])
    with pytest.raises(ValueError, match="expected 'body' and 'label'"):
        load_source(tmp_path, "Ling")


def test_manifest_records_hash_size_and_rows(tmp_path: Path) -> None:
    _write(tmp_path / "Enron.csv", [{"subject": "s", "body": "b", "label": 1}] * 3)
    manifest = write_manifest(tmp_path)
    entry = manifest["files"]["Enron.csv"]
    raw = (tmp_path / "Enron.csv").read_bytes()
    assert entry == {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "rows": 3}
    assert entry["sha256"] == sha256_file(tmp_path / "Enron.csv")
    on_disk = json.loads((tmp_path / "MANIFEST.json").read_text())
    assert on_disk == manifest
