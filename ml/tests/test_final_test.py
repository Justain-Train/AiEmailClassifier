"""ML-10: final test report, error analysis and the logged test-split access (synthetic data)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.eval.final import (
    TEXT_CHARS,
    build_error_analysis,
    by_source,
    categorise,
    reliability,
    routing,
)
from ml.features.text import TfidfConfig
from ml.models.train import TrainConfig, evaluate, train, write_artifact
from ml.scripts import final_test

SPAM = ["win cash prize now", "verify your password urgent", "cheap meds online offer"]
HAM = ["meeting notes attached", "lunch tomorrow with the team", "quarterly report draft"]
LONG = " ".join(["word"] * 60)


def _frame(n: int, seed: int, prefix: str) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        label = i % 2
        words = SPAM if label else HAM
        # A few rows use the other class's words so the model makes some errors.
        if i % 10 == 0:
            words = HAM if label else SPAM
        rows.append(
            {
                "row_hash": f"{prefix}{i:04d}",
                "source": ("S1" if i % 4 == 1 else "S2") if label else "H",
                "label": label,
                "subject_clean": "hello",
                "body_clean": " ".join(rng.choice(words, 4)) + " " + LONG,
                "sender": None,
            }
        )
    return pd.DataFrame(rows)


# --- pure functions -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("hi there", "very short body"),
        ("see " + " ".join(["x"] * 20) + " https://a.example", "link-only"),
        (" ".join(["привет мир"] * 20), "non-English or encoded text"),
        (LONG + " click here to unsubscribe", "marketing / newsletter"),
        (LONG, "other"),
    ],
)
def test_categorise(body: str, expected: str) -> None:
    assert categorise("subject", body) == expected


def test_reliability_bins() -> None:
    bins = reliability([0, 0, 1, 1], [0.05, 0.15, 0.95, 0.999])
    assert [b["n"] for b in bins] == [1, 1, 2]
    assert bins[-1]["bin_high"] == 1.0 and bins[-1]["frac_spam"] == 1.0


def test_by_source_and_routing() -> None:
    y = np.array([0, 0, 1, 1, 1])
    p = np.array([0.1, 0.7, 0.9, 0.2, 0.05])
    rows = {r["source"]: r for r in by_source(y, p, ["A", "A", "B", "B", "C"])}
    assert rows["A"]["fpr"] == 0.5 and rows["A"]["fnr"] is None
    assert rows["B"]["fnr"] == 0.5 and rows["C"]["fnr"] == 1.0 and rows["C"]["errors"] == 1
    r = routing(y, p, t_legit=0.85)  # P(legit) = 0.9, 0.3, 0.1, 0.8, 0.95 → 2 skip
    assert r["n_routed"] == 3 and r["n_spam_skipped"] == 1
    assert r["spam_skip_rate"] == pytest.approx(1 / 3)


def test_error_analysis_sample_is_capped_seeded_and_truncated() -> None:
    n = 300
    df = pd.DataFrame(
        {
            "row_hash": [f"h{i}" for i in range(n)],
            "source": ["X"] * n,
            "label": [i % 2 for i in range(n)],
            "subject_clean": ["s"] * n,
            "body_clean": ["b " * 400] * n,
        }
    )
    p = np.where(df["label"] == 1, 0.2, 0.8)  # every row is an error
    a = build_error_analysis(df, p, model_version="m", provenance={}, seed=1, max_per_kind=50)
    b = build_error_analysis(df, p, model_version="m", provenance={}, seed=1, max_per_kind=50)
    assert a["summary"]["false_positive"]["count"] == 150
    assert a["summary"]["false_negative"]["count"] == 150
    assert len(a["items"]) == 100 and a["items"] == b["items"]
    assert all(len(i["text"]) <= TEXT_CHARS for i in a["items"])
    fp = next(i for i in a["items"] if i["kind"] == "false_positive")
    assert fp["true_label"] == "legitimate" and fp["pred_label"] == "spam"
    assert fp["confidence"] == pytest.approx(0.8)
    assert a["category_method"] == "rules" and a["is_placeholder"] is False


# --- CLI end to end -----------------------------------------------------------------------


@pytest.fixture()
def workspace(tmp_path: Path) -> dict[str, Path]:
    frames = {
        "train": _frame(200, 1, "tr"),
        "val_cal": _frame(80, 2, "vc"),
        "val_sel": _frame(80, 3, "vs"),
        "test": _frame(120, 4, "te"),
    }
    processed = tmp_path / "emails.parquet"
    pd.concat(frames.values(), ignore_index=True).to_parquet(processed)
    split_file = tmp_path / "split.json"
    split_file.write_text(
        json.dumps({h: name for name, f in frames.items() for h in f["row_hash"]})
    )
    manifest = tmp_path / "split.manifest.json"
    manifest.write_text(json.dumps({"split_sha256": "s" * 64, "data_sha256": "d" * 64}))

    cfg = TrainConfig(name="t", tfidf=TfidfConfig(min_df=1))
    dev = {k: frames[k] for k in ("train", "val_cal", "val_sel")}
    tm = train(cfg, dev)
    models = tmp_path / "models"
    write_artifact(
        tm,
        evaluate(tm, dev["val_sel"]),
        out_dir=models / "m1",
        version="m1",
        sha="abc",
        trained_at=datetime.now(UTC),
        split_manifest=manifest,
    )
    (models / "CURRENT").symlink_to("m1")
    return {
        "processed": processed,
        "split_file": split_file,
        "manifest": manifest,
        "models": models,
        "metrics": tmp_path / "metrics",
    }


def _run(ws: dict[str, Path], *extra: str) -> int:
    return final_test.main(
        [
            "--models-dir", str(ws["models"]),
            "--metrics-dir", str(ws["metrics"]),
            "--processed", str(ws["processed"]),
            "--split-file", str(ws["split_file"]),
            "--split-manifest", str(ws["manifest"]),
            *extra,
        ]
    )  # fmt: skip


def test_final_test_writes_reports_and_logs_access(workspace: dict[str, Path]) -> None:
    assert _run(workspace) == 0
    report = json.loads((workspace["metrics"] / "test_report.json").read_text())
    errors = json.loads((workspace["metrics"] / "error_analysis.json").read_text())

    assert report["split"] == "test" and report["model_version"] == "m1"
    assert report["n"] == 120 and report["is_placeholder"] is False
    assert report["n_by_label"] == {"legitimate": 60, "spam": 60}
    m = report["metrics"]
    assert 0 <= m["macro_f1"] <= 1 and "latency_ms_p95" in m and "fnr_by_source" in m
    assert report["validation"]["macro_f1"] is not None
    assert {r["source"] for r in report["by_source"]} == {"H", "S1", "S2"}
    assert report["served_path_check"]["label_agreement"] == 1.0
    assert report["served_path_check"]["max_abs_diff_p_spam"] < 1e-6
    assert errors["model_version"] == "m1"
    n_err = sum(errors["summary"][k]["count"] for k in ("false_positive", "false_negative"))
    cm = m["confusion_matrix"]["matrix"]
    assert n_err == cm[0][1] + cm[1][0]

    log = [
        json.loads(x)
        for x in (workspace["metrics"] / "test_access_log.jsonl").read_text().splitlines()
    ]
    assert len(log) == 1 and log[0]["model_version"] == "m1" and log[0]["run"] == 1


def test_second_run_needs_a_reason(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(workspace) == 0
    assert _run(workspace) == 1
    assert "already tested" in capsys.readouterr().err
    assert _run(workspace, "--rerun-reason", "fixed latency measurement") == 0
    log = (workspace["metrics"] / "test_access_log.jsonl").read_text().splitlines()
    assert len(log) == 2 and json.loads(log[1])["rerun_reason"] == "fixed latency measurement"


def test_refuses_model_trained_on_another_split(workspace: dict[str, Path]) -> None:
    workspace["manifest"].write_text(json.dumps({"split_sha256": "x" * 64, "data_sha256": "d"}))
    assert _run(workspace) == 2
    assert not (workspace["metrics"] / "test_access_log.jsonl").exists()
