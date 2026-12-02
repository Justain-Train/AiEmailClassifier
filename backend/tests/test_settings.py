"""Settings parsing and `.env` loading (ARCHITECTURE §7)."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.settings import Settings, load_env_file

_KEYS = ("LLM_MODEL", "ENVFILE_TEST_ONLY")


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    saved = {k: os.environ.get(k) for k in _KEYS}
    for k in _KEYS:
        monkeypatch.delenv(k, raising=False)
    yield
    for k, v in saved.items():  # load_dotenv writes os.environ directly
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.mark.usefixtures("clean_env")
def test_load_env_file_found_from_subdirectory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("ENVFILE_TEST_ONLY=from-file   # inline comment\n")
    sub = tmp_path / "backend"
    sub.mkdir()
    monkeypatch.chdir(sub)
    assert load_env_file() == str(tmp_path / ".env")
    assert os.environ["ENVFILE_TEST_ONLY"] == "from-file"


@pytest.mark.usefixtures("clean_env")
def test_load_env_file_does_not_override_real_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("LLM_MODEL=from-file\n")
    monkeypatch.setenv("LLM_MODEL", "from-env")
    monkeypatch.chdir(tmp_path)
    load_env_file()
    assert os.environ["LLM_MODEL"] == "from-env"


@pytest.mark.usefixtures("clean_env")
def test_loaded_env_reaches_agents_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agents.config import LLMSettings

    (tmp_path / ".env").write_text("LLM_MODEL=gemini-test-model\n")
    monkeypatch.chdir(tmp_path)
    load_env_file()
    assert LLMSettings().llm_model == "gemini-test-model"


@pytest.mark.parametrize(
    "raw",
    [
        "http://localhost:5173,http://example.test",
        '["http://localhost:5173", "http://example.test"]',
        "[http://localhost:5173,http://example.test]",  # after a shell `source .env`
    ],
)
def test_cors_origins_accepts_csv_and_json(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("CORS_ORIGINS", raw)
    assert Settings(_env_file=None).cors_origins == [  # type: ignore[call-arg]
        "http://localhost:5173",
        "http://example.test",
    ]


def test_relative_artifact_paths_resolve_against_repo_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from app.settings import REPO_ROOT

    monkeypatch.chdir(tmp_path)  # cwd must not matter
    s = Settings(model_dir="artifacts/models/CURRENT", metrics_dir="/abs/metrics")
    assert s.model_dir == str(REPO_ROOT / "artifacts/models/CURRENT")
    assert s.metrics_dir == "/abs/metrics"
    assert (REPO_ROOT / "backend" / "app" / "settings.py").is_file()


def test_env_example_has_no_inline_comment_on_empty_value() -> None:
    """docker compose's env_file parser reads `X=   # note` as X="# note" (BE-7)."""
    from app.settings import REPO_ROOT

    bad = [
        line
        for line in (REPO_ROOT / ".env.example").read_text().splitlines()
        if line.split("=", 1)[-1].strip().startswith("#") and not line.startswith("#")
    ]
    assert bad == []
