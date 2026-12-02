"""BE-6: seed script. Stub predictor/orchestrator, real test database."""

from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from app import seed as seed_mod
from app.db.session import make_engine, make_sessionmaker
from app.services.analysis_service import AnalysisService
from app.stubs import StubOrchestrator, StubPredictor
from tests.conftest import LEGIT_EMAIL, SPAM_EMAIL


def _rows(database_url: str) -> list[tuple[str, str]]:
    engine = create_engine(database_url)
    with engine.begin() as conn:
        rows = conn.execute(text("SELECT origin, status::text FROM emails ORDER BY created_at"))
        out = [(r[0], r[1]) for r in rows]
    engine.dispose()
    return out


async def _seed(database_url: str, subs: list[seed_mod.EmailSubmission]) -> seed_mod.SeedReport:
    engine = make_engine(database_url)
    try:
        service = AnalysisService(
            StubPredictor(), StubOrchestrator(threshold=0.9), make_sessionmaker(engine)
        )
        return await seed_mod.seed(service, subs)
    finally:
        await engine.dispose()


async def test_seed_runs_agents_and_is_idempotent(database_url: str) -> None:
    subs = seed_mod.to_submissions(pd.DataFrame([SPAM_EMAIL, LEGIT_EMAIL, SPAM_EMAIL]))
    first = await _seed(database_url, subs)
    assert first.submitted == 2 and first.skipped_existing == 1  # duplicate body in the batch
    assert first.labels == {"spam": 1, "legitimate": 1}
    rows = _rows(database_url)
    assert len(rows) == 2
    assert all(origin == "seed" and status == "completed" for origin, status in rows)

    again = await _seed(database_url, subs)
    assert again.submitted == 0 and again.skipped_existing == 3
    assert len(_rows(database_url)) == 2


def test_to_submissions_normalises_fields() -> None:
    df = pd.DataFrame(
        [
            {"sender": "", "receiver": None, "subject": None, "body": "hi there", "date": "x"},
            {"sender": "a@b.c", "body": "  ", "date": "Tue, 1 Dec 2026 10:00:00 +0000"},
            {"sender": "a@b.c", "body": "ok", "date": "Tue, 1 Dec 2026 10:00:00 +0000"},
        ]
    )
    subs = seed_mod.to_submissions(df)
    assert len(subs) == 2  # blank body dropped
    assert subs[0].sender is None and subs[0].receiver is None and subs[0].subject == ""
    assert subs[0].date is None
    assert subs[1].date is not None and subs[1].date.year == 2026
    with pytest.raises(ValueError, match="body"):
        seed_mod.to_submissions(pd.DataFrame([{"text": "x"}]))


def test_sample_split_spreads_strata_and_filters_length() -> None:
    long_ok = "x" * 100
    df = pd.DataFrame(
        [{"label": lbl, "source": src, "body": long_ok} for lbl in (0, 1) for src in "AB"] * 10
        + [
            {"label": 0, "source": "A", "body": "short"},
            {"label": 1, "source": "B", "body": "y" * 6000},
        ]
    )
    out = seed_mod.sample_split(df, 8)
    assert len(out) == 8
    assert out.groupby(["label", "source"]).size().tolist() == [2, 2, 2, 2]
    assert out["body"].str.len().between(50, 5000).all()
    assert out.equals(seed_mod.sample_split(df, 8))  # deterministic


@pytest.mark.parametrize("split", ["test", "nonsense"])
def test_locked_or_unknown_split_is_refused(split: str) -> None:
    with pytest.raises(PermissionError):
        seed_mod.load_split_sample(split, 5)


def test_cli_rejects_csv_without_body(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "x.csv"
    pd.DataFrame([{"text": "x"}]).to_csv(p, index=False)
    assert seed_mod.main(["--csv", str(p)]) == 2
    assert "body" in capsys.readouterr().err
