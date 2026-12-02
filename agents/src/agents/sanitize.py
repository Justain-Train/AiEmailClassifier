"""Untrusted email content handling (AGENTS.md section 6). Pure functions, no logging."""

import re
import secrets
import unicodedata

MAX_BODY_CHARS = 12_000
TAG = "untrusted_email"

# Opening or closing delimiter lookalike on NFKC-folded text: "<", optional "/", the tag name.
# Whitespace (incl. newlines) is allowed between the parts; invisible format chars were removed.
_DELIM_RE = re.compile(r"<\s*/?\s*" + TAG, re.IGNORECASE)


def truncate(text: str, limit: int = MAX_BODY_CHARS) -> tuple[str, bool]:
    """Cut text to at most `limit` characters; return (text, was_truncated)."""
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def _fold(text: str) -> tuple[str, list[int]]:
    """NFKC-fold text for matching only; drop invisible format chars (zero-width etc.).

    Returns the folded string and, per folded char, the index of its source char in `text`.
    """
    chars: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        if unicodedata.category(ch) == "Cf":
            continue
        for f in unicodedata.normalize("NFKC", ch):
            chars.append(f)
            index.append(i)
    return "".join(chars), index


def escape_closing_tag(text: str) -> str:
    """Neutralise fake wrapper delimiters (opening and closing) inside untrusted text.

    Matching runs on an NFKC-folded copy (fullwidth forms, zero-width chars, whitespace inside
    the tag); only the offending "<" of the original text is rewritten to "&lt;".
    """
    folded, index = _fold(text)
    starts = sorted({index[m.start()] for m in _DELIM_RE.finditer(folded)}, reverse=True)
    for i in starts:
        text = text[:i] + "&lt;" + text[i + 1 :]
    return text


def new_nonce() -> str:
    """Return a fresh unguessable nonce."""
    return secrets.token_hex(16)


def wrap_untrusted(text: str, nonce: str | None = None) -> str:
    """Wrap content as data: <untrusted_email id="N"> ... </untrusted_email id="N">."""
    n = new_nonce() if nonce is None else nonce
    body = escape_closing_tag(text)
    return f'<{TAG} id="{n}">\n{body}\n</{TAG} id="{n}">'
