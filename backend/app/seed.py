"""BE-6: seed the database with demo emails.

    uv run python -m app.seed                    # 30 emails sampled from val_sel
    uv run python -m app.seed -n 50 --split val_sel
    uv run python -m app.seed --csv my_emails.csv

Each email goes through the same path as `POST /emails` (classify, route, run agents), stored with
`origin='seed'`. Agents run one email at a time so a free-tier Gemini key isn't rate-limited; set
`USE_FAKE_LLM=true` or `AGENTS_ENABLED=false` to seed without LLM calls.

Idempotent: an email whose body hash (`body_sha256`) is already stored is skipped, so re-running
adds nothing. The locked test split is refused (CLAUDE.md rule 6, PRD D-25).
Bodies are never printed or logged; only ids and model labels.
"""

import argparse
import asyncio
import hashlib
import logging
import math
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pandas as pd

from app.db import repositories as repo
from app.db.session import make_engine, make_sessionmaker
from app.deps import build_orchestrator, build_predictor
from app.middleware import configure_logging
from app.schemas import EmailSubmission

__all__ = ["EmailSubmission", "SeedReport", "main", "seed"]
from app.services.analysis_service import AnalysisService
from app.settings import REPO_ROOT, Settings, get_settings, load_env_file

log = logging.getLogger("app.seed")

PROCESSED_PATH = REPO_ROOT / "data" / "processed" / "emails_v1.parquet"
SPLIT_FILE = REPO_ROOT / "data" / "splits" / "v1.json"
SEED_SPLITS = ("val_sel", "val_cal", "train")
#: Readable demo emails: same body-length window as the agent gold sampler (PRD D-18).
MIN_BODY_CHARS, MAX_BODY_CHARS = 50, 5000
RANDOM_SEED = 42


@dataclass(frozen=True)
class SeedReport:
    submitted: int
    skipped_existing: int
    labels: dict[str, int]
    statuses: dict[str, int]


def _text(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def _date(v: Any) -> datetime | None:
    ts = pd.to_datetime(_text(v) or None, errors="coerce", utc=True)
    return None if pd.isna(ts) else ts.to_pydatetime()


def to_submissions(df: pd.DataFrame) -> list[EmailSubmission]:
    """Rows with at least a `body` column -> API submissions (empty sender/receiver -> None)."""
    if "body" not in df.columns:
        raise ValueError(
            "the CSV needs a 'body' column (optional: sender, receiver, subject, date)"
        )
    out = []
    for row in df.to_dict("records"):
        body = row.get("body")
        if not isinstance(body, str) or not body.strip():
            continue
        out.append(
            EmailSubmission(
                sender=_text(row.get("sender")) or None,
                receiver=_text(row.get("receiver")) or None,
                subject=_text(row.get("subject")),
                body=body,
                date=_date(row.get("date")),
            )
        )
    return out


def sample_split(df: pd.DataFrame, n: int, seed: int = RANDOM_SEED) -> pd.DataFrame:
    """Up to `n` rows, spread evenly over label x source strata so every corpus shows up."""
    lengths = df["body"].fillna("").str.len()
    pool = df.loc[(lengths >= MIN_BODY_CHARS) & (lengths <= MAX_BODY_CHARS)]
    if pool.empty or n <= 0:
        return pool.head(0)
    strata = pool.groupby(["label", "source"])
    per = math.ceil(n / strata.ngroups)
    picked = strata.sample(frac=1.0, random_state=seed).groupby(["label", "source"]).head(per)
    return picked.sample(frac=1.0, random_state=seed).head(n).reset_index(drop=True)


def load_split_sample(split: str, n: int) -> pd.DataFrame:
    if split not in SEED_SPLITS:
        raise PermissionError(
            f"seeding from {split!r} is not allowed; use one of {SEED_SPLITS}. "
            "The test split is locked (CLAUDE.md rule 6)."
        )
    from ml.data.splits import Split, load_split  # also refuses "test"

    cols = ["row_hash", "source", "label", "sender", "receiver", "date", "subject", "body"]
    df = load_split(pd.read_parquet(PROCESSED_PATH, columns=cols), SPLIT_FILE, cast(Split, split))
    return sample_split(df, n)


async def seed(service: AnalysisService, subs: list[EmailSubmission]) -> SeedReport:
    """Submit each new email, then run its agents before the next one (sequential on purpose)."""
    hashes = [hashlib.sha256(s.body.encode()).hexdigest() for s in subs]
    async with service.sessionmaker() as session:
        existing = await repo.existing_body_hashes(session, hashes)
    labels: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    submitted = skipped = 0
    seen: set[str] = set()
    for i, (sub, h) in enumerate(zip(subs, hashes, strict=True), 1):
        if h in existing or h in seen:
            skipped += 1
            continue
        seen.add(h)
        async with service.sessionmaker() as session:
            detail, run_agents = await service.submit(session, sub, origin="seed")
        if run_agents:
            await service.run_agents(detail.id)
        async with service.sessionmaker() as session:
            final = await service.get_detail(session, detail.id)
        submitted += 1
        label = final.classification.label if final.classification else "none"
        labels[label] += 1
        statuses[final.status] += 1
        print(f"[{i}/{len(subs)}] {detail.id} label={label} status={final.status}", flush=True)
    return SeedReport(submitted, skipped, dict(labels), dict(statuses))


async def run(settings: Settings, subs: list[EmailSubmission]) -> SeedReport:
    predictor = build_predictor(settings)
    orchestrator = build_orchestrator(settings, predictor)
    engine = make_engine(settings.database_url)
    try:
        return await seed(AnalysisService(predictor, orchestrator, make_sessionmaker(engine)), subs)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--split", default="val_sel", help=f"one of {SEED_SPLITS} (default val_sel)")
    src.add_argument("--csv", type=Path, help="CSV with body[, sender, receiver, subject, date]")
    ap.add_argument("-n", type=int, default=30, help="emails to seed (default 30)")
    args = ap.parse_args(argv)

    load_env_file()
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        if args.csv:
            df = pd.read_csv(args.csv).head(args.n)
        else:
            df = load_split_sample(args.split, args.n)
        subs = to_submissions(df)
    except (PermissionError, ValueError, FileNotFoundError) as exc:
        print(f"seed: {exc}", file=sys.stderr)
        return 2
    report = asyncio.run(run(settings, subs))
    print(
        f"seeded {report.submitted}, skipped {report.skipped_existing} already stored; "
        f"labels {report.labels}; statuses {report.statuses}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
