"""BE-5: /stats aggregates on seeded rows; /metrics with present, missing, malformed files."""

import json
from pathlib import Path

import httpx

from app.settings import Settings
from tests.conftest import LEGIT_EMAIL, SPAM_EMAIL


async def test_stats_empty(client: httpx.AsyncClient) -> None:
    s = (await client.get("/stats")).json()
    assert s["total"] == 0
    assert s["by_label"] == {"legitimate": 0, "spam": 0}
    assert s["routed_to_agents_pct"] == 0.0
    assert s["avg_agent_latency_ms"] is None
    assert s["recent_suspicious"] == []


async def test_stats_seeded(client: httpx.AsyncClient) -> None:
    for payload in (SPAM_EMAIL, SPAM_EMAIL, LEGIT_EMAIL, LEGIT_EMAIL):
        assert (await client.post("/emails", json=payload)).status_code == 202
    s = (await client.get("/stats")).json()
    assert s["total"] == 4
    assert s["by_label"] == {"legitimate": 2, "spam": 2}
    assert s["by_status"]["completed"] == 4
    assert s["by_risk"] == {"low": 0, "medium": 0, "high": 2}
    assert s["likely_phishing_count"] == 2
    assert s["routed_to_agents_pct"] == 50.0
    assert s["agent_failure_pct"] == 0.0
    assert s["avg_agent_latency_ms"] == 1.0
    assert s["total_llm_cost_usd"] == 0.0
    assert len(s["recent_suspicious"]) == 2
    assert all(e["label"] == "spam" for e in s["recent_suspicious"])


async def test_metrics_missing_files_are_null(client: httpx.AsyncClient) -> None:
    r = await client.get("/metrics")
    assert r.status_code == 200
    assert set(r.json().values()) == {None}


async def test_metrics_present_and_malformed(client: httpx.AsyncClient, settings: Settings) -> None:
    d = Path(settings.metrics_dir)
    d.mkdir(parents=True)
    comparison = {"schema_version": 1, "is_placeholder": False, "runs": []}
    (d / "model_comparison.json").write_text(json.dumps(comparison))
    (d / "training_size.json").write_text("{not json")
    (d / "test_report.json").write_text("[1, 2]")
    body = (await client.get("/metrics")).json()
    assert body["model_comparison"] == comparison
    assert body["training_size"] is None
    assert body["test_report"] is None
    assert body["feature_analysis"] is None
