"""LLM client protocol, errors, the Gemini client and the fake client (AGENTS.md §7).

This is the only module that imports google-genai.
"""

import logging
import re
import time
from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from agents.config import LLMSettings
from contracts.agents import ExplanationResult, InvestigationResult

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMResult[M: BaseModel]:
    parsed: M
    model: str
    input_tokens: int
    output_tokens: int


class LLMError(Exception):
    """Base class for LLM client failures.

    ``code`` is a short, fixed identifier chosen by the client (e.g. ``"http_400"``). It never
    contains input text, so the orchestrator may store it in ``AgentRunMeta.error``.
    """

    def __init__(self, message: str = "", *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class LLMTimeoutError(LLMError):
    pass


class LLMSafetyBlockError(LLMError):
    def __init__(self, reason: str) -> None:
        super().__init__(f"blocked by safety filter: {reason}")
        self.reason = reason


class LLMSchemaError(LLMError):
    pass


class LLMClient(Protocol):
    def generate[M: BaseModel](self, *, system: str, user: str, schema: type[M]) -> LLMResult[M]:
        """Return a validated `schema` instance or raise an LLMError."""
        ...


class _ModelsLike(Protocol):
    def generate_content(self, *, model: str, contents: str, config: Any) -> Any: ...


class _ClientLike(Protocol):
    @property
    def models(self) -> _ModelsLike: ...


TEMPERATURE = 0.0
"""Deterministic-as-possible output for repeatable agent runs (AGENTS.md §7)."""
_BACKOFF_BASE_SECONDS = 0.5
_BACKOFF_MAX_SECONDS = 8.0
_TRANSIENT_HTTP_CODES = frozenset({408, 429, 500, 502, 503, 504})
#: Upper bound for a server-requested wait (RetryInfo.retryDelay on HTTP 429).
_RETRY_AFTER_MAX_SECONDS = 60.0
_RETRY_DELAY = re.compile(r"^\s*(\d+(?:\.\d+)?)s\s*$")


def _server_retry_delay(details: object) -> float | None:
    """Seconds the API asks us to wait, from a google.rpc.RetryInfo entry, if present.

    Expected shape: ``{"error": {"details": [{"@type": ".../google.rpc.RetryInfo",
    "retryDelay": "33s"}]}}``. Anything else returns None (caller falls back to exponential
    backoff). The value is capped at ``_RETRY_AFTER_MAX_SECONDS``.
    """
    error = details.get("error") if isinstance(details, Mapping) else None
    items = error.get("details") if isinstance(error, Mapping) else None
    if not isinstance(items, Sequence) or isinstance(items, str):
        return None
    for item in items:
        if not isinstance(item, Mapping):
            continue
        if not str(item.get("@type", "")).endswith("google.rpc.RetryInfo"):
            continue
        match = _RETRY_DELAY.match(str(item.get("retryDelay", "")))
        if match:
            return min(float(match.group(1)), _RETRY_AFTER_MAX_SECONDS)
    return None


_SAFETY_FINISH_REASONS = frozenset(
    {
        "SAFETY",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
        "MODEL_ARMOR",
    }
)
_NETWORK_MODULES = frozenset({"httpx", "httpx2", "httpcore"})


def _enum_name(value: object) -> str:
    return str(getattr(value, "value", value))


def _is_timeout(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__


def _is_network_error(exc: BaseException) -> bool:
    module = type(exc).__module__.split(".")[0]
    return isinstance(exc, OSError) or module in _NETWORK_MODULES


class GeminiLLMClient:
    """Gemini via google-genai with JSON structured output (AGENTS.md §7).

    The SDK reads GEMINI_API_KEY from the environment; this class never touches it.
    Exception messages and logs never contain prompt or email text.
    """

    def __init__(
        self, settings: LLMSettings | None = None, client: _ClientLike | None = None
    ) -> None:
        cfg = settings or LLMSettings()
        if not cfg.llm_model.strip():
            raise ValueError("LLM_MODEL is not set; choose a Gemini model id (AGENTS.md §7).")
        if cfg.llm_price_input_per_mtok is None or cfg.llm_price_output_per_mtok is None:
            raise ValueError(
                "LLM_PRICE_INPUT_PER_MTOK and LLM_PRICE_OUTPUT_PER_MTOK must be set "
                "(set them to 0 explicitly on the free tier)."
            )
        self._settings = cfg
        self._client: _ClientLike = client if client is not None else genai.Client()

    def generate[M: BaseModel](self, *, system: str, user: str, schema: type[M]) -> LLMResult[M]:
        cfg = self._settings
        config = genai_types.GenerateContentConfig(
            system_instruction=system,
            temperature=TEMPERATURE,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            http_options=genai_types.HttpOptions(timeout=int(cfg.llm_timeout_seconds * 1000)),
        )
        attempts = max(0, cfg.llm_max_retries) + 1
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                response = self._client.models.generate_content(
                    model=cfg.llm_model, contents=user, config=config
                )
            except genai_errors.APIError as exc:
                if exc.code in _TRANSIENT_HTTP_CODES and not last:
                    self._backoff(
                        attempt, f"http_{exc.code}", server_delay=_server_retry_delay(exc.details)
                    )
                    continue
                raise LLMError(
                    f"gemini api error: http {exc.code}", code=f"http_{exc.code}"
                ) from None
            except Exception as exc:
                if _is_timeout(exc):
                    if not last:
                        self._backoff(attempt, "timeout")
                        continue
                    raise LLMTimeoutError("gemini request timed out") from None
                if _is_network_error(exc):
                    if not last:
                        self._backoff(attempt, "network")
                        continue
                    raise LLMError("gemini network error", code="network") from None
                raise LLMError(
                    f"gemini client error: {type(exc).__name__}",
                    code=f"client_{type(exc).__name__}",
                ) from None
            return self._to_result(response, schema)
        raise LLMError("gemini retries exhausted")  # pragma: no cover

    def _backoff(self, attempt: int, why: str, server_delay: float | None = None) -> None:
        exponential = min(_BACKOFF_BASE_SECONDS * 2**attempt, _BACKOFF_MAX_SECONDS)
        delay = max(exponential, server_delay) if server_delay is not None else exponential
        log.warning("gemini transient failure (%s); retrying in %.1fs", why, delay)
        time.sleep(delay)

    def _to_result[M: BaseModel](self, response: Any, schema: type[M]) -> LLMResult[M]:
        feedback = getattr(response, "prompt_feedback", None)
        block = getattr(feedback, "block_reason", None)
        if block is not None and _enum_name(block) != "BLOCKED_REASON_UNSPECIFIED":
            raise LLMSafetyBlockError(_enum_name(block))
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            finish = getattr(candidates[0], "finish_reason", None)
            if finish is not None and _enum_name(finish) in _SAFETY_FINISH_REASONS:
                raise LLMSafetyBlockError(_enum_name(finish))
        try:
            text = response.text
        except Exception:
            text = None
        if not isinstance(text, str) or not text.strip():
            raise LLMSchemaError("empty response from model")
        try:
            parsed = schema.model_validate_json(text)
        except ValidationError as exc:
            # Pydantic messages can echo input values; keep only error locations/types.
            detail = "; ".join(
                f"{'.'.join(str(p) for p in e['loc'])}: {e['type']}" for e in exc.errors()
            )
            raise LLMSchemaError(f"response failed schema validation: {detail}") from None
        usage = getattr(response, "usage_metadata", None)
        version = getattr(response, "model_version", None)
        return LLMResult(
            parsed=parsed,
            model=version if isinstance(version, str) and version else self._settings.llm_model,
            input_tokens=int(getattr(usage, "prompt_token_count", None) or 0),
            # Thinking tokens are billed as output, so they count towards output cost.
            output_tokens=int(getattr(usage, "candidates_token_count", None) or 0)
            + int(getattr(usage, "thoughts_token_count", None) or 0),
        )


@dataclass(frozen=True)
class FakeCall:
    system: str
    user: str
    schema: type[BaseModel]


_BENIGN: dict[type[BaseModel], dict[str, Any]] = {
    InvestigationResult: {
        "risk_level": "low",
        "likely_phishing": False,
        "tactics": [],
        "evidence": [],
        "suspicious_elements": [],
        "agent_assessment": "legitimate",
        "summary": "No suspicious indicators found (fake LLM).",
    },
    ExplanationResult: {
        "headline": "No significant concerns",
        "summary": "The fake LLM found nothing suspicious in this email.",
        "key_points": [],
        "confidence_statement": "Deterministic fake output; not a real analysis.",
    },
}


class FakeLLMClient:
    """Deterministic client for tests and USE_FAKE_LLM=true; makes no network calls.

    `script` maps an output schema to a sequence of items consumed one per call:
    a dict (validated against the schema) or an Exception (raised). When a
    schema has no scripted items left, a benign valid output is returned.
    """

    model_id = "fake"

    def __init__(
        self, script: Mapping[type[BaseModel], Sequence[dict[str, Any] | Exception]] | None = None
    ) -> None:
        self._queues: defaultdict[type[BaseModel], deque[dict[str, Any] | Exception]] = defaultdict(
            deque
        )
        for schema, items in (script or {}).items():
            self._queues[schema].extend(items)
        self.calls: list[FakeCall] = []

    def generate[M: BaseModel](self, *, system: str, user: str, schema: type[M]) -> LLMResult[M]:
        self.calls.append(FakeCall(system=system, user=user, schema=schema))
        queue = self._queues[schema]
        item: dict[str, Any] | Exception
        if queue:
            item = queue.popleft()
        elif schema in _BENIGN:
            item = _BENIGN[schema]
        else:
            raise LLMSchemaError(f"no fake output defined for {schema.__name__}")
        if isinstance(item, Exception):
            raise item
        try:
            parsed = schema.model_validate(item)
        except ValidationError as exc:
            raise LLMSchemaError(str(exc)) from exc
        return LLMResult(parsed=parsed, model=self.model_id, input_tokens=0, output_tokens=0)
