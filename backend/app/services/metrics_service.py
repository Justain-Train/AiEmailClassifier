"""Serve offline evaluation files read-only (PRD D-8). Missing or malformed → section is null."""

import json
import logging
from pathlib import Path
from typing import Any

from app.schemas import MetricsReport

log = logging.getLogger("app.metrics")

SECTIONS = (
    "model_comparison",
    "training_size",
    "test_report",
    "feature_analysis",
    "error_analysis",
)


def _load(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("malformed metrics file", extra={"file": path.name})
        return None
    if not isinstance(data, dict):
        log.warning("metrics file is not a JSON object", extra={"file": path.name})
        return None
    return data


def load_metrics(metrics_dir: str) -> MetricsReport:
    base = Path(metrics_dir)
    return MetricsReport.model_validate({s: _load(base / f"{s}.json") for s in SECTIONS})
