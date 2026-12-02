"""Agent configuration, read from environment variables (AGENTS.md §7)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class LLMSettings(BaseSettings):
    """LLM client settings. GEMINI_API_KEY is deliberately not read here; the SDK reads it."""

    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)

    llm_model: str = ""
    llm_timeout_seconds: float = 60
    llm_max_retries: int = 2
    llm_price_input_per_mtok: float | None = None
    llm_price_output_per_mtok: float | None = None


class AgentConfig(LLMSettings):
    """Settings for the orchestrator and LLM client.

    Env var names are the upper-cased field names. Empty env vars count as unset.
    """

    routing_legit_threshold: float
    """Required: the backend passes the threshold from the model artifact."""
    agents_enabled: bool = True
    prompts_dir: Path = DEFAULT_PROMPTS_DIR
    investigation_prompt: str = "investigation@v2"
    explanation_prompt: str = "explanation@v1"
