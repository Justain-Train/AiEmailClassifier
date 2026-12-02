"""Draw the agent gold-set sample (TASKS AG-6, AGENTS.md §8.1, ANNOTATION.md).

    uv run python agents/eval/sample_gold.py --gold-split dev              # 50 from val_sel
    uv run python agents/eval/sample_gold.py --gold-split test --allow-test  # 150 from test

Writes:
- ``agents/eval/gold/<gold_split>_selection.json`` (committed): ids (``row_hash``), dataset label
  and source per item, reserves per stratum, the double-annotated subset, and the hashes of
  the inputs. No email text.
- ``agents/eval/gold/work/<gold_split>_packet.jsonl`` (gitignored): one annotation template per
  email with the original sender, subject and body. Never commit it or paste it anywhere
  (ANNOTATION.md §8).

Test-split access is the single exception to the test-split lock (PRD D-17): it needs
``--allow-test`` and every run is appended to ``artifacts/metrics/test_access_log.jsonl``.

Stratification is label x source with an equal quota per stratum (PRD D-18, *Proposed*).
ML-confidence buckets are not used yet: no trained model exists (ML-3).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[2]
SPLIT_FILE = REPO / "data" / "splits" / "v1.json"
SPLIT_MANIFEST = REPO / "data" / "splits" / "v1.manifest.json"
PROCESSED = REPO / "data" / "processed" / "emails_v1.parquet"
GOLD_DIR = REPO / "agents" / "eval" / "gold"
TEST_ACCESS_LOG = REPO / "artifacts" / "metrics" / "test_access_log.jsonl"

LABEL_NAMES = {0: "legitimate", 1: "spam"}
SOURCE_SPLIT = {"dev": "val_sel", "test": "test"}

#: Defaults per gold split: (emails per label x source stratum, double-annotated count).
#: 10 strata exist (4 sources have both labels, 2 are spam-only): 5 x 10 = 50, 15 x 10 = 150.
DEFAULTS = {"dev": (5, 15), "test": (15, 35)}
SEED = 42
RESERVES_PER_STRATUM = 3
#: Bodies outside this range (cleaned characters) are not sampled: too short to annotate, or
#: too long for the 3-5 minute budget in ANNOTATION.md §6.5.
MIN_BODY_CHARS = 50
MAX_BODY_CHARS = 5000

PACKET_TEMPLATE: dict[str, Any] = {
    "tactics": [],
    "likely_phishing": None,
    "risk_level": None,
    "evidence": [],
    "notes": "",
}


@dataclass(frozen=True)
class Candidate:
    email_id: str
    label: str
    source: str
    body_chars: int


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_sha() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def check_split_file(split_file: Path, manifest_file: Path) -> dict[str, Any]:
    """The split file must match its committed manifest (TESTING.md §2)."""
    manifest: dict[str, Any] = json.loads(manifest_file.read_text())
    actual = sha256_file(split_file)
    if actual != manifest["split_sha256"]:
        raise SystemExit(f"{split_file} does not match {manifest_file} (split_sha256 differs)")
    return manifest


def ids_in_split(split_file: Path, split: str) -> set[str]:
    assignment: dict[str, str] = json.loads(split_file.read_text())
    return {h for h, s in assignment.items() if s == split}


def load_candidates(processed: Path, ids: set[str]) -> list[Candidate]:
    table = pq.read_table(processed, columns=["row_hash", "label", "source", "body_clean"])
    out: list[Candidate] = []
    for h, label, source, body in zip(
        table.column("row_hash").to_pylist(),
        table.column("label").to_pylist(),
        table.column("source").to_pylist(),
        table.column("body_clean").to_pylist(),
        strict=True,
    ):
        if h in ids:
            out.append(Candidate(h, LABEL_NAMES[int(label)], str(source), len(body or "")))
    return out


def select(
    candidates: list[Candidate],
    *,
    per_stratum: int,
    reserves: int,
    seed: int,
    gold_split: str,
    min_chars: int = MIN_BODY_CHARS,
    max_chars: int = MAX_BODY_CHARS,
) -> dict[str, Any]:
    """Deterministic equal-quota sample per label x source, plus reserves for replacements."""
    strata: dict[str, list[Candidate]] = {}
    excluded: dict[str, int] = {}
    for c in candidates:
        key = f"{c.label}/{c.source}"
        if min_chars <= c.body_chars <= max_chars:
            strata.setdefault(key, []).append(c)
        else:
            excluded[key] = excluded.get(key, 0) + 1
    items: list[dict[str, str]] = []
    reserve_ids: dict[str, list[str]] = {}
    shortfall: dict[str, int] = {}
    for key in sorted(strata):
        pool = sorted(strata[key], key=lambda c: c.email_id)
        random.Random(f"{seed}:{gold_split}:{key}").shuffle(pool)
        chosen = pool[:per_stratum]
        if len(chosen) < per_stratum:
            shortfall[key] = per_stratum - len(chosen)
        items += [
            {"email_id": c.email_id, "label": c.label, "source": c.source, "stratum": key}
            for c in chosen
        ]
        reserve_ids[key] = [c.email_id for c in pool[per_stratum : per_stratum + reserves]]
    return {
        "items": items,
        "reserves": reserve_ids,
        "excluded_by_length": dict(sorted(excluded.items())),
        "shortfall": shortfall,
    }


def pick_double(ids: list[str], k: int, seed: int, gold_split: str) -> list[str]:
    return sorted(random.Random(f"{seed}:{gold_split}:double").sample(sorted(ids), k))


def write_packet(
    processed: Path, items: list[dict[str, str]], out: Path, gold_split: str, seed: int
) -> int:
    """Annotation templates with original text, in a shuffled order (no stratum grouping).
    The source corpus is left out so it cannot bias the annotators."""
    wanted = {i["email_id"]: i for i in items}
    table = pq.read_table(processed, columns=["row_hash", "sender", "subject", "body"])
    rows: dict[str, dict[str, Any]] = {}
    for h, sender, subject, body in zip(
        table.column("row_hash").to_pylist(),
        table.column("sender").to_pylist(),
        table.column("subject").to_pylist(),
        table.column("body").to_pylist(),
        strict=True,
    ):
        if h in wanted:
            rows[h] = {"sender": sender, "subject": subject or "", "body": body}
    order = sorted(wanted)
    random.Random(f"{seed}:{gold_split}:packet").shuffle(order)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for email_id in order:
            record = {
                "email_id": email_id,
                "split": gold_split,
                "annotator": "",
                "adjudicated": False,
                "dataset_label": wanted[email_id]["label"],
                "email": rows[email_id],
                **PACKET_TEMPLATE,
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return len(order)


def log_test_access(log: Path, *, rows_read: int, rows_selected: int, split_sha: str) -> None:
    entry = {
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "script": "agents/eval/sample_gold.py",
        "purpose": "agent gold set, test part (AG-6; PRD D-17)",
        "split": "test",
        "rows_read": rows_read,
        "rows_selected": rows_selected,
        "split_sha256": split_sha,
        "git_sha": git_sha(),
    }
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-split", choices=sorted(SOURCE_SPLIT), required=True)
    parser.add_argument("--allow-test", action="store_true")
    parser.add_argument("--per-stratum", type=int)
    parser.add_argument("--double", type=int, help="number of double-annotated emails")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--force", action="store_true", help="overwrite an existing selection")
    parser.add_argument("--split-file", type=Path, default=SPLIT_FILE)
    parser.add_argument("--split-manifest", type=Path, default=SPLIT_MANIFEST)
    parser.add_argument("--processed", type=Path, default=PROCESSED)
    parser.add_argument("--gold-dir", type=Path, default=GOLD_DIR)
    parser.add_argument("--access-log", type=Path, default=TEST_ACCESS_LOG)
    args = parser.parse_args(argv)

    gold_split: str = args.gold_split
    source_split = SOURCE_SPLIT[gold_split]
    if source_split == "test" and not args.allow_test:
        print("The test split is locked; pass --allow-test (PRD D-17).", file=sys.stderr)
        return 2
    per_stratum = args.per_stratum or DEFAULTS[gold_split][0]
    n_double = args.double if args.double is not None else DEFAULTS[gold_split][1]

    selection_path = args.gold_dir / f"{gold_split}_selection.json"
    if selection_path.exists() and not args.force:
        print(
            f"{selection_path} exists. The gold selection is frozen once annotation starts; "
            "rerun with --force only before anyone has annotated.",
            file=sys.stderr,
        )
        return 1

    manifest = check_split_file(args.split_file, args.split_manifest)
    ids = ids_in_split(args.split_file, source_split)
    candidates = load_candidates(args.processed, ids)
    picked = select(
        candidates,
        per_stratum=per_stratum,
        reserves=RESERVES_PER_STRATUM,
        seed=args.seed,
        gold_split=gold_split,
    )
    item_ids = [i["email_id"] for i in picked["items"]]
    if not 0 <= n_double <= len(item_ids):
        print(
            f"--double {n_double} must be between 0 and the {len(item_ids)} selected emails.",
            file=sys.stderr,
        )
        return 2
    if source_split == "test":
        log_test_access(
            args.access_log,
            rows_read=len(candidates),
            rows_selected=len(item_ids),
            split_sha=manifest["split_sha256"],
        )

    selection = {
        "gold_split": gold_split,
        "source_split": source_split,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_sha": git_sha(),
        "seed": args.seed,
        "split_sha256": manifest["split_sha256"],
        "data_sha256": manifest["data_sha256"],
        "stratify_by": ["label", "source"],
        "per_stratum": per_stratum,
        "body_chars_range": [MIN_BODY_CHARS, MAX_BODY_CHARS],
        "confidence_buckets": None,
        "n_items": len(item_ids),
        "excluded_by_length": picked["excluded_by_length"],
        "shortfall": picked["shortfall"],
        "double_annotated": pick_double(item_ids, n_double, args.seed, gold_split),
        "items": picked["items"],
        "reserves": picked["reserves"],
    }
    args.gold_dir.mkdir(parents=True, exist_ok=True)
    selection_path.write_text(json.dumps(selection, indent=2) + "\n")
    packet = args.gold_dir / "work" / f"{gold_split}_packet.jsonl"
    n = write_packet(args.processed, picked["items"], packet, gold_split, args.seed)
    print(f"Selected {n} emails from {source_split} -> {selection_path}; packet: {packet}")
    if picked["shortfall"]:
        print(f"Shortfall per stratum: {picked['shortfall']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
