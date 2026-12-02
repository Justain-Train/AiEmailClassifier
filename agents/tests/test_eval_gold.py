"""Tests for agents/eval/sample_gold.py and validate_gold.py on a tiny fixture dataset."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, EVAL_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sample_gold = _load("sample_gold")
validate_gold = _load("validate_gold")

PHISH_BODY = (
    "Dear customer, your account will be closed. Verify your password now at "
    "http://bank-login.example/verify to keep access. " * 2
)
PLAIN_BODY = "Hi team, the meeting notes from Tuesday are attached for review. Thanks. " * 2


@pytest.fixture
def data(tmp_path: Path) -> dict[str, Path]:
    """3 sources x 2 labels x 12 rows, 6 per split (val_sel/test), plus 2 too-short bodies."""
    rows: list[dict[str, Any]] = []
    assignment: dict[str, str] = {}
    for source in ("A", "B", "C"):
        for label in (0, 1):
            for i in range(12):
                h = hashlib.sha256(f"{source}{label}{i}".encode()).hexdigest()
                body = (PHISH_BODY if label else PLAIN_BODY) + f" #{i}"
                rows.append(
                    {
                        "row_hash": h,
                        "label": label,
                        "source": source,
                        "sender": "Bank <alerts@bank-login.example>" if label else None,
                        "subject": "Account notice" if label else "Notes",
                        "body": body,
                        "body_clean": body,
                    }
                )
                assignment[h] = "val_sel" if i % 2 == 0 else "test"
    for i in range(2):
        h = hashlib.sha256(f"short{i}".encode()).hexdigest()
        rows.append(
            {
                "row_hash": h,
                "label": 0,
                "source": "A",
                "sender": None,
                "subject": "",
                "body": "hi",
                "body_clean": "hi",
            }
        )
        assignment[h] = "val_sel"
    processed = tmp_path / "emails.parquet"
    pq.write_table(pa.Table.from_pylist(rows), processed)
    split_file = tmp_path / "v1.json"
    split_bytes = (json.dumps(dict(sorted(assignment.items())), indent=0) + "\n").encode()
    split_file.write_bytes(split_bytes)
    manifest = tmp_path / "v1.manifest.json"
    manifest.write_text(
        json.dumps(
            {"split_sha256": hashlib.sha256(split_bytes).hexdigest(), "data_sha256": "d" * 64}
        )
    )
    return {
        "processed": processed,
        "split": split_file,
        "manifest": manifest,
        "gold": tmp_path / "gold",
        "log": tmp_path / "access.jsonl",
    }


def _args(d: dict[str, Path], *extra: str) -> list[str]:
    return [
        *extra,
        "--split-file",
        str(d["split"]),
        "--split-manifest",
        str(d["manifest"]),
        "--processed",
        str(d["processed"]),
        "--gold-dir",
        str(d["gold"]),
        "--access-log",
        str(d["log"]),
    ]


def _selection(d: dict[str, Path], split: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads((d["gold"] / f"{split}_selection.json").read_text())
    return result


# ---- sampler -------------------------------------------------------------------------------


def test_dev_sample_is_stratified_and_has_no_text(data: dict[str, Path]) -> None:
    assert (
        sample_gold.main(_args(data, "--gold-split", "dev", "--per-stratum", "2", "--double", "3"))
        == 0
    )
    sel = _selection(data, "dev")
    assert sel["source_split"] == "val_sel" and sel["n_items"] == 12
    strata = [i["stratum"] for i in sel["items"]]
    assert all(strata.count(s) == 2 for s in set(strata)) and len(set(strata)) == 6
    assert len(sel["double_annotated"]) == 3
    assert set(sel["double_annotated"]) <= {i["email_id"] for i in sel["items"]}
    assert sel["excluded_by_length"] == {"legitimate/A": 2}
    raw = json.dumps(sel)
    assert "meeting notes" not in raw and "password" not in raw  # no email text committed
    assert not data["log"].exists()  # dev never touches the test log


def test_selected_ids_come_only_from_the_source_split(data: dict[str, Path]) -> None:
    sample_gold.main(_args(data, "--gold-split", "dev", "--per-stratum", "3", "--double", "0"))
    assignment = json.loads(data["split"].read_text())
    sel = _selection(data, "dev")
    ids = [i["email_id"] for i in sel["items"]]
    ids += [h for r in sel["reserves"].values() for h in r]
    assert {assignment[h] for h in ids} == {"val_sel"}
    assert len(ids) == len(set(ids))


def test_sampler_is_deterministic(data: dict[str, Path]) -> None:
    sample_gold.main(_args(data, "--gold-split", "dev", "--per-stratum", "2", "--double", "2"))
    first = _selection(data, "dev")
    sample_gold.main(
        _args(data, "--gold-split", "dev", "--per-stratum", "2", "--double", "2", "--force")
    )
    second = _selection(data, "dev")
    for key in ("items", "reserves", "double_annotated"):
        assert first[key] == second[key]


def test_existing_selection_is_not_overwritten(data: dict[str, Path]) -> None:
    args = _args(data, "--gold-split", "dev", "--per-stratum", "1", "--double", "1")
    assert sample_gold.main(args) == 0
    assert sample_gold.main(args) == 1


def test_double_larger_than_selection_is_rejected(data: dict[str, Path]) -> None:
    args = _args(data, "--gold-split", "dev", "--per-stratum", "1", "--double", "99")
    assert sample_gold.main(args) == 2
    assert not (data["gold"] / "dev_selection.json").exists()


def test_test_split_needs_flag_and_is_logged(data: dict[str, Path]) -> None:
    assert sample_gold.main(_args(data, "--gold-split", "test", "--per-stratum", "1")) == 2
    assert not (data["gold"] / "test_selection.json").exists()
    assert (
        sample_gold.main(
            _args(
                data, "--gold-split", "test", "--allow-test", "--per-stratum", "1", "--double", "1"
            )
        )
        == 0
    )
    log = [json.loads(line) for line in data["log"].read_text().splitlines()]
    assert len(log) == 1 and log[0]["split"] == "test" and log[0]["rows_selected"] == 6


def test_tampered_split_file_is_rejected(data: dict[str, Path]) -> None:
    data["split"].write_text(data["split"].read_text().replace("val_sel", "train", 1))
    with pytest.raises(SystemExit, match="does not match"):
        sample_gold.main(_args(data, "--gold-split", "dev"))


def test_packet_has_text_and_template_but_no_source(data: dict[str, Path]) -> None:
    sample_gold.main(_args(data, "--gold-split", "dev", "--per-stratum", "1", "--double", "0"))
    lines = (data["gold"] / "work" / "dev_packet.jsonl").read_text().splitlines()
    rec = json.loads(lines[0])
    assert rec["email"]["body"] and rec["dataset_label"] in {"legitimate", "spam"}
    assert "source" not in rec and "stratum" not in rec
    assert rec["tactics"] == [] and rec["risk_level"] is None


# ---- validator -----------------------------------------------------------------------------


def _record(email_id: str, **kw: Any) -> dict[str, Any]:
    base = {
        "email_id": email_id,
        "split": "dev",
        "annotator": "a1",
        "adjudicated": False,
        "tactics": [],
        "likely_phishing": False,
        "risk_level": "low",
        "evidence": [],
        "notes": "",
    }
    return {**base, **kw}


def _validate(data: dict[str, Path], records: list[dict[str, Any]]) -> list[str]:
    path = data["gold"] / "raw" / "a1.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n")
    problems, _ = validate_gold.validate_file(path, data["processed"], data["gold"])
    return list(problems)


@pytest.fixture
def dev_ids(data: dict[str, Path]) -> dict[str, str]:
    sample_gold.main(_args(data, "--gold-split", "dev", "--per-stratum", "1", "--double", "0"))
    items = _selection(data, "dev")["items"]
    return {
        "spam": next(i["email_id"] for i in items if i["label"] == "spam"),
        "legit": next(i["email_id"] for i in items if i["label"] == "legitimate"),
    }


def test_valid_phishing_and_benign_records_pass(
    data: dict[str, Path], dev_ids: dict[str, str]
) -> None:
    phishing = _record(
        dev_ids["spam"],
        tactics=["credential_request", "suspicious_link", "threat_or_fear"],
        likely_phishing=True,
        risk_level="high",
        evidence=[
            {
                "quote": "Verify your password now",
                "location": "body",
                "tactic": "credential_request",
            },
            {
                "quote": "http://bank-login.example/verify",
                "location": "url",
                "tactic": "suspicious_link",
            },
            {
                "quote": "your account will be closed",
                "location": "body",
                "tactic": "threat_or_fear",
            },
        ],
    )
    benign = _record(dev_ids["legit"])
    assert _validate(data, [phishing, benign]) == []


def test_ungrounded_and_wrong_case_quotes_fail(
    data: dict[str, Path], dev_ids: dict[str, str]
) -> None:
    rec = _record(
        dev_ids["spam"],
        tactics=["credential_request", "suspicious_link"],
        likely_phishing=True,
        risk_level="high",
        evidence=[
            {"quote": "verify YOUR password", "location": "body", "tactic": "credential_request"},
            {"quote": "http://other.example", "location": "url", "tactic": "suspicious_link"},
        ],
    )
    problems = _validate(data, [rec])
    assert any("evidence[0]: quote not found in body" in p for p in problems)
    assert any("evidence[1]: url quote not found in body" in p for p in problems)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"tactics": [], "risk_level": "medium"}, "risk_level is not low"),
        ({"tactics": [], "likely_phishing": True}, "likely_phishing is true"),
        ({"tactics": ["urgency"], "evidence": []}, "needs 1-3 evidence spans"),
        ({"tactics": ["urgency", "urgency"]}, "duplicates"),
        ({"risk_level": None}, "risk_level is not set"),
        ({"annotator": ""}, "annotator is empty"),
    ],
)
def test_rule_violations_are_reported(
    data: dict[str, Path], dev_ids: dict[str, str], changes: dict[str, Any], expected: str
) -> None:
    problems = _validate(data, [_record(dev_ids["spam"], **changes)])
    assert any(expected in p for p in problems), problems


def test_risk_rubric_d15(data: dict[str, Path], dev_ids: dict[str, str]) -> None:
    ev = [{"quote": "Verify your password now", "location": "body", "tactic": "credential_request"}]
    medium = _record(
        dev_ids["spam"],
        tactics=["credential_request"],
        likely_phishing=True,
        risk_level="medium",
        evidence=ev,
    )
    assert any("must be risk high" in p for p in _validate(data, [medium]))
    ev2 = [{"quote": "your account will be closed", "location": "body", "tactic": "threat_or_fear"}]
    high = _record(dev_ids["spam"], tactics=["threat_or_fear"], risk_level="high", evidence=ev2)
    assert any("risk high needs" in p for p in _validate(data, [high]))
    phish = _record(
        dev_ids["spam"],
        tactics=["threat_or_fear"],
        likely_phishing=True,
        risk_level="medium",
        evidence=ev2,
    )
    assert any("without a phishing tactic" in p for p in _validate(data, [phish]))


def test_unknown_email_duplicate_and_skip(data: dict[str, Path], dev_ids: dict[str, str]) -> None:
    problems = _validate(data, [_record("f" * 64)])
    assert any("not in the dev gold selection" in p for p in problems)
    dup = _record(dev_ids["legit"])
    assert any("duplicate of line 1" in p for p in _validate(data, [dup, dup]))
    skip = _record(dev_ids["spam"], notes="skip", risk_level=None, likely_phishing=None)
    assert _validate(data, [skip]) == []


def test_bad_literal_is_a_schema_error(data: dict[str, Path], dev_ids: dict[str, str]) -> None:
    problems = _validate(data, [_record(dev_ids["spam"], tactics=["made_up"])])
    assert any("tactics.0" in p for p in problems)


def test_problem_messages_never_contain_email_text(
    data: dict[str, Path], dev_ids: dict[str, str]
) -> None:
    rec = _record(
        dev_ids["spam"],
        tactics=["credential_request"],
        likely_phishing=True,
        risk_level="high",
        evidence=[{"quote": "SECRETQUOTE", "location": "body", "tactic": "credential_request"}],
    )
    problems = _validate(data, [rec])
    assert problems and not any("SECRETQUOTE" in p or "password" in p for p in problems)


def test_export_drops_email_text_and_refuses_invalid_files(
    data: dict[str, Path], dev_ids: dict[str, str], tmp_path: Path
) -> None:
    good = _record(dev_ids["legit"])
    good["email"] = {"body": "SECRETBODYTEXT"}
    good["dataset_label"] = "legitimate"
    src = data["gold"] / "work" / "raw" / "a1.jsonl"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(json.dumps(good) + "\n")
    out_dir = tmp_path / "export"
    args = [
        str(src),
        "--export",
        str(out_dir),
        "--processed",
        str(data["processed"]),
        "--gold-dir",
        str(data["gold"]),
    ]
    assert validate_gold.main(args) == 0
    exported = (out_dir / "a1.jsonl").read_text()
    assert "SECRETBODYTEXT" not in exported and "dataset_label" not in exported
    assert json.loads(exported)["email_id"] == dev_ids["legit"]

    bad = _record(dev_ids["legit"], risk_level=None)
    src.write_text(json.dumps(bad) + "\n")
    (out_dir / "a1.jsonl").unlink()
    assert validate_gold.main(args) == 1
    assert not (out_dir / "a1.jsonl").exists()
