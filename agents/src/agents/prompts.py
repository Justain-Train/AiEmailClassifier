"""Prompt loading from versioned markdown files (AGENTS.md §9)."""

import re
from functools import cache
from pathlib import Path

_REF_RE = re.compile(r"^[a-z][a-z0-9_]*@v[0-9]+$")
# Front matter (AGENTS.md section 9): a leading "---" block, removed before the text is sent.
_FRONT_MATTER_RE = re.compile(r"\A---\n.*?\n---\n+", re.DOTALL)


class PromptNotFoundError(FileNotFoundError):
    """The requested prompt file does not exist."""


@cache
def _read(path: Path) -> str:
    return _FRONT_MATTER_RE.sub("", path.read_text(encoding="utf-8"), count=1)


def load_prompt(ref: str, prompts_dir: Path) -> str:
    """Load prompt `name@vN` from `prompts_dir / "name@vN.md"` (cached by resolved path).

    The leading front-matter block is metadata and is stripped; only the body is returned.
    """
    if not _REF_RE.fullmatch(ref):
        raise ValueError(f"invalid prompt ref {ref!r}; expected 'name@vN'")
    path = (prompts_dir / f"{ref}.md").resolve()
    if not path.is_file():
        raise PromptNotFoundError(f"prompt {ref!r} not found at {path}")
    return _read(path)
