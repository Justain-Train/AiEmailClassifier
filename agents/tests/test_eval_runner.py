"""Tests for agents/eval/run_eval.py (AG-7) with FakeLLMClient; no network."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from agents.config import AgentConfig
from agents.llm import FakeLLMClient
from contracts.agents import ExplanationResult, InvestigationResult
from contracts.email import EmailInput

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, EVAL_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


run_eval = _load("run_eval")

BODY = "Your account is locked. Verify your password at http://bank-x.example/login now."
EMAIL = EmailInput(sender='"Bank X" <alerts@bank-x.example>', subject="Locked", body=BODY)


def _inv(quote: str) -> dict[str, Any]:
    return {
        "risk_level": "high",
        "likely_phishing": True,
        "tactics": ["credential_request"],
        "evidence": [
            {
                "id": "e1",
                "tactic": "credential_request",
                "quote": quote,
                "location": "body",
                "rationale": "asks for a password",
            }
        ],
        "suspicious_elements": [],
        "agent_assessment": "spam",
        "summary": "Asks for a password.",
    }


EXPL = {
    "headline": "h",
    "summary": "s",
    "key_points": [{"text": "t", "evidence_ids": ["e1"]}],
    "confidence_statement": "c",
}


def _cfg() -> AgentConfig:
    return AgentConfig(
        routing_legit_threshold=0.5,
        llm_model="fake",
        llm_price_input_per_mtok=0,
        llm_price_output_per_mtok=0,
    )


def test_standin_prediction_is_uninformative() -> None:
    p = run_eval.standin_prediction()
    assert p.probabilities == {"legitimate": 0.5, "spam": 0.5}
    assert p.model_version == "eval-no-model" and p.relevant_features == []


def test_standin_features_urls_are_exact_body_substrings() -> None:
    feats = run_eval.standin_features(EMAIL)
    assert [u.url for u in feats.urls] == ["http://bank-x.example/login"]
    assert all(u.url in BODY for u in feats.urls)
    assert feats.urls[0].domain == "bank-x.example"
    assert feats.sender_domain == "bank-x.example"
    assert feats.sender_display_name == "Bank X"


def test_standin_features_handle_missing_sender_and_www() -> None:
    feats = run_eval.standin_features(EmailInput(body="see www.example.org/page, thanks"))
    assert feats.sender_domain is None
    assert [u.url for u in feats.urls] == ["www.example.org/page"]


def test_first_answer_grounding_counts_items_before_retry() -> None:
    llm = FakeLLMClient(
        {
            InvestigationResult: [_inv("verify YOUR password"), _inv("Verify your password")],
            ExplanationResult: [EXPL],
        }
    )
    item = {"email_id": "a" * 64, "label": "spam", "source": "Nazario"}
    records = run_eval.run(llm, _cfg(), [item], {item["email_id"]: EMAIL})
    rec = records[0]
    assert rec["first_answer_items"] == 1 and rec["first_answer_rejected"] == 1
    assert rec["investigation"]["status"] == "succeeded"
    assert rec["investigation"]["attempts"] == 2
    assert rec["investigation"]["grounding_rejected"] == 0
    assert rec["explanation_first_answer_failures"] == 0
    s = run_eval.summarise(records)
    assert s["grounding_rate_first_answer"] == 0.0
    assert s["grounding_rate_final"] == 1.0
    assert s["investigation_retry_rate"] == 1.0
    assert s["descriptive_by_dataset_label"]["spam"]["likely_phishing"] == 1


def test_records_contain_no_email_text_or_quotes() -> None:
    llm = FakeLLMClient(
        {InvestigationResult: [_inv("Verify your password")], ExplanationResult: [EXPL]}
    )
    item = {"email_id": "b" * 64, "label": "spam", "source": "CEAS_08"}
    records = run_eval.run(llm, _cfg(), [item], {item["email_id"]: EMAIL})
    dumped = json.dumps(records)
    assert "Verify your password" not in dumped and "bank-x" not in dumped


def test_failed_investigation_is_counted() -> None:
    llm = FakeLLMClient({InvestigationResult: [RuntimeError("boom")]})
    item = {"email_id": "c" * 64, "label": "legitimate", "source": "Enron"}
    records = run_eval.run(llm, _cfg(), [item], {item["email_id"]: EMAIL})
    s = run_eval.summarise(records)
    assert s["investigation_status"]["failed"] == 1
    assert s["explanation_status"]["not_run"] == 1
    assert s["investigation_failure_rate"] == 1.0
    assert s["grounding_rate_first_answer"] is None  # no items: not a number


def test_percentiles() -> None:
    assert run_eval._pct([], 0.5) is None
    assert run_eval._pct([1.0, 2.0, 3.0], 0.5) == 2.0
    assert run_eval._pct([float(i) for i in range(1, 101)], 0.95) == 95.0


def _fixture(tmp_path: Path, source_split: str = "val_sel") -> tuple[Path, Path]:
    items = [
        {
            "email_id": f"{i:064x}",
            "label": "spam" if i % 2 else "legitimate",
            "source": "A",
            "stratum": "x",
        }
        for i in range(4)
    ]
    rows = [
        {"row_hash": it["email_id"], "sender": None, "subject": "s", "body": BODY} for it in items
    ]
    processed = tmp_path / "emails.parquet"
    pq.write_table(pa.Table.from_pylist(rows), processed)
    selection = tmp_path / "sel.json"
    selection.write_text(
        json.dumps({"source_split": source_split, "split_sha256": "x", "items": items})
    )
    return selection, processed


def test_main_fake_end_to_end_writes_result_without_results_row(tmp_path: Path) -> None:
    selection, processed = _fixture(tmp_path)
    results_md = tmp_path / "RESULTS.md"
    args = [
        "--fake-llm",
        "--selection",
        str(selection),
        "--processed",
        str(processed),
        "--results-dir",
        str(tmp_path / "results"),
        "--results-md",
        str(results_md),
    ]
    assert run_eval.main(args) == 0
    files = list((tmp_path / "results").glob("*.json"))
    assert len(files) == 1
    result = json.loads(files[0].read_text())
    assert result["summary"]["emails"] == 4
    assert result["config"]["prediction_standin"] == "eval-no-model"
    assert not results_md.exists()  # fake runs never become RESULTS.md rows


def test_main_refuses_test_selection(tmp_path: Path) -> None:
    selection, processed = _fixture(tmp_path, source_split="test")
    args = [
        "--fake-llm",
        "--selection",
        str(selection),
        "--processed",
        str(processed),
        "--results-dir",
        str(tmp_path / "r"),
    ]
    assert run_eval.main(args) == 2


def test_results_row_and_header(tmp_path: Path) -> None:
    result = {
        "config": {
            "set_label": "validation",
            "investigation_prompt": "investigation@v2",
            "explanation_prompt": "explanation@v1",
            "llm_model": "m",
        },
        "summary": run_eval.summarise([]),
    }
    row = run_eval.results_row("run1", result)
    md = tmp_path / "RESULTS.md"
    run_eval.append_results_row(md, row)
    run_eval.append_results_row(md, row)
    text = md.read_text()
    assert text.count("# Agent evaluation results") == 1
    assert text.count("[run1](results/run1.json)") == 2
    assert "no human gold set" in text


def test_rubric_raise_is_counted() -> None:
    medium = {**_inv("Verify your password"), "risk_level": "medium"}
    llm = FakeLLMClient({InvestigationResult: [medium], ExplanationResult: [EXPL]})
    item = {"email_id": "d" * 64, "label": "spam", "source": "Nazario"}
    records = run_eval.run(llm, _cfg(), [item], {item["email_id"]: EMAIL})
    assert records[0]["risk_level"] == "high"
    assert records[0]["risk_raised_by_rubric"] is True
    assert run_eval.summarise(records)["risk_raised_by_rubric"] == 1
