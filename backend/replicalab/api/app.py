"""Application factory: middleware, error shape and routers."""

from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from replicalab import __version__
from replicalab.api import (
    routes_account,
    routes_experiments,
    routes_platform,
    routes_projects,
    routes_research,
)
from replicalab.api.schemas import ErrorResponse
from replicalab.core.config import get_settings
from replicalab.core.errors import AppError
from replicalab.core.observability import configure_logging, metrics, trace_id
from replicalab.db.models import ImmutableRecordError

# Python 3.12 and 3.13 name these two differently. The published description must not.
_PHRASES = {413: "Content Too Large", 422: "Unprocessable Content"}

log = logging.getLogger("replicalab.api")
_TRACE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SAFE = {"GET", "HEAD", "OPTIONS"}


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {
        "error": {"code": code, "message": message, "details": details, "trace_id": trace_id.get()}
    }


class Gate:
    """Trace ids, request size limit, cross-site protection, security headers and access log."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        s, headers = get_settings(), Headers(scope=scope)
        given = headers.get("x-request-id", "")
        token = trace_id.set(given if _TRACE.match(given) else uuid.uuid4().hex)
        started, status = time.perf_counter(), 500

        async def reply(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                out = MutableHeaders(scope=message)
                out["X-Request-Id"] = trace_id.get()
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "same-origin"
                out.setdefault("Cache-Control", "no-store")
                out.setdefault("X-Frame-Options", "SAMEORIGIN")
                if not scope["path"].startswith("/api/docs"):
                    out.setdefault(
                        "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
                    )
                if s.cookie_secure:
                    out["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        limit = max(s.max_paper_bytes, s.max_dataset_bytes, s.max_archive_bytes) + (1 << 20)
        if not headers.get("content-type", "").startswith("multipart/"):
            limit = 2 << 20
        seen = 0

        async def bounded() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > limit:
                raise HTTPException(413, "The request is too large.")
            return message

        try:
            length = headers.get("content-length", "0")
            if not length.isdigit() or int(length) > limit:
                await JSONResponse(error_body("too_large", "The request is too large."), 413)(
                    scope, receive, reply
                )
            elif not self._same_site(scope, headers):
                body = error_body("cross_site", "This request did not come from the application.")
                await JSONResponse(body, 403)(scope, receive, reply)
            else:
                await self.app(scope, bounded, reply)
        finally:
            seconds = time.perf_counter() - started
            metrics.observe("replicalab_request_seconds", seconds)
            metrics.count(
                "replicalab_requests_total", method=scope["method"], status=f"{status // 100}xx"
            )
            log.info("request", extra={"fields": {"method": scope["method"], "path": scope["path"], "status": status,
                                                  "ms": round(seconds * 1000, 1)}})  # fmt: skip
            trace_id.reset(token)

    @staticmethod
    def _same_site(scope: Scope, headers: Headers) -> bool:
        """Browsers cannot add this header across sites without a preflight, which is refused."""
        if scope["method"] in SAFE or headers.get("authorization", "").lower().startswith(
            "bearer "
        ):
            return True
        if headers.get("x-requested-with", "").lower() != "replicalab":
            return False
        origin = headers.get("origin")
        if not origin or origin in get_settings().allowed_origins:
            return True
        return urlsplit(origin).netloc == headers.get("host")


def create_app() -> FastAPI:
    configure_logging()
    errors: dict[int | str, dict[str, Any]] = {
        c: {"model": ErrorResponse} | ({"description": _PHRASES[c]} if c in _PHRASES else {})
        for c in (400, 401, 403, 404, 409, 413, 422, 429, 503)
    }
    app = FastAPI(
        title="ReplicaLab API", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json",
        redoc_url=None, responses=errors, separate_input_output_schemas=False,
        generate_unique_id_function=lambda r: r.name,
        description="Turn published research into independently verifiable experiments.",
    )  # fmt: skip

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.message, exc.details), exc.status)

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed", 413: "too_large"}.get(
            exc.status_code, "http_error"
        )
        return JSONResponse(error_body(code, str(exc.detail)), exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
            for e in exc.errors()
        ]
        first = issues[0] if issues else {"field": "", "message": "The request is not valid."}
        text = f"{first['field']}: {first['message']}" if first["field"] else first["message"]
        return JSONResponse(error_body("invalid_request", text, issues), 422)

    @app.exception_handler(ImmutableRecordError)
    async def _immutable(_: Request, exc: ImmutableRecordError) -> JSONResponse:
        log.error("immutable record", extra={"fields": {"detail": str(exc)}})
        return JSONResponse(error_body("immutable", "Historical records cannot be changed."), 409)

    @app.exception_handler(Exception)
    async def _crash(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error", exc_info=exc)
        return JSONResponse(
            error_body("internal", "Something went wrong on our side. Quote the trace id."), 500
        )

    for r in (
        routes_account,
        routes_projects,
        routes_research,
        routes_experiments,
        routes_platform,
    ):
        app.include_router(r.router, prefix="/api/v1")
    app.include_router(routes_research.library, prefix="/api/v1")
    app.include_router(routes_platform.health)
    app.add_middleware(Gate)
    return app
