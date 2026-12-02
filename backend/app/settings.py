"""Backend configuration. Every value comes from env vars (.env.example)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://phish:phish@localhost:5432/phish"
    cors_origins: list[str] = ["http://localhost:5173"]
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
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @field_validator("api_key", "routing_legit_threshold", mode="before")
    @classmethod
    def _empty_is_none(cls, v: object) -> object:
        return None if v == "" else v


@lru_cache
def get_settings() -> Settings:
    return Settings()
