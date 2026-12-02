"""Deterministic structured features → ``EmailFeatures`` (ML.md §4.2).

The same function feeds the models and the agents, so everything here must be cheap, pure and
safe on untrusted input. ``UrlInfo.url`` values are exact substrings of the body, and lexicon
matches are exact substrings of the subject or body (agents quote them; AGENTS.md §5).

No missingness or date features (ML.md §2.3 item 3): sender-derived fields are ``None`` when the
email has no usable sender, and the model layer must mask them to neutral.
"""

from __future__ import annotations

import ipaddress
import re
from email.utils import parseaddr
from urllib.parse import urlsplit

from contracts import EmailFeatures, EmailInput, UrlInfo
from ml.data.clean import looks_like_html
from ml.features.lexicons import CURRENCY_SYMBOLS, find_terms

FEATURES_VERSION = 1

MAX_URLS = 50
"""UrlInfo entries kept per email; ``num_urls`` still counts every distinct URL."""

_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"'()\[\]{}]+", re.IGNORECASE)
_URL_TRAILING = ".,;:!?*"
_ANGLE_ADDR_RE = re.compile(r"^(.*)<([^<>\s]+@[^<>\s]+)>$", re.DOTALL)
_DOMAIN_RE = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", re.IGNORECASE)

SHORTENERS = frozenset(
    {
        "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly",
        "cutt.ly", "shorturl.at", "tiny.cc", "rb.gy", "t.ly", "bl.ink", "lnkd.in", "s.id",
    }
)  # fmt: skip

FREEMAIL = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "ymail.com", "hotmail.com",
        "outlook.com", "live.com", "msn.com", "aol.com", "icloud.com", "me.com", "mail.com",
        "gmx.com", "gmx.net", "protonmail.com", "proton.me", "yandex.com", "yandex.ru",
        "mail.ru", "zoho.com",
    }
)  # fmt: skip

# Common two-label public suffixes; enough for subdomain counting without a PSL dependency.
_SECOND_LEVEL = frozenset(
    {
        "co.uk", "ac.uk", "gov.uk", "org.uk", "com.au", "net.au", "org.au", "co.nz", "co.jp",
        "co.in", "co.za", "com.br", "com.cn", "com.mx", "com.sg", "com.tr", "com.ng",
    }
)  # fmt: skip


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


def registrable_domain(host: str) -> str:
    """``a.b.example.co.uk`` → ``example.co.uk``. IPs and single labels are returned as is."""
    host = host.lower().rstrip(".")
    if _is_ip(host):
        return host
    labels = host.split(".")
    keep = 3 if ".".join(labels[-2:]) in _SECOND_LEVEL else 2
    return ".".join(labels[-keep:])


def _url_info(url: str) -> UrlInfo:
    parse_target = url if "://" in url else f"http://{url}"
    try:
        host = (urlsplit(parse_target).hostname or "").lower()
    except ValueError:  # e.g. malformed IPv6 literal
        host = ""
    is_ip = bool(host) and _is_ip(host)
    if is_ip or not host:
        subdomains, tld = 0, ""
    else:
        subdomains = host.count(".") + 1 - registrable_domain(host).count(".") - 1
        tld = host.rsplit(".", 1)[-1] if "." in host else ""
    return UrlInfo(
        url=url,
        domain=host,
        is_ip_host=is_ip,
        is_shortener=host in SHORTENERS,
        has_at_symbol="@" in url,
        num_subdomains=max(subdomains, 0),
        tld=tld,
    )


def extract_urls(body: str) -> list[str]:
    """Distinct URLs in order of appearance; each is an exact substring of ``body``."""
    seen: dict[str, None] = {}
    for m in _URL_RE.finditer(body):
        url = m.group(0).rstrip(_URL_TRAILING)
        if len(url) > len("www."):
            seen.setdefault(url, None)
    return list(seen)


def _sender_parts(sender: str | None) -> tuple[str | None, str | None]:
    """(display name, domain) from a raw From value; each None if absent."""
    if not sender or not sender.strip():
        return None, None
    # parseaddr gives up on unquoted display names containing "@" — a common spoofing form
    # (`noreply@paypal.com <x@evil.ru>`), so take the trailing <addr> ourselves first.
    m = _ANGLE_ADDR_RE.match(sender.strip())
    if m:
        name, addr = m.group(1).strip().strip('"').strip(), m.group(2).strip()
    else:
        name, addr = parseaddr(sender)
    domain = addr.rsplit("@", 1)[1].strip().lower() if "@" in addr else None
    return (name.strip() or None), (domain or None)


def _display_name_mismatch(display_name: str | None, domain: str | None) -> bool | None:
    """True if the display name names a domain (or address) unrelated to the sender's domain."""
    if domain is None:
        return None
    if display_name is None:
        return False
    named = {registrable_domain(d) for d in _DOMAIN_RE.findall(display_name)}
    return bool(named) and registrable_domain(domain) not in named


def extract_features(email: EmailInput) -> EmailFeatures:
    """Compute ``EmailFeatures`` for one email. Never raises on odd input."""
    subject, body = email.subject or "", email.body or ""
    urls = extract_urls(body)
    display_name, domain = _sender_parts(email.sender)
    text = f"{subject}\n{body}"
    letters = [c for c in text if c.isalpha()]
    upper = sum(c.isupper() for c in letters)
    return EmailFeatures(
        urls=[_url_info(u) for u in urls[:MAX_URLS]],
        sender_domain=domain,
        sender_display_name=display_name,
        display_name_domain_mismatch=_display_name_mismatch(display_name, domain),
        is_freemail_sender=(domain in FREEMAIL) if domain else None,
        num_urls=len(urls),
        body_length=len(body),
        uppercase_ratio=upper / len(letters) if letters else 0.0,
        exclamation_count=text.count("!"),
        urgency_terms=find_terms("urgency", subject, body),
        credential_terms=find_terms("credential", subject, body),
        money_terms=find_terms("money", subject, body),
        has_html=looks_like_html(body),
    )


def currency_symbol_count(email: EmailInput) -> int:
    """Count of currency symbols in subject + body (structure feature; not in EmailFeatures)."""
    text = f"{email.subject}\n{email.body}"
    return sum(text.count(s) for s in CURRENCY_SYMBOLS)
