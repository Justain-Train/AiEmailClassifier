"""BE-3: request id, size limit, API-key auth, JSON logging, error format (API.md §1, §4, §6)."""

import json
import logging
import secrets
import sys
import time
import uuid
from contextvars import ContextVar
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import ApiError
from app.settings import Settings

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
log = logging.getLogger("app.http")

REQUEST_ID_HEADER = "X-Request-ID"
UNAUTHENTICATED_PATHS = ("/api/v1/health",)


# --- logging ----------------------------------------------------------------------------------

_STD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {"message"}


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Extra fields come from `extra=`. Bodies are never passed in."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        payload.update({k: v for k, v in vars(record).items() if k not in _STD_ATTRS})
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    """JSON lines on stdout for the `app` logger tree. Idempotent; leaves the root logger alone."""
    logger = logging.getLogger("app")
    logger.setLevel(level.upper())
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)


# --- errors -----------------------------------------------------------------------------------


def error_response(
    status: int, code: str, message: str, details: list[dict[str, str]] | None = None
) -> JSONResponse:
    rid = request_id_var.get()
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": rid,
            }
        },
        headers={REQUEST_ID_HEADER: rid} if rid else None,
    )


async def _api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(exc.status_code, exc.code, exc.message)


def _strip_location(loc: tuple[object, ...]) -> tuple[object, ...]:
    """("body", "subject") -> ("subject",): the first element is where, not what."""
    return loc[1:] if loc and loc[0] in ("body", "query", "path", "header") else loc


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = exc.errors()
    if any(e.get("type") == "json_invalid" for e in errors):
        return error_response(400, "bad_request", "Malformed JSON")
    details = [
        {
            "field": ".".join(str(p) for p in _strip_location(tuple(e.get("loc", ())))),
            "issue": str(e.get("msg", "invalid")),
        }
        for e in errors
    ]
    return error_response(422, "validation_error", "Request validation failed", details)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    codes = {404: "not_found", 405: "bad_request", 400: "bad_request"}
    return error_response(exc.status_code, codes.get(exc.status_code, "bad_request"), exc.detail)


async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error", exc_info=exc)
    return error_response(500, "internal_error", "Internal server error")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled)


# --- pure ASGI middleware ---------------------------------------------------------------------


class _BodyTooLarge(Exception):
    pass


class RequestContextMiddleware:
    """Outermost: request id, auth, size limit, access log. Pure ASGI so it streams safely."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        rid = headers.get(REQUEST_ID_HEADER.lower()) or uuid.uuid4().hex
        rid = rid[:128]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status_holder = {"status": 500}

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                raw = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"
                ]
                raw.append((b"x-request-id", rid.encode()))
                message["headers"] = raw
            await send(message)

        try:
            reject = self._precheck(scope, headers)
            if reject is not None:
                await reject(scope, receive, send_with_id)
                return

            if "content-length" in headers:
                # Declared length was already checked in _precheck.
                await self.app(scope, receive, send_with_id)
                return
            # No declared length (chunked): buffer up to the limit, then replay to the app.
            try:
                body = await self._read_limited(receive)
            except _BodyTooLarge:
                await self._too_large()(scope, receive, send_with_id)
                return
            replayed = False

            async def replay() -> Message:
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            await self.app(scope, replay, send_with_id)
        finally:
            log.info(
                "request",
                extra={
                    "method": scope["method"],
                    "route": scope["path"],
                    "status_code": status_holder["status"],
                    "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            request_id_var.reset(token)

    async def _read_limited(self, receive: Receive) -> bytes:
        chunks: list[bytes] = []
        size = 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.settings.max_email_bytes:
                raise _BodyTooLarge
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        return b"".join(chunks)

    def _too_large(self) -> JSONResponse:
        return error_response(
            413,
            "payload_too_large",
            f"Request body exceeds {self.settings.max_email_bytes} bytes",
        )

    def _precheck(self, scope: Scope, headers: dict[str, str]) -> JSONResponse | None:
        if scope["method"] == "OPTIONS":
            return None  # CORS preflight is handled by CORSMiddleware.
        key = self.settings.api_key
        if key and scope["path"] not in UNAUTHENTICATED_PATHS:
            supplied = headers.get("x-api-key", "")
            if not secrets.compare_digest(supplied.encode(), key.encode()):
                return error_response(401, "unauthorized", "Missing or invalid API key")
        length = headers.get("content-length")
        if length and length.isdigit() and int(length) > self.settings.max_email_bytes:
            return self._too_large()
        return None


def install_middleware(app: FastAPI, settings: Settings) -> None:
    # Starlette: the last middleware added is the outermost. CORS goes outside so that preflights
    # never hit auth and 401/413 responses still carry CORS headers the browser can read.
    app.add_middleware(RequestContextMiddleware, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
