"""Versioned term lexicons for structured features (ML.md §4.2).

Matches are returned as the **exact substrings** found in the email (original case), because the
agents quote them as evidence and the grounding check is a substring test (AGENTS.md §5).
Bump ``LEXICON_VERSION`` whenever a list changes; it is recorded in model artifacts.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

LEXICON_VERSION = 1

URGENCY: tuple[str, ...] = (
    "urgent",
    "urgently",
    "immediately",
    "immediate action",
    "act now",
    "action required",
    "as soon as possible",
    "asap",
    "right away",
    "within 24 hours",
    "within 48 hours",
    "final notice",
    "last chance",
    "limited time",
    "deadline",
    "expire",
    "expires",
    "expired",
    "suspended",
    "will be closed",
    "will be terminated",
)

CREDENTIAL: tuple[str, ...] = (
    "password",
    "passcode",
    "username",
    "user name",
    "login",
    "log in",
    "sign in",
    "verify",
    "verify your account",
    "verify your identity",
    "confirm your account",
    "confirm your identity",
    "update your information",
    "account information",
    "security question",
    "social security",
    "ssn",
    "pin number",
    "credit card",
    "card number",
    "bank account",
)

MONEY: tuple[str, ...] = (
    "$",
    "€",
    "£",
    "usd",
    "wire transfer",
    "bank transfer",
    "western union",
    "moneygram",
    "bitcoin",
    "inheritance",
    "beneficiary",
    "lottery",
    "prize",
    "winner",
    "million",
    "cash",
    "refund",
    "invoice",
    "payment",
    "funds",
)

CURRENCY_SYMBOLS: tuple[str, ...] = ("$", "€", "£", "¥", "₹")

MAX_MATCHES = 20
"""Cap per lexicon so a pathological email can't produce a huge feature list."""


def _compile(terms: Iterable[str]) -> re.Pattern[str]:
    parts: list[str] = []
    # Longest first so "verify your account" wins over "verify" at the same position.
    for term in sorted(set(terms), key=len, reverse=True):
        words = [re.escape(w) for w in term.split()]
        body = r"\s+".join(words)
        if term[0].isalnum():
            body = r"\b" + body
        if term[-1].isalnum():
            body = body + r"\b"
        parts.append(body)
    return re.compile("|".join(parts), re.IGNORECASE)


_PATTERNS: dict[str, re.Pattern[str]] = {
    "urgency": _compile(URGENCY),
    "credential": _compile(CREDENTIAL),
    "money": _compile(MONEY),
}


def find_terms(lexicon: str, *texts: str) -> list[str]:
    """Distinct exact substrings of ``texts`` matching ``lexicon``, in order of first occurrence."""
    pattern = _PATTERNS[lexicon]
    seen: dict[str, None] = {}
    for text in texts:
        for m in pattern.finditer(text):
            seen.setdefault(m.group(0), None)
            if len(seen) >= MAX_MATCHES:
                return list(seen)
    return list(seen)
