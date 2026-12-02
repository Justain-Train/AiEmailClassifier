"""BE-2: every endpoint, status lifecycle, filters, pagination."""

import uuid
from typing import Any

import httpx

from app.stubs import StubOrchestrator
from tests.conftest import LEGIT_EMAIL, SPAM_EMAIL, ClientFactory


async def _submit(client: httpx.AsyncClient, payload: dict[str, Any]) -> dict[str, Any]:
    r = await client.post("/emails", json=payload)
    assert r.status_code == 202, r.text
    return r.json()  # type: ignore[no-any-return]


async def test_health(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "database": True,
        "model_loaded": True,
        "model_version": "stub-0",
    }


async def test_submit_spam_runs_agents_to_completion(client: httpx.AsyncClient) -> None:
    body = await _submit(client, SPAM_EMAIL)
    assert body["status"] == "investigating"
    assert body["classification"]["label"] == "spam"
    assert body["routing"] == {"run_agents": True, "reason": "suspicious_label", "threshold": 0.9}

    detail = (await client.get(f"/emails/{body['id']}")).json()
    assert detail["status"] == "completed"
    assert detail["investigation"]["result"]["likely_phishing"] is True
    assert detail["investigation"]["meta"]["status"] == "succeeded"
    assert detail["explanation"]["result"]["headline"]
    # Agents never change the stored label.
    assert detail["classification"] == body["classification"]


async def test_submit_legit_skips_agents(client: httpx.AsyncClient) -> None:
    body = await _submit(client, LEGIT_EMAIL)
    assert body["status"] == "completed"
    assert body["routing"]["reason"] == "high_confidence_legitimate"
    assert body["investigation"] == {"result": None, "meta": None}


async def test_agent_failure_keeps_ml_result(make_client: ClientFactory) -> None:
    app, client = await make_client(orchestrator=StubOrchestrator(threshold=0.9, fail=True))
    async with app.router.lifespan_context(app), client:
        body = await _submit(client, SPAM_EMAIL)
        detail = (await client.get(f"/emails/{body['id']}")).json()
    assert detail["status"] == "agent_failed"
    assert detail["classification"]["label"] == "spam"
    assert detail["investigation"]["result"] is None
    assert detail["investigation"]["meta"]["error"] == "stub failure"


async def test_html_is_converted_to_text(client: httpx.AsyncClient) -> None:
    payload = {
        "subject": "Hi",
        "body": "<html><body><p>Hello</p><script>x()</script>"
        '<a href="http://evil.example/x">click</a></body></html>',
        "content_type": "html",
    }
    body = await _submit(client, payload)
    stored = body["email"]["body"]
    assert "<" not in stored
    assert "x()" not in stored
    assert "http://evil.example/x" in stored


async def test_classify_is_stateless(client: httpx.AsyncClient) -> None:
    r = await client.post("/classify", json=SPAM_EMAIL)
    assert r.status_code == 200
    assert set(r.json()) == {"classification", "features", "routing"}
    assert (await client.get("/emails")).json()["total"] == 0


async def test_get_unknown_email_404(client: httpx.AsyncClient) -> None:
    r = await client.get(f"/emails/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


async def test_manual_investigate(client: httpx.AsyncClient) -> None:
    body = await _submit(client, LEGIT_EMAIL)
    r = await client.post(f"/emails/{body['id']}/investigate")
    assert r.status_code == 202
    assert r.json()["status"] == "investigating"
    assert r.json()["routing"]["reason"] == "manual"
    detail = (await client.get(f"/emails/{body['id']}")).json()
    assert detail["status"] == "completed"
    assert detail["investigation"]["meta"]["status"] == "succeeded"


async def test_investigate_conflict_when_running(
    client: httpx.AsyncClient, database_url: str
) -> None:
    from sqlalchemy import create_engine, text

    body = await _submit(client, LEGIT_EMAIL)
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE emails SET status='investigating' WHERE id=:id"), {"id": body["id"]}
        )
    engine.dispose()
    r = await client.post(f"/emails/{body['id']}/investigate")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "conflict"


async def test_investigate_unknown_404(client: httpx.AsyncClient) -> None:
    r = await client.post(f"/emails/{uuid.uuid4()}/investigate")
    assert r.status_code == 404


async def test_explain_reruns_only_explanation(client: httpx.AsyncClient) -> None:
    body = await _submit(client, SPAM_EMAIL)
    first = (await client.get(f"/emails/{body['id']}")).json()
    r = await client.post(f"/emails/{body['id']}/explain")
    assert r.status_code == 202
    assert r.json()["status"] == "explaining"
    detail = (await client.get(f"/emails/{body['id']}")).json()
    assert detail["status"] == "completed"
    assert detail["investigation"] == first["investigation"]


async def test_explain_without_investigation_409(client: httpx.AsyncClient) -> None:
    body = await _submit(client, LEGIT_EMAIL)
    r = await client.post(f"/emails/{body['id']}/explain")
    assert r.status_code == 409


async def test_list_filters_search_sort_paginate(client: httpx.AsyncClient) -> None:
    spam = await _submit(client, SPAM_EMAIL)
    legit = await _submit(client, LEGIT_EMAIL)
    await _submit(client, {**LEGIT_EMAIL, "subject": "Notes 100%_done"})

    page = (await client.get("/emails", params={"page_size": 2})).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["page_size"] == 2
    assert (await client.get("/emails", params={"page": 2, "page_size": 2})).json()["items"]

    spam_only = (await client.get("/emails", params={"label": "spam"})).json()
    assert [i["id"] for i in spam_only["items"]] == [spam["id"]]
    assert spam_only["items"][0]["risk_level"] == "high"
    assert spam_only["items"][0]["likely_phishing"] is True

    assert (await client.get("/emails", params={"risk_level": "high"})).json()["total"] == 1
    assert (await client.get("/emails", params={"likely_phishing": "true"})).json()["total"] == 1
    assert (await client.get("/emails", params={"status": "completed"})).json()["total"] == 3

    found = (await client.get("/emails", params={"q": "lunch"})).json()
    assert [i["id"] for i in found["items"]] == [legit["id"]]
    # LIKE wildcards in the query are matched literally.
    assert (await client.get("/emails", params={"q": "100%_"})).json()["total"] == 1
    assert (await client.get("/emails", params={"q": "%"})).json()["total"] == 1

    by_conf = (await client.get("/emails", params={"sort": "-confidence"})).json()["items"]
    confs = [i["confidence"] for i in by_conf]
    assert confs == sorted(confs, reverse=True)

    newest_first = (await client.get("/emails")).json()["items"]
    assert newest_first[0]["created_at"] >= newest_first[-1]["created_at"]


async def test_list_date_range(client: httpx.AsyncClient) -> None:
    await _submit(client, LEGIT_EMAIL)
    future = (await client.get("/emails", params={"from": "2999-01-01T00:00:00Z"})).json()
    assert future["total"] == 0
    past = (await client.get("/emails", params={"to": "2999-01-01T00:00:00Z"})).json()
    assert past["total"] == 1


async def test_list_rejects_bad_params(client: httpx.AsyncClient) -> None:
    for params in ({"page_size": 101}, {"page": 0}, {"label": "phishing"}, {"sort": "x"}):
        r = await client.get("/emails", params=params)
        assert r.status_code == 422, params
        assert r.json()["error"]["code"] == "validation_error"


async def test_models_current(client: httpx.AsyncClient) -> None:
    r = await client.get("/models/current")
    assert r.status_code == 200
    assert r.json()["model_version"] == "stub-0"


async def test_recover_stuck_emails(client: httpx.AsyncClient, database_url: str) -> None:
    from datetime import timedelta

    from sqlalchemy import create_engine, text

    body = await _submit(client, SPAM_EMAIL)
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE emails SET status='explaining', updated_at=now() - interval '1 hour' "
                "WHERE id=:id"
            ),
            {"id": body["id"]},
        )
    engine.dispose()
    service = client._transport.app.state.service  # type: ignore[attr-defined]
    recovered = await service.recover_stuck(timedelta(minutes=10))
    assert [str(i) for i in recovered] == [body["id"]]
    assert (await client.get(f"/emails/{body['id']}")).json()["status"] == "completed"
