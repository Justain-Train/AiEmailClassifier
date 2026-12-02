"""AG-7 eval runner: run the agents over a fixed email sample and compute label-free metrics.

    uv run --env-file .env python agents/eval/run_eval.py --investigation-prompt investigation@v2
    uv run --env-file .env python agents/eval/run_eval.py --limit 3     # quick smoke run

There is no human gold set (PRD D-20) and no rater study (D-21), so only metrics that need no
annotations are computed (AGENTS.md §8.2):
- grounding rate of the **first** answer (before any corrective retry) and after retries;
- run status: succeeded / invalid_output / failed, corrective-retry rate;
- explanation validity (``validate_explanation``) on the first answer;
- latency p50/p95 per agent and end to end; tokens; cost per email and per 1,000 emails;
- rubric: how often the D-15 risk floor had to raise the model's risk (PRD D-22);
- descriptive only: tactics, risk, ``likely_phishing`` and ``agent_assessment`` per dataset label.
  These are not accuracy numbers.

Stand-ins until ML-2/ML-3 exist (recorded in every result file):
- prediction: ``eval-no-model``, P(spam) = 0.5, no features. It is deliberately
  uninformative: the true dataset label is never shown to the agents.
- features: URLs (exact body substrings) and sender domain extracted here; no lexicons.

Writes ``agents/eval/results/<run_id>.json`` (no email text, no quotes) and appends a
"validation" row to ``agents/eval/RESULTS.md``. Email text is never logged or stored.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pyarrow.parquet as pq
from pydantic import BaseModel

from agents.config import AgentConfig
from agents.grounding import validate_explanation, validate_investigation
from agents.llm import LLMClient, LLMResult
from agents.orchestrator import Orchestrator
from contracts.agents import AgentOutcome, AgentRunMeta, ExplanationResult, InvestigationResult
from contracts.email import EmailInput
from contracts.ml import EmailFeatures, MLPrediction, UrlInfo

REPO = Path(__file__).resolve().parents[2]
SELECTION = REPO / "agents" / "eval" / "gold" / "dev_selection.json"
PROCESSED = REPO / "data" / "processed" / "emails_v1.parquet"
RESULTS_DIR = REPO / "agents" / "eval" / "results"
RESULTS_MD = REPO / "agents" / "eval" / "RESULTS.md"
LABELS = ("legitimate", "spam")

STANDIN_MODEL_VERSION = "eval-no-model"
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.IGNORECASE)
_SHORTENERS = frozenset({"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd"})
_FREEMAIL = frozenset({"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com"})

log = logging.getLogger("agents.eval")


# --------------------------------------------------------------------------------------------
# Stand-ins (until ML-2 / ML-3)
# --------------------------------------------------------------------------------------------


def standin_prediction() -> MLPrediction:
    """Uninformative: never derived from the dataset label."""
    return MLPrediction(
        label="legitimate",
        confidence=0.5,
        probabilities={"legitimate": 0.5, "spam": 0.5},
        model_version=STANDIN_MODEL_VERSION,
        relevant_features=[],
        latency_ms=0.0,
    )


def _sender_parts(sender: str | None) -> tuple[str | None, str | None]:
    if not sender:
        return None, None
    m = re.search(r"<([^<>@\s]+@([^<>\s]+))>", sender)
    if m:
        name = sender[: m.start()].strip().strip('"') or None
        return name, m.group(2).lower().rstrip(".")
    m = re.search(r"[^@\s]+@([^\s>]+)", sender)
    return None, (m.group(1).lower().rstrip(".") if m else None)


def standin_features(email: EmailInput) -> EmailFeatures:
    urls: list[UrlInfo] = []
    for raw in _URL_RE.findall(email.body):
        url = raw.rstrip(".,;:!?")
        host = (urlparse(url if "://" in url else f"http://{url}").hostname or "").lower()
        urls.append(
            UrlInfo(
                url=url,
                domain=host,
                is_ip_host=bool(re.fullmatch(r"[\d.]+", host)),
                is_shortener=host in _SHORTENERS,
                has_at_symbol="@" in url,
                num_subdomains=max(host.count(".") - 1, 0),
                tld=host.rsplit(".", 1)[-1] if "." in host else "",
            )
        )
    display, domain = _sender_parts(email.sender)
    text = f"{email.subject}\n{email.body}"
    letters = [c for c in text if c.isalpha()]
    return EmailFeatures(
        urls=urls,
        sender_domain=domain,
        sender_display_name=display,
        display_name_domain_mismatch=None,
        is_freemail_sender=(domain in _FREEMAIL) if domain else None,
        num_urls=len(urls),
        body_length=len(email.body),
        uppercase_ratio=(sum(c.isupper() for c in letters) / len(letters)) if letters else 0.0,
        exclamation_count=text.count("!"),
        urgency_terms=[],
        credential_terms=[],
        money_terms=[],
        has_html=False,
    )


# --------------------------------------------------------------------------------------------
# Recording client: captures each raw (pre-grounding) answer
# --------------------------------------------------------------------------------------------


@dataclass
class RecordingLLM:
    inner: LLMClient
    raw: list[BaseModel] = field(default_factory=list)

    def generate[M: BaseModel](self, *, system: str, user: str, schema: type[M]) -> LLMResult[M]:
        res = self.inner.generate(system=system, user=user, schema=schema)
        self.raw.append(res.parsed)
        return res


# --------------------------------------------------------------------------------------------
# Per-email record
# --------------------------------------------------------------------------------------------


def _meta(outcome: AgentOutcome, agent: str) -> AgentRunMeta | None:
    return next((r for r in outcome.runs if r.agent == agent), None)


def email_record(
    item: dict[str, str],
    email: EmailInput,
    features: EmailFeatures,
    outcome: AgentOutcome,
    raw: list[BaseModel],
    wall_ms: float,
) -> dict[str, Any]:
    """Everything measured for one email. Contains no email text and no quotes."""
    inv_meta, exp_meta = _meta(outcome, "investigation"), _meta(outcome, "explanation")
    first_inv = next((r for r in raw if isinstance(r, InvestigationResult)), None)
    first_items = first_rejected = 0
    if first_inv is not None:
        report = validate_investigation(first_inv, email, features)
        first_items = len(first_inv.evidence) + len(first_inv.suspicious_elements)
        first_rejected = report.rejected
    first_exp = next((r for r in raw if isinstance(r, ExplanationResult)), None)
    exp_first_failures = (
        len(validate_explanation(first_exp, outcome.investigation))
        if first_exp is not None and outcome.investigation is not None
        else None
    )
    inv = outcome.investigation
    last_inv = next((r for r in reversed(raw) if isinstance(r, InvestigationResult)), None)
    # The model's own risk vs the stored one: a difference means the D-15 floor fired (D-22).
    risk_raised = bool(
        inv is not None and last_inv is not None and inv.risk_level != last_inv.risk_level
    )
    runs = [m for m in (inv_meta, exp_meta) if m is not None]
    return {
        "email_id": item["email_id"],
        "dataset_label": item["label"],
        "source": item["source"],
        "num_urls_extracted": len(features.urls),
        "investigation": _run_fields(inv_meta),
        "explanation": _run_fields(exp_meta),
        "first_answer_items": first_items,
        "first_answer_rejected": first_rejected,
        "explanation_first_answer_failures": exp_first_failures,
        "tactics": sorted(inv.tactics) if inv else None,
        "risk_level": inv.risk_level if inv else None,
        "risk_raised_by_rubric": risk_raised,
        "likely_phishing": inv.likely_phishing if inv else None,
        "agent_assessment": inv.agent_assessment if inv else None,
        "final_evidence": len(inv.evidence) if inv else None,
        "final_suspicious_elements": len(inv.suspicious_elements) if inv else None,
        "cost_usd": sum(m.cost_usd for m in runs),
        "input_tokens": sum(m.input_tokens for m in runs),
        "output_tokens": sum(m.output_tokens for m in runs),
        "end_to_end_ms": wall_ms,
    }


def _run_fields(m: AgentRunMeta | None) -> dict[str, Any] | None:
    if m is None:
        return None
    return {
        "status": m.status,
        "error": m.error,
        "attempts": m.attempts,
        "grounding_rejected": m.grounding_rejected,
        "latency_ms": m.latency_ms,
        "input_tokens": m.input_tokens,
        "output_tokens": m.output_tokens,
        "cost_usd": m.cost_usd,
        "prompt_version": m.prompt_version,
        "llm_model": m.llm_model,
    }


# --------------------------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------------------------


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, round(q * (len(ordered) - 1))))
    return ordered[k]


def _rate(num: int, den: int) -> float | None:
    return num / den if den else None


def _status_counts(records: list[dict[str, Any]], agent: str) -> dict[str, int]:
    out = {"succeeded": 0, "invalid_output": 0, "failed": 0, "not_run": 0}
    for r in records:
        run = r[agent]
        out[run["status"] if run else "not_run"] += 1
    return out


def summarise(records: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(records)
    inv_runs = [r["investigation"] for r in records if r["investigation"]]
    exp_runs = [r["explanation"] for r in records if r["explanation"]]
    items = sum(r["first_answer_items"] for r in records)
    rejected = sum(r["first_answer_rejected"] for r in records)
    final_kept = sum(
        (r["final_evidence"] or 0) + (r["final_suspicious_elements"] or 0) for r in records
    )
    final_rejected = sum(
        r["investigation"]["grounding_rejected"] for r in records if r["investigation"]
    )
    exp_checked = [r for r in records if r["explanation_first_answer_failures"] is not None]
    costs = [r["cost_usd"] for r in records]
    inv_status = _status_counts(records, "investigation")
    descriptive: dict[str, Any] = {}
    for label in LABELS:
        group = [r for r in records if r["dataset_label"] == label and r["tactics"] is not None]
        tactic_counts: dict[str, int] = {}
        for r in group:
            for t in r["tactics"]:
                tactic_counts[t] = tactic_counts.get(t, 0) + 1
        descriptive[label] = {
            "emails_with_investigation": len(group),
            "likely_phishing": sum(1 for r in group if r["likely_phishing"]),
            "risk_level": {
                lvl: sum(1 for r in group if r["risk_level"] == lvl)
                for lvl in ("low", "medium", "high")
            },
            "agent_assessment": {
                a: sum(1 for r in group if r["agent_assessment"] == a)
                for a in ("legitimate", "spam", "uncertain")
            },
            "with_any_tactic": sum(1 for r in group if r["tactics"]),
            "tactic_counts": dict(sorted(tactic_counts.items())),
        }
    return {
        "emails": n,
        "investigation_status": inv_status,
        "explanation_status": _status_counts(records, "explanation"),
        "investigation_failure_rate": _rate(inv_status["failed"] + inv_status["invalid_output"], n),
        "investigation_retry_rate": _rate(
            sum(1 for r in inv_runs if r["attempts"] > 1), len(inv_runs)
        ),
        "grounding_rate_first_answer": _rate(items - rejected, items),
        "first_answer_items": items,
        "first_answer_rejected": rejected,
        "grounding_rate_final": _rate(final_kept, final_kept + final_rejected),
        "risk_raised_by_rubric": sum(1 for r in records if r.get("risk_raised_by_rubric")),
        "explanation_valid_first_answer_rate": _rate(
            sum(1 for r in exp_checked if r["explanation_first_answer_failures"] == 0),
            len(exp_checked),
        ),
        "latency_ms": {
            "investigation_p50": _pct([r["latency_ms"] for r in inv_runs], 0.5),
            "investigation_p95": _pct([r["latency_ms"] for r in inv_runs], 0.95),
            "explanation_p50": _pct([r["latency_ms"] for r in exp_runs], 0.5),
            "explanation_p95": _pct([r["latency_ms"] for r in exp_runs], 0.95),
            "end_to_end_p50": _pct([r["end_to_end_ms"] for r in records], 0.5),
            "end_to_end_p95": _pct([r["end_to_end_ms"] for r in records], 0.95),
        },
        "tokens": {
            "input_total": sum(r["input_tokens"] for r in records),
            "output_total": sum(r["output_tokens"] for r in records),
        },
        "cost_usd": {
            "total": sum(costs),
            "mean_per_email": statistics.fmean(costs) if costs else None,
            "per_1000_routed_emails": statistics.fmean(costs) * 1000 if costs else None,
        },
        "descriptive_by_dataset_label": descriptive,
    }


# --------------------------------------------------------------------------------------------
# I/O
# --------------------------------------------------------------------------------------------


def load_emails(processed: Path, ids: set[str]) -> dict[str, EmailInput]:
    table = pq.read_table(processed, columns=["row_hash", "sender", "subject", "body"])
    out: dict[str, EmailInput] = {}
    for h, sender, subject, body in zip(
        table.column("row_hash").to_pylist(),
        table.column("sender").to_pylist(),
        table.column("subject").to_pylist(),
        table.column("body").to_pylist(),
        strict=True,
    ):
        if h in ids:
            out[h] = EmailInput(sender=sender, subject=subject or "", body=body)
    return out


def git_sha() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def _fmt(x: float | None, kind: str) -> str:
    if x is None:
        return "—"
    if kind == "pct":
        return f"{100 * x:.1f} %"
    if kind == "ms":
        return f"{x / 1000:.1f} s"
    return f"${x:.4f}"


_COLUMNS = (
    "run",
    "set",
    "investigation prompt",
    "explanation prompt",
    "model",
    "emails",
    "inv. succeeded",
    "grounding (1st answer)",
    "grounding (final)",
    "retry rate",
    "expl. valid (1st)",
    "latency p50 / p95 (end to end)",
    "cost / email",
)
RESULTS_HEADER = (
    "# Agent evaluation results (AG-7 / AG-8)\n\n"
    "Generated by `agents/eval/run_eval.py`; every row links to its result file. "
    "There is **no human gold set** (PRD D-20) and **no rater study** (D-21): these are "
    "label-free metrics only, and nothing here measures whether the agents' tactics, risk or "
    "phishing flags are correct. Rows marked *validation* use the `val_sel` sample; *test* rows "
    "are reserved for the final AG-8 run after the prompt freeze (gate G3).\n\n"
    "Stand-ins until ML-2/ML-3 exist: an uninformative prediction (`eval-no-model`, "
    "P(spam) = 0.5) and minimal URL/sender features extracted in the runner.\n\n"
    "| " + " | ".join(_COLUMNS) + " |\n"
    "|" + "---|" * len(_COLUMNS) + "\n"
)


def results_row(run_id: str, result: dict[str, Any]) -> str:
    cfg, s = result["config"], result["summary"]
    lat = s["latency_ms"]
    cells = [
        f"[{run_id}](results/{run_id}.json)",
        cfg["set_label"],
        cfg["investigation_prompt"],
        cfg["explanation_prompt"],
        cfg["llm_model"],
        str(s["emails"]),
        f"{s['investigation_status']['succeeded']}/{s['emails']}",
        _fmt(s["grounding_rate_first_answer"], "pct"),
        _fmt(s["grounding_rate_final"], "pct"),
        _fmt(s["investigation_retry_rate"], "pct"),
        _fmt(s["explanation_valid_first_answer_rate"], "pct"),
        f"{_fmt(lat['end_to_end_p50'], 'ms')} / {_fmt(lat['end_to_end_p95'], 'ms')}",
        _fmt(s["cost_usd"]["mean_per_email"], "usd"),
    ]
    return "| " + " | ".join(cells) + " |\n"


def append_results_row(path: Path, row: str) -> None:
    if not path.exists():
        path.write_text(RESULTS_HEADER)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(row)


# --------------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------------


def run(
    llm: LLMClient,
    cfg: AgentConfig,
    items: list[dict[str, str]],
    emails: dict[str, EmailInput],
    *,
    pause_s: float = 0.0,
) -> list[dict[str, Any]]:
    recorder = RecordingLLM(llm)
    orch = Orchestrator(recorder, cfg)
    prediction = standin_prediction()
    records: list[dict[str, Any]] = []
    for i, item in enumerate(items, start=1):
        email = emails[item["email_id"]]
        features = standin_features(email)
        recorder.raw = []
        start = time.monotonic()
        outcome = orch.run(email, prediction, features)
        wall_ms = (time.monotonic() - start) * 1000
        rec = email_record(item, email, features, outcome, recorder.raw, wall_ms)
        records.append(rec)
        inv = rec["investigation"] or {}
        log.info(
            "%d/%d %s investigation=%s explanation=%s",
            i,
            len(items),
            item["email_id"][:12],
            inv.get("status"),
            (rec["explanation"] or {}).get("status"),
        )
        if pause_s and i < len(items):
            time.sleep(pause_s)
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=SELECTION)
    parser.add_argument("--processed", type=Path, default=PROCESSED)
    parser.add_argument("--investigation-prompt", default=None)
    parser.add_argument("--explanation-prompt", default=None)
    parser.add_argument("--limit", type=int, help="first N emails only (smoke run, not recorded)")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds between emails")
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--results-md", type=Path, default=RESULTS_MD)
    parser.add_argument("--fake-llm", action="store_true", help="FakeLLMClient (no network)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    overrides: dict[str, Any] = {"routing_legit_threshold": 0.5}
    if args.investigation_prompt:
        overrides["investigation_prompt"] = args.investigation_prompt
    if args.explanation_prompt:
        overrides["explanation_prompt"] = args.explanation_prompt
    if args.fake_llm:
        overrides.setdefault("llm_model", "fake")
    cfg = AgentConfig(**overrides)

    llm: LLMClient
    if args.fake_llm:
        from agents.llm import FakeLLMClient

        llm = FakeLLMClient()
    else:
        from agents.llm import GeminiLLMClient

        llm = GeminiLLMClient(cfg)

    selection = json.loads(args.selection.read_text())
    if selection["source_split"] == "test":
        print("Test-split runs are AG-8 only, after the prompt freeze (gate G3).", file=sys.stderr)
        return 2
    items: list[dict[str, str]] = (
        selection["items"][: args.limit] if args.limit else selection["items"]
    )
    emails = load_emails(args.processed, {i["email_id"] for i in items})
    missing = [i["email_id"] for i in items if i["email_id"] not in emails]
    if missing:
        print(f"{len(missing)} selected emails not found in {args.processed}", file=sys.stderr)
        return 1

    records = run(llm, cfg, items, emails, pause_s=args.pause)
    run_id = (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        + f"-{cfg.investigation_prompt.replace('@', '-')}"
        + ("-fake" if args.fake_llm else "")
        + (f"-limit{args.limit}" if args.limit else "")
    )
    result: dict[str, Any] = {
        "run_id": run_id,
        "config": {
            "set_label": "validation" + (" (smoke)" if args.limit else ""),
            "selection": str(args.selection.relative_to(REPO))
            if args.selection.is_relative_to(REPO)
            else str(args.selection),
            "split_sha256": selection.get("split_sha256"),
            "source_split": selection["source_split"],
            "investigation_prompt": cfg.investigation_prompt,
            "explanation_prompt": cfg.explanation_prompt,
            "llm_model": cfg.llm_model,
            "llm_max_retries": cfg.llm_max_retries,
            "price_input_per_mtok": cfg.llm_price_input_per_mtok,
            "price_output_per_mtok": cfg.llm_price_output_per_mtok,
            "prediction_standin": STANDIN_MODEL_VERSION,
            "features_standin": "eval-minimal (URLs + sender domain; ML-2 pending)",
            "git_sha": git_sha(),
            "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "summary": summarise(records),
        "emails": records,
    }
    args.results_dir.mkdir(parents=True, exist_ok=True)
    out = args.results_dir / f"{run_id}.json"
    out.write_text(json.dumps(result, indent=2) + "\n")
    if not args.limit and not args.fake_llm:
        append_results_row(args.results_md, results_row(run_id, result))
    print(f"Wrote {out}")
    print(
        json.dumps(
            {k: v for k, v in result["summary"].items() if k != "descriptive_by_dataset_label"},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
