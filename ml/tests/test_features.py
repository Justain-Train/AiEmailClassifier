"""ML-2: extract_features → EmailFeatures (ML.md §4.2)."""

import pytest

from contracts import EmailFeatures, EmailInput
from ml.features import extract_features
from ml.features.lexicons import MAX_MATCHES, find_terms
from ml.features.structured import MAX_URLS, extract_urls, registrable_domain


def _f(body: str = "hello", subject: str = "", sender: str | None = None) -> EmailFeatures:
    return extract_features(EmailInput(subject=subject, body=body, sender=sender))


def test_minimal_email_all_optional_fields_missing() -> None:
    f = extract_features(EmailInput(body="hi"))
    assert f.urls == [] and f.num_urls == 0
    assert f.sender_domain is None and f.sender_display_name is None
    assert f.display_name_domain_mismatch is None and f.is_freemail_sender is None
    assert f.body_length == 2
    assert EmailFeatures.model_validate_json(f.model_dump_json()) == f


def test_empty_body_does_not_raise() -> None:
    f = _f(body="")
    assert f.uppercase_ratio == 0.0 and f.body_length == 0


# --- URLs ---------------------------------------------------------------------------------


def test_urls_are_exact_body_substrings_without_trailing_punctuation() -> None:
    body = "Go to https://Login.Example.com/a?b=1. Or www.test.org, now!"
    urls = extract_urls(body)
    assert urls == ["https://Login.Example.com/a?b=1", "www.test.org"]
    assert all(u in body for u in urls)


def test_url_attributes() -> None:
    f = _f(
        "a http://192.168.0.1/x b https://bit.ly/abc c http://user@evil.com/ "
        "d https://a.b.secure.example.co.uk/p"
    )
    by_url = {u.url: u for u in f.urls}
    ip = by_url["http://192.168.0.1/x"]
    assert ip.is_ip_host and ip.tld == "" and ip.num_subdomains == 0
    assert by_url["https://bit.ly/abc"].is_shortener
    at = by_url["http://user@evil.com/"]
    assert at.has_at_symbol and at.domain == "evil.com"
    deep = by_url["https://a.b.secure.example.co.uk/p"]
    assert deep.domain == "a.b.secure.example.co.uk"
    assert deep.num_subdomains == 3 and deep.tld == "uk"
    assert f.num_urls == 4


def test_duplicate_urls_counted_once_and_list_capped() -> None:
    body = " ".join(f"http://h{i}.com" for i in range(MAX_URLS + 5)) + " http://h0.com"
    f = _f(body)
    assert f.num_urls == MAX_URLS + 5
    assert len(f.urls) == MAX_URLS


def test_url_inside_parentheses_from_html_cleaning() -> None:
    assert extract_urls("click here (https://x.com/p)") == ["https://x.com/p"]


@pytest.mark.parametrize(
    ("host", "expected"),
    [("mail.google.com", "google.com"), ("x.bbc.co.uk", "bbc.co.uk"), ("10.0.0.1", "10.0.0.1")],
)
def test_registrable_domain(host: str, expected: str) -> None:
    assert registrable_domain(host) == expected


# --- Sender -------------------------------------------------------------------------------


def test_sender_with_display_name_and_freemail() -> None:
    f = _f(sender='"John Smith" <John.Smith@Gmail.com>')
    assert f.sender_display_name == "John Smith"
    assert f.sender_domain == "gmail.com"
    assert f.is_freemail_sender is True
    assert f.display_name_domain_mismatch is False


def test_display_name_naming_another_domain_is_a_mismatch() -> None:
    f = _f(sender="PayPal Support (service@paypal.com) <alert@secure-paypa1.ru>")
    assert f.display_name_domain_mismatch is True
    assert f.is_freemail_sender is False


def test_display_name_same_organisation_is_not_a_mismatch() -> None:
    f = _f(sender="noreply@mail.example.com <noreply@news.example.com>")
    assert f.display_name_domain_mismatch is False


def test_bare_address_and_unparseable_sender() -> None:
    assert _f(sender="bob@corp.com").display_name_domain_mismatch is False
    f = _f(sender="not an address")
    assert f.sender_domain is None and f.display_name_domain_mismatch is None


# --- Structure ----------------------------------------------------------------------------


def test_structure_counts() -> None:
    f = _f(subject="WIN!", body="abc!!")
    assert f.exclamation_count == 3
    assert f.uppercase_ratio == pytest.approx(3 / 6)
    assert f.body_length == 5
    assert f.has_html is False
    assert _f("<html><body><p>x</p></body></html>").has_html is True


# --- Lexicons -----------------------------------------------------------------------------


def test_lexicon_matches_are_exact_substrings_in_original_case() -> None:
    subject = "URGENT: Verify your account"
    body = "Send the Wire\nTransfer of $500 within 24 hours or your Password expires."
    f = _f(subject=subject, body=body)
    for term in [*f.urgency_terms, *f.credential_terms, *f.money_terms]:
        assert term in subject or term in body
    assert f.urgency_terms[:1] == ["URGENT"]
    assert "within 24 hours" in f.urgency_terms
    assert "Verify your account" in f.credential_terms  # longest match wins
    assert "Password" in f.credential_terms
    assert "Wire\nTransfer" in f.money_terms and "$" in f.money_terms


def test_lexicon_word_boundaries() -> None:
    f = _f("We had cashews at the pinnacle; prizefighters expired? no: unexpiredness.")
    assert f.money_terms == []
    assert "expired" in f.urgency_terms
    assert all("expiredness" not in t for t in f.urgency_terms)


def test_lexicon_dedups_and_caps() -> None:
    assert find_terms("urgency", "urgent urgent URGENT") == ["urgent", "URGENT"]
    many = (
        " ".join(f"${i}" for i in range(5))
        + " "
        + " ".join(w.upper() if i % 2 else w for i, w in enumerate(["cash", "prize"] * 30))
    )
    assert len(find_terms("money", many)) <= MAX_MATCHES


def test_deterministic() -> None:
    e = EmailInput(subject="Act now", body="http://1.2.3.4 login $$$", sender="a@b.com")
    assert extract_features(e) == extract_features(e)
