"""Structured features as a numeric vector for the models (ML.md §4.2-§4.3, TASKS ML-5).

Built from ``extract_features`` so the models and the agents see the same signals.
No missingness or date features (ML.md §2.3 item 3): when there is no sender, the sender features
are 0, the same value as "present but negative", and nothing records that the sender was absent.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from typing import Literal

import numpy as np
import pandas as pd

from contracts import EmailInput
from ml.data.clean import clean_text
from ml.features.structured import currency_symbol_count, extract_features

Group = Literal["url", "sender", "structure", "lexicon"]

#: (name, group). Order = column order. Bump STRUCTURED_VERSION on any change.
STRUCTURED_FEATURES: tuple[tuple[str, Group], ...] = (
    ("num_urls_log", "url"),
    ("has_ip_url", "url"),
    ("has_shortener_url", "url"),
    ("has_at_url", "url"),
    ("max_subdomains", "url"),
    ("max_url_len_log", "url"),
    ("has_plain_http_url", "url"),
    ("sender_freemail", "sender"),
    ("sender_display_mismatch", "sender"),
    ("sender_local_digits", "sender"),
    ("body_len_log", "structure"),
    ("uppercase_ratio", "structure"),
    ("exclamation_log", "structure"),
    ("currency_log", "structure"),
    ("has_html", "structure"),
    ("urgency_terms", "lexicon"),
    ("credential_terms", "lexicon"),
    ("money_terms", "lexicon"),
)
STRUCTURED_VERSION = 1
STRUCTURED_NAMES: tuple[str, ...] = tuple(n for n, _ in STRUCTURED_FEATURES)
STRUCTURED_GROUPS: dict[str, Group] = dict(STRUCTURED_FEATURES)

_LOCAL_PART = re.compile(r"([\w.+-]+)@[\w.-]+")


def structured_vector(subject: str, body: str, sender: str | None, max_chars: int) -> np.ndarray:
    """One email's structured features. ``subject``/``body`` must already be cleaned (ML-1).

    The body is capped at ``max_chars`` for extraction (as for TF-IDF); ``body_len_log`` uses the
    full length.
    """
    email = EmailInput(subject=subject, body=body[:max_chars], sender=sender)
    f = extract_features(email)
    urls = f.urls
    local = _LOCAL_PART.findall(sender or "")
    values = {
        "num_urls_log": math.log1p(f.num_urls),
        "has_ip_url": any(u.is_ip_host for u in urls),
        "has_shortener_url": any(u.is_shortener for u in urls),
        "has_at_url": any(u.has_at_symbol for u in urls),
        "max_subdomains": min(max((u.num_subdomains for u in urls), default=0), 5),
        "max_url_len_log": math.log1p(max((len(u.url) for u in urls), default=0)),
        "has_plain_http_url": any(u.url.lower().startswith("http://") for u in urls),
        "sender_freemail": bool(f.is_freemail_sender),
        "sender_display_mismatch": bool(f.display_name_domain_mismatch),
        "sender_local_digits": bool(local) and any(c.isdigit() for c in local[-1]),
        "body_len_log": math.log1p(len(body)),
        "uppercase_ratio": f.uppercase_ratio,
        "exclamation_log": math.log1p(f.exclamation_count),
        "currency_log": math.log1p(currency_symbol_count(email)),
        "has_html": f.has_html,
        "urgency_terms": len(f.urgency_terms),
        "credential_terms": len(f.credential_terms),
        "money_terms": len(f.money_terms),
    }
    return np.array([float(values[n]) for n in STRUCTURED_NAMES], dtype=np.float32)


def structured_vector_raw(
    subject: str | None, body: str | None, sender: str | None, max_chars: int
) -> np.ndarray:
    """Same as ``structured_vector`` for raw inference input: applies ML-1 cleaning first."""
    return structured_vector(clean_text(subject), clean_text(body), sender, max_chars)


def _senders(values: Iterable[object]) -> list[str | None]:
    return [v if isinstance(v, str) and v.strip() else None for v in values]


def structured_matrix(df: pd.DataFrame, max_chars: int) -> np.ndarray:
    """Rows of ``df`` (``subject_clean``, ``body_clean``, ``sender``) → (n, n_features) array."""
    if df.empty:
        return np.zeros((0, len(STRUCTURED_NAMES)), dtype=np.float32)
    senders = _senders(df["sender"]) if "sender" in df else [None] * len(df)
    return np.vstack(
        [
            structured_vector(s, b, snd, max_chars)
            for s, b, snd in zip(df["subject_clean"], df["body_clean"], senders, strict=True)
        ]
    )


def has_sender(df: pd.DataFrame) -> pd.Series:
    """Rows with a usable sender: the subset the ``metadata`` feature set runs on (ML.md §4.3)."""
    return pd.Series(_senders(df["sender"]), index=df.index).notna()
