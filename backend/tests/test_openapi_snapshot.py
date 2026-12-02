"""Contract test (TESTING.md §4). A diff fails CI until the snapshot is updated on purpose:

    UPDATE_OPENAPI_SNAPSHOT=1 uv run pytest backend/tests/test_openapi_snapshot.py

Then tell Dev 4 the API contract changed.
"""

import json
import os
from pathlib import Path

from app.main import create_app
from app.settings import Settings
from app.stubs import StubOrchestrator, StubPredictor

SNAPSHOT = Path(__file__).with_name("openapi.snapshot.json")


def test_openapi_matches_snapshot() -> None:
    app = create_app(
        Settings(), predictor=StubPredictor(), orchestrator=StubOrchestrator(threshold=0.9)
    )
    current = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_OPENAPI_SNAPSHOT") == "1" or not SNAPSHOT.exists():
        SNAPSHOT.write_text(current)
    assert SNAPSHOT.read_text() == current, (
        "OpenAPI spec changed. If intended, rerun with UPDATE_OPENAPI_SNAPSHOT=1 and tell Dev 4."
    )
