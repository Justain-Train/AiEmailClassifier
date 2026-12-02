"""Validate gold annotations against ANNOTATION.md (TASKS AG-6).

    uv run python agents/eval/validate_gold.py agents/eval/gold/raw/a1.jsonl [...]

Checks every record (one JSON object per line):
- shape and literals (``Tactic``, ``RiskLevel``, ``Location`` from ``contracts``);
- the email is in that gold split's selection file;
- consistency rules (ANNOTATION.md §2, §4; PRD D-15);
- every evidence quote is grounded in the original email with the agents' own check
  (``agents.grounding``, AGENTS.md §5).

Packet files (``work/*_packet.jsonl``) carry an ``email`` and ``dataset_label`` field for the
annotator; both are ignored here, and the email text is loaded from the processed dataset.

``--export DIR`` writes each file's records to ``DIR/<same name>`` with only the gold fields
(no email text), and only if the file has no problems. Commit the exported files, never the
annotators' working copies (ANNOTATION.md §7).
URL evidence is checked against the body for now and reported as provisional, because the URL
extractor (ML-2) does not exist yet.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agents.grounding import check_evidence, normalize_ws
from contracts.agents import Evidence, Location, RiskLevel, Tactic
from contracts.email import EmailInput
from contracts.ml import EmailFeatures

REPO = Path(__file__).resolve().parents[2]
PROCESSED = REPO / "data" / "processed" / "emails_v1.parquet"
GOLD_DIR = REPO / "agents" / "eval" / "gold"

PHISHING_TACTICS: frozenset[str] = frozenset(
    {
        "credential_request",
        "payment_request",
        "sender_spoofing",
        "brand_impersonation",
        "authority_impersonation",
    }
)
HARVEST_TACTICS: frozenset[str] = frozenset({"credential_request", "payment_request"})
MAX_EVIDENCE = 3


class GoldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str = Field(min_length=1)
    location: Location
    tactic: Tactic


class GoldRecord(BaseModel):
    # Packet-only helper fields are allowed and ignored.
    model_config = ConfigDict(extra="ignore")
    email_id: str
    split: Literal["dev", "test"]
    annotator: str
    adjudicated: bool = False
    tactics: list[Tactic]
    likely_phishing: bool | None
    risk_level: RiskLevel | None
    evidence: list[GoldEvidence]
    notes: str = ""


def rule_errors(rec: GoldRecord) -> list[str]:
    """Consistency rules. A record with ``notes == "skip"`` is exempt (ANNOTATION.md §6.4)."""
    if rec.notes.strip().lower() == "skip":
        return []
    errs: list[str] = []
    if not rec.annotator.strip():
        errs.append("annotator is empty")
    if rec.likely_phishing is None:
        errs.append("likely_phishing is not set")
    if rec.risk_level is None:
        errs.append("risk_level is not set")
    tactics = set(rec.tactics)
    if len(tactics) != len(rec.tactics):
        errs.append("tactics has duplicates")
    if not tactics:
        if rec.evidence:
            errs.append("no tactics but evidence is not empty")
        if rec.likely_phishing:
            errs.append("no tactics but likely_phishing is true")
        if rec.risk_level not in (None, "low"):
            errs.append("no tactics but risk_level is not low")
        return errs
    if not 1 <= len(rec.evidence) <= MAX_EVIDENCE:
        errs.append(f"needs 1-{MAX_EVIDENCE} evidence spans, has {len(rec.evidence)}")
    covered = {e.tactic for e in rec.evidence}
    if covered - tactics:
        errs.append(f"evidence for unlisted tactics: {sorted(covered - tactics)}")
    if len(covered) < min(len(tactics), MAX_EVIDENCE):
        errs.append(
            f"evidence covers {len(covered)} tactics; needs one per tactic "
            f"(at least {min(len(tactics), MAX_EVIDENCE)})"
        )
    if rec.likely_phishing and not tactics & PHISHING_TACTICS:
        errs.append("likely_phishing is true without a phishing tactic (ANNOTATION.md §4)")
    if tactics & HARVEST_TACTICS and rec.risk_level not in (None, "high"):
        errs.append("credential/payment request must be risk high (PRD D-15)")
    spoof_with_link = {"sender_spoofing", "suspicious_link"} <= tactics
    if rec.risk_level == "high" and not (tactics & HARVEST_TACTICS or spoof_with_link):
        errs.append("risk high needs a credential/payment request or spoofing plus a link")
    return errs


_NO_FEATURES = EmailFeatures.model_construct(urls=[])


def grounding_errors(rec: GoldRecord, email: EmailInput) -> tuple[list[str], int]:
    """Returns (errors, provisional URL checks)."""
    errs: list[str] = []
    provisional = 0
    for i, ev in enumerate(rec.evidence):
        if ev.location == "url":
            # Every extracted URL is a substring of the body (UrlInfo.url), so a URL quote must
            # at least occur in the body. Re-check against EmailFeatures.urls once ML-2 exists.
            provisional += 1
            if normalize_ws(ev.quote) not in normalize_ws(email.body):
                errs.append(f"evidence[{i}]: url quote not found in body")
            continue
        contract_ev = Evidence(
            id=f"g{i}", tactic=ev.tactic, quote=ev.quote, location=ev.location, rationale="gold"
        )
        reason = check_evidence(contract_ev, email, _NO_FEATURES)
        if reason is not None:
            errs.append(f"evidence[{i}]: {reason}")
    return errs, provisional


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


def selected_ids(gold_dir: Path, split: str) -> set[str]:
    path = gold_dir / f"{split}_selection.json"
    if not path.exists():
        return set()
    data = json.loads(path.read_text())
    ids = {i["email_id"] for i in data["items"]}
    ids |= {h for reserve in data["reserves"].values() for h in reserve}
    return ids


def validate_file(path: Path, processed: Path, gold_dir: Path) -> tuple[list[str], dict[str, int]]:
    """All problems in one file as ``line N: message`` strings (never email text)."""
    problems: list[str] = []
    records: list[tuple[int, GoldRecord]] = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append((n, GoldRecord.model_validate_json(line)))
        except ValidationError as exc:
            for e in exc.errors():
                loc = ".".join(str(p) for p in e["loc"])
                problems.append(f"line {n}: {loc}: {e['type']}")
    seen: dict[tuple[str, str], int] = {}
    allowed = {s: selected_ids(gold_dir, s) for s in ("dev", "test")}
    emails = load_emails(processed, {r.email_id for _, r in records})
    stats = {"records": len(records), "skipped": 0, "provisional_url_checks": 0}
    for n, rec in records:
        key = (rec.email_id, rec.annotator)
        if key in seen:
            problems.append(f"line {n}: duplicate of line {seen[key]} (same email and annotator)")
        seen[key] = n
        if rec.email_id not in allowed[rec.split]:
            problems.append(f"line {n}: email_id is not in the {rec.split} gold selection")
        problems += [f"line {n}: {m}" for m in rule_errors(rec)]
        if rec.notes.strip().lower() == "skip":
            stats["skipped"] += 1
            continue
        email = emails.get(rec.email_id)
        if email is None:
            problems.append(f"line {n}: email_id not found in the processed dataset")
            continue
        errs, provisional = grounding_errors(rec, email)
        stats["provisional_url_checks"] += provisional
        problems += [f"line {n}: {m}" for m in errs]
    return problems, stats


def export_file(path: Path, out_dir: Path) -> Path:
    """Write the gold fields only (``GoldRecord`` drops packet-only fields such as ``email``)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / path.name
    lines = [
        GoldRecord.model_validate_json(line).model_dump_json()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--export", type=Path, help="write text-free gold records to this dir")
    parser.add_argument("--processed", type=Path, default=PROCESSED)
    parser.add_argument("--gold-dir", type=Path, default=GOLD_DIR)
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        problems, stats = validate_file(path, args.processed, args.gold_dir)
        status = "OK" if not problems else f"{len(problems)} problem(s)"
        print(f"{path}: {status} {stats}")
        for p in problems:
            print(f"  {p}")
        failed = failed or bool(problems)
        if args.export is not None and not problems:
            print(f"  exported -> {export_file(path, args.export)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
