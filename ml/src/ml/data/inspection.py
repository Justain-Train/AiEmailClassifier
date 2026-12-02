"""Dataset inspection statistics for TASKS ML-0 (ML.md §2.1).

Pure functions over the frames returned by :mod:`ml.data.raw`. Every number in
``ml/reports/dataset_report.md`` comes from here, via ``python -m ml.scripts.inspect_data``.

The "normalised" duplicate key below is an inspection-time approximation (NFKC, casefold,
whitespace collapsed). The canonical cleaning and dedup key used for the splits is defined in
ML-1 (``ml.data.clean``) and may differ, so ML-1 reports its own dedup counts.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

import pandas as pd

from ml.data.raw import CANONICAL_COLUMNS, SourceFrame

LABEL_NAMES: dict[int, str] = {0: "legitimate", 1: "spam"}

#: Columns whose presence and null rates are reported (``source`` and ``label`` are always set).
REPORTED_COLUMNS: tuple[str, ...] = tuple(c for c in CANONICAL_COLUMNS if c not in {"source"})

LENGTH_QUANTILES: tuple[float, ...] = (0.05, 0.25, 0.5, 0.75, 0.95)

#: Candidate corpus artefacts to watch, from a first look at the data. These are *not* the
#: stripping rules: ML-4's source probe finds the real artefacts (ML.md §2.3).
ARTEFACT_PATTERNS: dict[str, str] = {
    "token 'enron'": r"\benron\b",
    "token 'ect'": r"\bect\b",
    "token 'hou'": r"\bhou\b",
    "'content - length'": r"content - length",
    "spaced comma ' , '": r" , ",
    "no uppercase letters": r"^[^A-Z]*$",
}

URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
#: URLs as they appear in the pre-tokenised corpora (Enron, Ling): "http : / / www . x . com".
TOKENISED_URL_PATTERN = re.compile(r"https? : / /|\bwww \. ", re.IGNORECASE)
YEAR_PATTERN = r"\b((?:19|20)\d\d)\b"
_WS = re.compile(r"\s+")


def label_name(label: int) -> str:
    return LABEL_NAMES[label]


def combine(sources: list[SourceFrame]) -> pd.DataFrame:
    return pd.concat([s.frame for s in sources], ignore_index=True)


def _text(value: object) -> str:
    return "" if pd.isna(value) else str(value)


def exact_key(subject: object, body: object) -> str:
    """Hash of the raw subject and body (missing subject treated as empty)."""
    return hashlib.sha256(f"{_text(subject)}\n{_text(body)}".encode()).hexdigest()


def normalise_for_dedup(text: str) -> str:
    """NFKC, casefold, collapse all whitespace. Inspection-only approximation (see module doc)."""
    return _WS.sub(" ", unicodedata.normalize("NFKC", text).casefold()).strip()


def normalised_key(subject: object, body: object) -> str:
    text = f"{normalise_for_dedup(_text(subject))}\n{normalise_for_dedup(_text(body))}"
    return hashlib.sha256(text.encode()).hexdigest()


def is_blank(series: pd.Series) -> pd.Series:
    """True where the value is missing or only whitespace."""
    return series.isna() | series.astype("string").str.strip().eq("")


# --------------------------------------------------------------------------------------------
# Counts and composition
# --------------------------------------------------------------------------------------------


def counts_by_source_label(df: pd.DataFrame) -> dict[str, dict[str, int]]:
    """{source: {"legitimate": n, "spam": n, "total": n}} plus an "ALL" row."""
    table = pd.crosstab(df["source"], df["label"])
    out: dict[str, dict[str, int]] = {}
    for source, row in table.iterrows():
        counts = {label_name(int(lbl)): int(row.get(lbl, 0)) for lbl in LABEL_NAMES}
        counts["total"] = sum(counts.values())
        out[str(source)] = counts
    out["ALL"] = {
        name: sum(v[name] for v in out.values()) for name in [*LABEL_NAMES.values(), "total"]
    }
    return out


def label_composition_by_source(df: pd.DataFrame) -> dict[str, dict[str, float]]:
    """For each label, the share of its rows that come from each source."""
    out: dict[str, dict[str, float]] = {}
    for lbl, name in LABEL_NAMES.items():
        subset = df.loc[df["label"] == lbl, "source"]
        shares = subset.value_counts(normalize=True).sort_index()
        out[name] = {str(k): float(v) for k, v in shares.items()}
    return out


def single_class_sources(counts: dict[str, dict[str, int]]) -> dict[str, str]:
    """Sources whose rows all carry one label: {source: label_name}."""
    out: dict[str, str] = {}
    for source, row in counts.items():
        if source == "ALL":
            continue
        nonzero = [name for name in LABEL_NAMES.values() if row[name] > 0]
        if len(nonzero) == 1:
            out[source] = nonzero[0]
    return out


# --------------------------------------------------------------------------------------------
# Columns and nulls
# --------------------------------------------------------------------------------------------


def column_availability(sources: list[SourceFrame]) -> dict[str, dict[str, bool]]:
    return {s.name: {c: c in s.present_columns for c in REPORTED_COLUMNS} for s in sources}


def null_rates(sources: list[SourceFrame]) -> dict[str, dict[str, float | None]]:
    """Share of missing-or-blank values per present column; ``None`` if the column is absent."""
    out: dict[str, dict[str, float | None]] = {}
    for s in sources:
        out[s.name] = {
            c: float(is_blank(s.frame[c]).mean()) if c in s.present_columns else None
            for c in REPORTED_COLUMNS
        }
    return out


# --------------------------------------------------------------------------------------------
# Duplicates
# --------------------------------------------------------------------------------------------


def duplicate_stats(df: pd.DataFrame, key: pd.Series) -> dict[str, Any]:
    """Duplicate statistics for one key (exact or normalised).

    - ``duplicate_rows``: rows that repeat an earlier row's key (what dedup would remove before
      conflict handling).
    - ``conflicting_keys`` / ``conflicting_rows``: keys seen with both labels, and all rows that
      carry them (ML.md §3 drops these).
    - ``cross_source_keys``: keys that appear in more than one source.
    - ``by_source``: within-source duplicate rows and rate.
    """
    frame = pd.DataFrame({"key": key.values, "label": df["label"].values, "source": df["source"]})
    dup_rows = int(frame["key"].duplicated().sum())
    labels_per_key = frame.groupby("key")["label"].nunique()
    conflicting = labels_per_key[labels_per_key > 1].index
    sources_per_key = frame.groupby("key")["source"].nunique()
    by_source: dict[str, dict[str, float]] = {}
    for source, group in frame.groupby("source"):
        n_dup = int(group["key"].duplicated().sum())
        by_source[str(source)] = {"duplicate_rows": n_dup, "rate": n_dup / len(group)}
    return {
        "rows": len(frame),
        "unique_keys": int(frame["key"].nunique()),
        "duplicate_rows": dup_rows,
        "duplicate_rate": dup_rows / len(frame) if len(frame) else 0.0,
        "conflicting_keys": len(conflicting),
        "conflicting_rows": int(frame["key"].isin(conflicting).sum()),
        "cross_source_keys": int((sources_per_key > 1).sum()),
        "by_source": by_source,
    }


def all_duplicate_stats(df: pd.DataFrame) -> dict[str, Any]:
    exact = pd.Series(
        [exact_key(s, b) for s, b in zip(df["subject"], df["body"], strict=True)], index=df.index
    )
    normalised = pd.Series(
        [normalised_key(s, b) for s, b in zip(df["subject"], df["body"], strict=True)],
        index=df.index,
    )
    return {
        "exact": duplicate_stats(df, exact),
        "normalised": duplicate_stats(df, normalised),
    }


# --------------------------------------------------------------------------------------------
# Lengths and content signals
# --------------------------------------------------------------------------------------------


def _quantiles(values: pd.Series) -> dict[str, float]:
    out = {f"p{int(q * 100)}": float(values.quantile(q)) for q in LENGTH_QUANTILES}
    out["max"] = float(values.max())
    out["mean"] = float(values.mean())
    return out


def length_distributions(df: pd.DataFrame) -> dict[str, dict[str, dict[str, Any]]]:
    """Character-length quantiles of body and subject, per source x label."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    body_len = df["body"].fillna("").astype("string").str.len()
    subject_len = df["subject"].fillna("").astype("string").str.len()
    for (source, lbl), idx in df.groupby(["source", "label"]).groups.items():
        out.setdefault(str(source), {})[label_name(int(lbl))] = {
            "body_chars": _quantiles(body_len.loc[idx]),
            "subject_chars": _quantiles(subject_len.loc[idx]),
            "blank_body_rows": int(is_blank(df.loc[idx, "body"]).sum()),
        }
    return out


def _rate_by_source_label(df: pd.DataFrame, flag: pd.Series) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    grouped = flag.astype(float).groupby([df["source"], df["label"]]).mean()
    for (source, lbl), value in grouped.items():
        out.setdefault(str(source), {})[label_name(int(lbl))] = float(value)
    return out


def url_signals(df: pd.DataFrame) -> dict[str, Any]:
    """Compare the dataset's ``urls`` column with URLs actually found in the body text."""
    present = df["urls"].notna()
    values = sorted({int(v) for v in df.loc[present, "urls"].unique()})
    body = df["body"].fillna("").astype("string")
    body_has_url = body.str.contains(URL_PATTERN, regex=True)
    body_has_tokenised_url = body.str.contains(TOKENISED_URL_PATTERN, regex=True)
    flagged = df.loc[present, "urls"].astype(int).eq(1)
    agree = flagged == body_has_url.loc[present]
    agreement_by_source = {
        str(k): float(v) for k, v in agree.groupby(df.loc[present, "source"]).mean().items()
    }
    body_lacks_url = ~body_has_url
    flagged_without_url = flagged & body_lacks_url.loc[present]
    return {
        "urls_column_values": values,
        "urls_flag_rate": _rate_by_source_label(df.loc[present], flagged),
        "body_contains_url_rate": _rate_by_source_label(df, body_has_url),
        "body_contains_tokenised_url_rate": _rate_by_source_label(df, body_has_tokenised_url),
        "flag_vs_body_agreement": float(agree.mean()) if present.any() else None,
        "flag_vs_body_agreement_by_source": agreement_by_source,
        "flagged_without_body_url_by_source": {
            str(k): int(v)
            for k, v in flagged_without_url.groupby(df.loc[present, "source"]).sum().items()
        },
    }


def text_style_signals(df: pd.DataFrame) -> dict[str, Any]:
    """Formatting signals that can identify a corpus (ML.md §2.3)."""
    text = (df["subject"].fillna("") + "\n" + df["body"].fillna("")).astype("string")
    letters = text.str.count(r"[A-Za-z]").clip(lower=1)
    upper_ratio = text.str.count(r"[A-Z]") / letters
    html = text.str.contains(r"<\s*(?:html|body|div|p|br|a|table|font)\b", case=False, regex=True)
    artefacts = {
        name: _rate_by_source_label(df, text.str.contains(pattern, regex=True))
        for name, pattern in ARTEFACT_PATTERNS.items()
    }
    median_upper: dict[str, dict[str, float]] = {}
    for (source, lbl), value in upper_ratio.groupby([df["source"], df["label"]]).median().items():
        median_upper.setdefault(str(source), {})[label_name(int(lbl))] = float(value)
    return {
        "median_uppercase_ratio": median_upper,
        "html_tag_rate": _rate_by_source_label(df, html),
        "artefact_rates": artefacts,
    }


def date_years(df: pd.DataFrame) -> dict[str, dict[str, dict[str, Any]]]:
    """Year found in the ``date`` string, per source x label (sources with dates only)."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    with_date = df[df["date"].notna()]
    if with_date.empty:
        return out
    years = with_date["date"].astype("string").str.extract(YEAR_PATTERN)[0].astype("Float64")
    for (source, lbl), idx in with_date.groupby(["source", "label"]).groups.items():
        ys = years.loc[idx].dropna()
        out.setdefault(str(source), {})[label_name(int(lbl))] = {
            "rows_with_year": len(ys),
            "rows_without_year": len(idx) - len(ys),
            "min": int(ys.min()) if len(ys) else None,
            "p5": int(ys.quantile(0.05)) if len(ys) else None,
            "median": int(ys.median()) if len(ys) else None,
            "p95": int(ys.quantile(0.95)) if len(ys) else None,
            "max": int(ys.max()) if len(ys) else None,
        }
    return out


# --------------------------------------------------------------------------------------------
# Combined file vs per-source files
# --------------------------------------------------------------------------------------------


def combined_file_check(combined: pd.DataFrame, sources_df: pd.DataFrame) -> dict[str, Any]:
    """Does ``phishing_email.csv`` hold the same rows/labels as the six source files?"""
    comb_counts = {label_name(int(k)): int(v) for k, v in combined["label"].value_counts().items()}
    src_counts = {label_name(int(k)): int(v) for k, v in sources_df["label"].value_counts().items()}
    text = combined["text_combined"].fillna("").astype("string")
    return {
        "columns": list(combined.columns),
        "rows": len(combined),
        "label_counts": comb_counts,
        "source_rows": len(sources_df),
        "source_label_counts": src_counts,
        "counts_match_sources": comb_counts == src_counts and len(combined) == len(sources_df),
        "has_source_column": "source" in combined.columns,
        "share_rows_with_uppercase": float(text.str.contains(r"[A-Z]", regex=True).mean()),
        "share_rows_with_punctuation": float(text.str.contains(r"[.,!?:;]", regex=True).mean()),
        "exact_duplicate_rows": int(text.duplicated().sum()),
    }


def inspect(sources: list[SourceFrame], combined: pd.DataFrame | None = None) -> dict[str, Any]:
    """Every ML-0 statistic, as one JSON-serialisable dict."""
    df = combine(sources)
    counts = counts_by_source_label(df)
    result: dict[str, Any] = {
        "counts": counts,
        "single_class_sources": single_class_sources(counts),
        "label_composition": label_composition_by_source(df),
        "column_availability": column_availability(sources),
        "null_rates": null_rates(sources),
        "duplicates": all_duplicate_stats(df),
        "lengths": length_distributions(df),
        "urls": url_signals(df),
        "text_style": text_style_signals(df),
        "date_years": date_years(df),
    }
    if combined is not None:
        result["combined_file"] = combined_file_check(combined, df)
    return result
