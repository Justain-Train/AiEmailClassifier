"""Backend configuration. Every value comes from env vars (.env.example)."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from dotenv import find_dotenv, load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

#: Repo root (backend/app/settings.py -> ../..); `/app` inside the Docker image.
REPO_ROOT = Path(__file__).resolve().parents[2]


def load_env_file() -> str | None:
    """Load the nearest `.env` (cwd, then its parents) into `os.environ`; real env vars win.

    Called once by the server entry point so that every package in the process (backend
    settings, `agents.config`, and the google-genai SDK reading GEMINI_API_KEY) sees the same
    values, whether the server is started from the repo root or from `backend/`.
    Returns the path loaded, or None if no `.env` was found (e.g. in Docker, where compose
    injects the variables).
    """
    path = find_dotenv(usecwd=True)
    if not path:
        return None
    load_dotenv(path, override=False)
    return path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://phish:phish@localhost:5432/phish"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    api_key: str | None = None
    max_email_bytes: int = 262_144
    log_level: str = "INFO"

    model_dir: str = "artifacts/models/CURRENT"
    metrics_dir: str = "artifacts/metrics"
    use_mock_predictor: bool = False

    use_fake_llm: bool = False
    agents_enabled: bool = True
    routing_legit_threshold: float | None = None

    stuck_after_minutes: int = 10

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        """Accept a comma-separated list (.env.example) or a JSON array.

        A shell `source .env` strips the quotes from a JSON array, leaving `[http://a,http://b]`;
        that form is accepted too.
        """
        if isinstance(v, str):
            text = v.strip()
            if text.startswith("["):
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    text = text.strip("[]")
            return [o.strip().strip("'\"") for o in text.split(",") if o.strip()]
        return v

    @field_validator("model_dir", "metrics_dir")
    @classmethod
    def _anchor_to_repo_root(cls, v: str) -> str:
        """Relative artifact paths are relative to the repo root, not the working directory,
        so `.env.example`'s `artifacts/...` works whether the server starts from the repo root
        or from `backend/`."""
        path = Path(v).expanduser()
        return str(path if path.is_absolute() else REPO_ROOT / path)

    @field_validator("api_key", "routing_legit_threshold", mode="before")
    @classmethod
    def _empty_is_none(cls, v: object) -> object:
        return None if v == "" else v


@lru_cache
def get_settings() -> Settings:
    return Settings()
