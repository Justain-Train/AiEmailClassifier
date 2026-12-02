"""ML-4: corpus-artefact stripping and leakage controls (ML.md §2.3)."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from ml.data.clean import EMAIL_TOKEN, URL_TOKEN, clean_text, row_hash, strip_artefacts
from ml.eval.leakage import cross_source, source_probe, summarise, text_lr_fit_predict, with_text
from ml.features.text import TfidfConfig, tfidf_text, tfidf_text_raw
from ml.models.train import TrainConfig, model_version

U, E = URL_TOKEN.strip(), EMAIL_TOKEN.strip()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("see http://xent.com/mailman/listinfo/fork now", f"see {U} now"),
        ("visit www.example.org/page?x=1.", f"visit {U}"),
        ("go to http : / / www . enron . com / risk today", f"go to {U} today"),
        ("host sourceforge.net and lists.opensuse.org", f"host {U} and {U}"),
        ("mail jose@monkey.org please", f"mail {E} please"),
        ("call 713-853-3848 in 2001", "call - - in"),
        ("Content-Type: text/plain; charset=utf-8", ": ; = -"),
        ("Date: Not Supplied", ""),
        ("Vince and Louise at Enron ECT, Houston", "and at ,"),
        ("Sent Sep 12 / Feb", "Sent /"),
        ("------=_NextPart_000_0012 ____________ hi", "hi"),
        ("-----Original Message----- cc: bob, February", ": bob,"),
    ],
)
def test_strip_artefacts(raw: str, expected: str) -> None:
    assert strip_artefacts(raw) == expected


def test_strip_keeps_real_content_and_whole_words_only() -> None:
    text = "Verify your PayPal account; the doctor recommends correct dosage in decimal units"
    assert strip_artefacts(text) == text  # "ect" inside "correct", "dec" inside "decimal" stay


def test_stripping_never_changes_row_hash_or_stored_text() -> None:
    subject, body = "Re: Enron 2001", "Vince wrote http://enron.com"
    before = row_hash(clean_text(subject), clean_text(body))
    strip_artefacts(body)
    assert row_hash(clean_text(subject), clean_text(body)) == before


def test_tfidf_text_strips_only_when_configured() -> None:
    off, on = TfidfConfig(), TfidfConfig(strip_artefacts=True)
    assert tfidf_text("Hi", "Enron 2001", off) == "hi\nenron 2001"
    assert tfidf_text("Hi", "Enron 2001", on) == "hi"
    assert tfidf_text_raw("Hi", "<p>Enron 2001</p>", on) == "hi"


def test_model_version_tag() -> None:
    now = datetime(2026, 1, 2, tzinfo=UTC)
    assert model_version(TrainConfig(name="a"), "abcdef12", now) == "logreg-text-20260102-abcdef1"
    tagged = TrainConfig(name="b", version_tag="strip1")
    assert model_version(tagged, "abcdef12", now) == "logreg-text-20260102-abcdef1-strip1"


# --- leakage controls on synthetic corpora ----------------------------------------------------


def _corpus(seed: int) -> pd.DataFrame:
    """Two sources whose spam differs only by a corpus marker word ("alpha" / "beta")."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(240):
        source = "A" if i % 2 else "B"
        label = int(i % 4 < 2)
        marker = "alpha" if source == "A" else "beta"
        content = "win cash prize" if label else "meeting notes today"
        rows.append(
            {
                "row_hash": f"{seed}-{i}",
                "source": source,
                "label": label,
                "subject_clean": "",
                "body_clean": f"{content} {marker} word{rng.integers(3)}",
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def cfg() -> TrainConfig:
    return TrainConfig(name="t", tfidf=TfidfConfig(min_df=1))


def test_source_probe_detects_marker(cfg: TrainConfig) -> None:
    tr, ev = with_text(_corpus(1), cfg), with_text(_corpus(2), cfg)
    probe = source_probe(cfg, tr, ev, label=1)
    assert probe["class"] == "spam" and probe["n_sources"] == 2
    assert probe["accuracy"] == 1.0 and probe["majority_baseline"] == 0.5
    assert {"alpha", "beta"} & {probe["top_terms"]["A"][0], probe["top_terms"]["B"][0]}


def test_source_probe_multiclass(cfg: TrainConfig) -> None:
    def three(seed: int) -> pd.DataFrame:
        df = _corpus(seed)
        df.loc[df.index % 3 == 0, "source"] = "C"
        df.loc[df["source"] == "C", "body_clean"] += " gamma"
        return df

    probe = source_probe(cfg, with_text(three(1), cfg), with_text(three(2), cfg), label=1)
    assert probe["n_sources"] == 3 and set(probe["top_terms"]) == {"A", "B", "C"}


def test_cross_source_rows_and_summary(cfg: TrainConfig) -> None:
    tr, ev = with_text(_corpus(1), cfg), with_text(_corpus(2), cfg)
    rows, pooled = cross_source(text_lr_fit_predict(cfg), tr, ev)
    assert pooled["seen"]["n"] == pooled["unseen"]["n"] == len(ev)
    assert pooled["seen"]["macro_f1"] == 1.0
    assert [r["source"] for r in rows] == ["A", "B"]
    for r in rows:
        assert r["n"] == 120 and r["n_spam"] == 60
        assert r["seen"]["macro_f1"] == 1.0
        assert r["unseen"]["macro_f1"] is not None  # content words still transfer
    s = summarise(rows)
    assert s["mean_seen_macro_f1"] == 1.0
    assert s["nazario_unseen_spam_recall"] is None


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("token:zzurl", "token:[link]"),
        ("token:click zzurl", "token:click [link]"),
        ("token:zzemail", "token:[email address]"),
        ("token:zzurlish", "token:zzurlish"),
        ("token:verify", "token:verify"),
    ],
)
def test_placeholder_tokens_display_readably(name: str, shown: str) -> None:
    from ml.inference.sklearn_predictor import _feature_ref

    assert URL_TOKEN.strip() == "zzurl" and EMAIL_TOKEN.strip() == "zzemail"
    assert _feature_ref(name, 0.5) == (shown, "text", 0.5)
