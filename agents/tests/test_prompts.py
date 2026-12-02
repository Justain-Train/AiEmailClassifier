from pathlib import Path

import pytest

from agents.prompts import PromptNotFoundError, load_prompt

FIXTURES = Path(__file__).parent / "fixtures" / "prompts"


def test_load() -> None:
    assert "TEST STUB" in load_prompt("investigation@v1", FIXTURES)
    assert "TEST STUB" in load_prompt("explanation@v1", FIXTURES)


@pytest.mark.parametrize("ref", ["investigation", "../x@v1", "a@1", "A@v1", "a@v1.md", ""])
def test_bad_ref(ref: str) -> None:
    with pytest.raises(ValueError, match="invalid prompt ref"):
        load_prompt(ref, FIXTURES)


def test_missing() -> None:
    with pytest.raises(PromptNotFoundError):
        load_prompt("investigation@v9", FIXTURES)


def test_front_matter_stripped(tmp_path: Path) -> None:
    (tmp_path / "x@v1.md").write_text("---\nversion: x@v1\ndate: 2026-12-02\n---\n\nBody text\n")
    assert load_prompt("x@v1", tmp_path) == "Body text\n"


def test_no_front_matter_unchanged(tmp_path: Path) -> None:
    (tmp_path / "y@v1.md").write_text("Body --- with dashes\n---\n")
    assert load_prompt("y@v1", tmp_path) == "Body --- with dashes\n---\n"
