from pathlib import Path

import pandas as pd
import pytest

from ml.data.inspection import (
    combined_file_check,
    counts_by_source_label,
    duplicate_stats,
    exact_key,
    inspect,
    normalise_for_dedup,
    normalised_key,
    null_rates,
    single_class_sources,
    url_signals,
)
from ml.data.raw import SOURCES, SourceFrame, load_source
from ml.scripts.inspect_data import render_report


def _source(name: str, rows: list[dict[str, object]]) -> SourceFrame:
    df = pd.DataFrame(rows)
    present = frozenset(df.columns) | {"source"}
    for column in ("sender", "receiver", "date", "subject", "urls"):
        if column not in df.columns:
            df[column] = pd.NA
    df["source"] = name
    cols = ["source", "sender", "receiver", "date", "subject", "body", "urls", "label"]
    return SourceFrame(name=name, frame=df[cols], present_columns=present)


@pytest.fixture
def sources() -> list[SourceFrame]:
    return [
        _source(
            "CEAS_08",
            [
                {
                    "sender": "a@x.com",
                    "date": "Tue, 05 Aug 2008",
                    "subject": "Hi",
                    "body": "see http://x.com",
                    "urls": 1,
                    "label": 0,
                },
                {
                    "sender": None,
                    "date": "1 Jan 2008",
                    "subject": "Win",
                    "body": "WIN NOW",
                    "urls": 1,
                    "label": 1,
                },
                {
                    "sender": "c@x.com",
                    "date": "garbage",
                    "subject": " ",
                    "body": "win  now",
                    "urls": 0,
                    "label": 1,
                },
            ],
        ),
        _source(
            "Enron",
            [
                {"subject": "re : hpl", "body": "see http : / / www . enron . com", "label": 0},
                {"subject": "re : hpl", "body": "see http : / / www . enron . com", "label": 0},
            ],
        ),
        _source(
            "Nazario",
            [
                {
                    "sender": "p@q.com",
                    "date": "2018",
                    "subject": "verify",
                    "body": "click here",
                    "urls": 1,
                    "label": 1,
                }
            ],
        ),
    ]


def test_counts_and_single_class_sources(sources: list[SourceFrame]) -> None:
    df = pd.concat([s.frame for s in sources], ignore_index=True)
    counts = counts_by_source_label(df)
    assert counts["CEAS_08"] == {"legitimate": 1, "spam": 2, "total": 3}
    assert counts["Enron"] == {"legitimate": 2, "spam": 0, "total": 2}
    assert counts["ALL"] == {"legitimate": 3, "spam": 3, "total": 6}
    assert single_class_sources(counts) == {"Enron": "legitimate", "Nazario": "spam"}


def test_null_rates_count_blank_strings_and_mark_absent_columns(
    sources: list[SourceFrame],
) -> None:
    rates = null_rates(sources)
    assert rates["CEAS_08"]["sender"] == pytest.approx(1 / 3)
    assert rates["CEAS_08"]["subject"] == pytest.approx(1 / 3)  # whitespace-only subject
    assert rates["Enron"]["sender"] is None


def test_normalisation_folds_case_whitespace_and_compatibility_forms() -> None:
    assert normalise_for_dedup("  WIN\u00a0 \n now ") == "win now"
    assert normalise_for_dedup("ﬁle") == "file"  # NFKC ligature
    assert normalised_key("Hi", "WIN NOW") == normalised_key("hi", "win  now")
    assert exact_key("Hi", "WIN NOW") != exact_key("hi", "win  now")
    assert exact_key(None, "b") == exact_key("", "b")


def test_duplicate_stats_counts_conflicts_and_cross_source() -> None:
    df = pd.DataFrame(
        {
            "source": ["A", "A", "B", "B", "A"],
            "label": [0, 0, 0, 1, 0],
        }
    )
    key = pd.Series(["k1", "k1", "k1", "k2", "k2"])
    stats = duplicate_stats(df, key)
    assert stats["unique_keys"] == 2
    assert stats["duplicate_rows"] == 3
    assert stats["conflicting_keys"] == 1  # k2 has both labels
    assert stats["conflicting_rows"] == 2
    assert stats["cross_source_keys"] == 2
    assert stats["by_source"]["A"]["duplicate_rows"] == 1
    assert stats["by_source"]["B"]["duplicate_rows"] == 0


def test_url_signals_detect_flag_without_url_and_tokenised_urls(
    sources: list[SourceFrame],
) -> None:
    df = pd.concat([s.frame for s in sources], ignore_index=True)
    urls = url_signals(df)
    assert urls["urls_column_values"] == [0, 1]
    assert urls["flagged_without_body_url_by_source"] == {"CEAS_08": 1, "Nazario": 1}
    assert urls["flag_vs_body_agreement_by_source"]["Nazario"] == 0.0
    assert urls["body_contains_url_rate"]["Enron"]["legitimate"] == 0.0
    assert urls["body_contains_tokenised_url_rate"]["Enron"]["legitimate"] == 1.0


def test_combined_file_check_compares_label_counts(sources: list[SourceFrame]) -> None:
    df = pd.concat([s.frame for s in sources], ignore_index=True)
    combined = pd.DataFrame({"text_combined": ["a b"] * 6, "label": [0, 0, 0, 1, 1, 1]})
    check = combined_file_check(combined, df)
    assert check["counts_match_sources"] is True
    assert check["exact_duplicate_rows"] == 5
    assert check["share_rows_with_uppercase"] == 0.0
    mismatch = combined_file_check(combined.iloc[:5], df)
    assert mismatch["counts_match_sources"] is False


def test_inspect_and_report_end_to_end(tmp_path: Path) -> None:
    """Every real source name, tiny synthetic rows: the report renders without errors."""
    rows_with_meta = [
        {
            "sender": "a@x.com",
            "receiver": "b@y.com",
            "date": "Mon, 1 Sep 2008",
            "subject": "Hello",
            "body": "Visit http://example.com",
            "urls": 1,
            "label": 0,
        },
        {
            "sender": "c@z.com",
            "receiver": "b@y.com",
            "date": "Mon, 1 Sep 2008",
            "subject": "Prize",
            "body": "You WIN",
            "urls": 0,
            "label": 1,
        },
    ]
    rows_plain = [
        {"subject": "re : enron", "body": "the ect hou meeting", "label": 0},
        {"subject": "cheap", "body": "buy now , cheap", "label": 1},
    ]
    for name in SOURCES:
        rows = rows_plain if name in {"Enron", "Ling"} else rows_with_meta
        pd.DataFrame(rows).to_csv(tmp_path / f"{name}.csv", index=False)
    sources = [load_source(tmp_path, name) for name in SOURCES]
    combined = pd.DataFrame({"text_combined": ["x"] * 12, "label": [0, 1] * 6})

    stats = inspect(sources, combined)
    stats["meta"] = {"dataset": "test", "generated_at": "now", "git_sha": "abc", "raw_files": {}}
    report = render_report(stats)

    assert stats["counts"]["ALL"] == {"legitimate": 6, "spam": 6, "total": 12}
    assert stats["combined_file"]["counts_match_sources"] is True
    assert "# Dataset report (TASKS ML-0)" in report
    assert "| ALL | 6 | 6 | 12 | 50.0 % |" in report
