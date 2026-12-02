"""The real prompt files (AG-3) load and cover the contract vocabulary."""

import typing

from agents.config import AgentConfig
from agents.prompts import load_prompt
from agents.sanitize import TAG
from contracts.agents import Tactic


def _load(ref: str) -> str:
    return load_prompt(ref, AgentConfig(routing_legit_threshold=0.9).prompts_dir)


def test_investigation_prompt_covers_contract() -> None:
    text = _load("investigation@v2")
    for tactic in typing.get_args(Tactic):
        assert f"`{tactic}`" in text, tactic
    assert TAG in text
    assert "VERBATIM" in text


def test_explanation_prompt_covers_contract() -> None:
    text = _load("explanation@v1")
    assert "evidence_ids" in text
    assert TAG in text


def test_real_prompts_have_front_matter_and_it_is_not_sent() -> None:
    cfg = AgentConfig(routing_legit_threshold=0.9)
    for ref in ("investigation@v1", "investigation@v2", "explanation@v1"):
        raw = (cfg.prompts_dir / f"{ref}.md").read_text(encoding="utf-8")
        assert raw.startswith("---\n")
        for key in ("version:", "date:", "change_note:", "schema_version:"):
            assert key in raw.split("\n---\n", 1)[0], (ref, key)
        assert not _load(ref).startswith("---")
        assert "change_note" not in _load(ref)
