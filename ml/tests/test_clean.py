from ml.data.clean import clean_text, html_to_text, looks_like_html, row_hash


def test_clean_text_nfkc_and_whitespace() -> None:
    assert clean_text("  \ufb01le\u00a0 here\n\n\tnow ") == "file here now"
    assert clean_text(None) == ""
    assert clean_text("   ") == ""


def test_clean_text_keeps_case_and_punctuation() -> None:
    assert clean_text("URGENT: Verify NOW!") == "URGENT: Verify NOW!"


def test_html_to_text_keeps_link_targets() -> None:
    html = '<p>Hello</p><a href="http://evil.example/login">Click here</a><br>Bye'
    text = clean_text(html)
    assert "<" not in text
    assert "Click here (http://evil.example/login)" in text
    assert text.startswith("Hello") and text.endswith("Bye")


def test_html_to_text_does_not_repeat_url_shown_as_text() -> None:
    html = '<a href="http://x.com">http://x.com</a>'
    assert clean_text(html) == "http://x.com"


def test_html_to_text_drops_script_and_style() -> None:
    html = "<html><style>p {color: red}</style><body>Hi<script>alert(1)</script></body></html>"
    assert clean_text(html) == "Hi"


def test_plain_text_with_angle_brackets_is_untouched() -> None:
    text = "if a < b and c > d then <name@example.com> wins"
    assert not looks_like_html(text)
    assert html_to_text(text) == text


def test_html_entities_are_decoded() -> None:
    assert clean_text("<p>Tom &amp; Jerry&nbsp;&lt;3</p>") == "Tom & Jerry <3"


def test_row_hash_ignores_case_and_whitespace_but_not_content() -> None:
    assert row_hash(clean_text("Hi"), clean_text("WIN  now")) == row_hash("hi", "win now")
    assert row_hash("hi", "win now") != row_hash("hi", "win later")
    # subject/body boundary matters
    assert row_hash("a", "b c") != row_hash("a b", "c")
