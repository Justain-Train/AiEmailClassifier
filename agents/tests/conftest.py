"""Pytest hooks for agents tests: register and gate the opt-in `live` marker."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "live: real Gemini call; opt-in via `pytest -m live`")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip `live` tests unless the user selected them with -m (never runs by default)."""
    if "live" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="live test: run with `pytest -m live` and GEMINI_API_KEY")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
