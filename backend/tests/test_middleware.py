"""BE-3: request id, every error code in API.md §4, auth on/off, size limit, CORS."""

import json
import logging

import httpx
import pytest

from app.stubs import StubPredictor
from contracts import EmailInput, MLPrediction
from tests.conftest import LEGIT_EMAIL, ClientFactory


async def test_request_id_generated_and_echoed(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert len(r.headers["x-request-id"]) == 32
    r = await client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"


async def test_400_malformed_json(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/emails", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "bad_request"
    assert err["request_id"] == r.headers["x-request-id"]


async def test_422_validation_details(client: httpx.AsyncClient) -> None:
    r = await client.post("/emails", json={"subject": "no body"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert {"field": "body", "issue": "Field required"} in err["details"]


async def test_401_when_api_key_set(make_client: ClientFactory) -> None:
    app, client = await make_client(api_key="s3cret")
    async with app.router.lifespan_context(app), client:
        assert (await client.get("/health")).status_code == 200  # health is open
        r = await client.get("/emails")
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "unauthorized"
        assert (await client.get("/emails", headers={"X-API-Key": "wrong"})).status_code == 401
        assert (await client.get("/emails", headers={"X-API-Key": "s3cret"})).status_code == 200


async def test_auth_disabled_by_default(client: httpx.AsyncClient) -> None:
    assert (await client.get("/emails")).status_code == 200


async def test_413_payload_too_large(client: httpx.AsyncClient) -> None:
    r = await client.post("/emails", json={**LEGIT_EMAIL, "body": "x" * 5000})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "payload_too_large"
    assert (await client.get("/emails")).json()["total"] == 0


async def test_413_without_content_length(client: httpx.AsyncClient) -> None:
    async def chunks():  # type: ignore[no-untyped-def]
        payload = json.dumps({**LEGIT_EMAIL, "body": "x" * 5000}).encode()
        for i in range(0, len(payload), 1000):
            yield payload[i : i + 1000]

    r = await client.post("/emails", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


async def test_503_model_unavailable(make_client: ClientFactory) -> None:
    app, client = await make_client()
    async with app.router.lifespan_context(app), client:
        app.state.service.predictor = None
        for r in (
            await client.post("/emails", json=LEGIT_EMAIL),
            await client.post("/classify", json=LEGIT_EMAIL),
            await client.get("/models/current"),
        ):
            assert r.status_code == 503
            assert r.json()["error"]["code"] == "model_unavailable"
        health = (await client.get("/health")).json()
        assert health["status"] == "degraded" and health["model_loaded"] is False


class _ExplodingPredictor(StubPredictor):
    def predict(self, email: EmailInput) -> MLPrediction:
        raise RuntimeError("secret internal detail")


async def test_500_is_generic_and_email_kept_as_received(
    make_client: ClientFactory, caplog: pytest.LogCaptureFixture
) -> None:
    app, client = await make_client(predictor=_ExplodingPredictor())
    async with app.router.lifespan_context(app), client:
        with caplog.at_level(logging.ERROR):
            r = await client.post("/emails", json=LEGIT_EMAIL)
        assert r.status_code == 500
        err = r.json()["error"]
        assert err["code"] == "internal_error"
        assert "secret" not in err["message"]
        items = (await client.get("/emails")).json()["items"]
        assert [i["status"] for i in items] == ["received"]


async def test_404_unknown_route(client: httpx.AsyncClient) -> None:
    r = await client.get("/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


async def test_cors_allowed_and_denied(client: httpx.AsyncClient) -> None:
    preflight = await client.options(
        "/emails",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-api-key",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"

    r = await client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "x-request-id" in r.headers["access-control-expose-headers"].lower()

    r = await client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


async def test_cors_headers_on_401(make_client: ClientFactory) -> None:
    app, client = await make_client(api_key="k")
    async with app.router.lifespan_context(app), client:
        r = await client.get("/emails", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 401
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


async def test_logs_never_contain_body(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    marker = "UNIQUE-BODY-MARKER-9f3a"
    with caplog.at_level(logging.DEBUG):
        await client.post("/emails", json={**LEGIT_EMAIL, "body": marker})
    assert caplog.records
    assert all(marker not in r.getMessage() and marker not in str(vars(r)) for r in caplog.records)
