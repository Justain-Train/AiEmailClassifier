"""Text cleaning and the canonical dedup key (ML.md §3, TASKS ML-1).

- ``clean_text``: NFKC, HTML converted to text (``href`` URLs kept), whitespace collapsed.
  It does not lowercase: lowercasing happens only when the TF-IDF input is built, and the
  agents receive the original text.
- ``row_hash``: the key used for dedup and in ``data/splits/v1.json``. It hashes the cleaned
  subject and body, **casefolded**, so emails that differ only in case or whitespace count as
  duplicates and cannot end up in two splits.

Corpus-artefact stripping (ML.md §2.3 item 2) is ML-4 and is not done here.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from html.parser import HTMLParser

#: Bump when cleaning or hashing changes; recorded in the split manifest.
CLEANING_VERSION = 1

_HTML_TAG = re.compile(
    r"</?(?:html|head|body|div|span|p|br|a|table|tr|td|font|img|b|i|u|center)\b[^>]*>",
    re.IGNORECASE,
)
_WS = re.compile(r"\s+")
_BLOCK_TAGS = frozenset({"p", "br", "div", "tr", "li", "table", "h1", "h2", "h3", "center"})
_SKIP_TAGS = frozenset({"script", "style", "head", "title"})


class _TextExtractor(HTMLParser):
    """Collects visible text. An anchor's ``href`` is kept after its text unless identical."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._href_stack: list[str | None] = []
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "a":
            self._href_stack.append(dict(attrs).get("href"))
            self._anchor_text = []
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "a" and self._href_stack:
            href = self._href_stack.pop()
            text = "".join(self._anchor_text).strip()
            if href and href.strip() and href.strip() != text:
                self.parts.append(f" ({href.strip()})")
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        self.parts.append(data)
        if self._href_stack:
            self._anchor_text.append(data)


def looks_like_html(text: str) -> bool:
    return _HTML_TAG.search(text) is not None


def html_to_text(text: str) -> str:
    """Strip HTML tags, keeping visible text and link targets. Plain text is returned as is."""
    if not looks_like_html(text):
        return text
    parser = _TextExtractor()
    parser.feed(text)
    parser.close()
    return "".join(parser.parts)


def clean_text(text: str | None) -> str:
    """NFKC, HTML to text, collapse all whitespace to single spaces, strip."""
    if not text:
        return ""
    normalised = unicodedata.normalize("NFKC", text)
    return _WS.sub(" ", html_to_text(normalised)).strip()


def row_hash(subject_clean: str, body_clean: str) -> str:
    """Dedup key and split-file key: SHA-256 of the casefolded cleaned subject and body."""
    key = f"{subject_clean.casefold()}\n{body_clean.casefold()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()
