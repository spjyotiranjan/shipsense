"""Credential-free local diagnostic API; no domain authorization exceptions."""

import asyncio
import logging
import os
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from shipsense_domain.models import IdentityContract
from shipsense_domain.sessions import AUTH_CORRELATION_ID
from starlette._utils import get_route_path
from starlette.exceptions import HTTPException

from shipsense_api.access_routes import access_router
from shipsense_api.diagnostics import (
    ApiError,
    ErrorDetail,
    LivenessResponse,
    ReadinessGate,
    ReadinessResponse,
    VersionResponse,
)
from shipsense_api.hosted import HostedReadiness
from shipsense_api.hosted_auth_runtime import hosted_auth_runtime
from shipsense_api.local_auth_runtime import local_auth_runtime
from shipsense_api.oauth_routes import oauth_router
from shipsense_api.reference_access import reference_router
from shipsense_api.service_credentials import ServiceKey
from shipsense_api.session_bridge import (
    AUTH_ROUTE_PREFIX,
    SessionAuthority,
    SessionIssuer,
    session_router,
)
from shipsense_api.telemetry import logger

LOGGER = logger.getChild("diagnostics")
REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
VERSION = "0.1.0-dev"


def safe_error(request: Request, status: int) -> JSONResponse:
    code: Literal["DEPENDENCY_UNAVAILABLE", "INVALID_REQUEST", "INTERNAL_ERROR"]
    if status == 503:
        code, message = "DEPENDENCY_UNAVAILABLE", "A required dependency is unavailable."
    elif status >= 500:
        code, message = "INTERNAL_ERROR", "The request could not be completed."
    else:
        code, message = "INVALID_REQUEST", "The request is invalid."
    body = ApiError(
        error=ErrorDetail(
            code=code,
            message=message,
            requestId=request.state.request_id,
            retryable=status >= 500,
        )
    )
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


def error_contract(status: int) -> dict[str, object]:
    example = {
        "error": {
            "code": "DEPENDENCY_UNAVAILABLE"
            if status == 503
            else ("INTERNAL_ERROR" if status == 500 else "INVALID_REQUEST"),
            "message": "A required dependency is unavailable."
            if status == 503
            else (
                "The request could not be completed."
                if status == 500
                else "The request is invalid."
            ),
            "requestId": "req-local-001",
            "retryable": status >= 500,
        }
    }
    return {"model": ApiError, "content": {"application/json": {"example": example}}}


class FoundationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    service: Literal["shipsense-api"] = "shipsense-api"
    mode: Literal["local-foundation"] = "local-foundation"


def create_app(
    readiness: ReadinessGate | None = None,
    *,
    session_authority: SessionAuthority | None = None,
    session_issuer: SessionIssuer | None = None,
    service_keys: dict[str, ServiceKey] | None = None,
) -> FastAPI:
    # This package has no production configuration or adapters yet.
    if os.environ.get("SHIPSENSE_PROFILE", "local") != "local":
        raise RuntimeError("SHIPSENSE_PROFILE must be local for the foundation.")

    configured_auth = session_authority is None and session_issuer is None and service_keys is None
    hosted_auth = hosted_auth_runtime(os.environ) if configured_auth else None
    auth_runtime = hosted_auth or (local_auth_runtime(os.environ) if configured_auth else None)
    if auth_runtime is not None:
        session_authority, session_issuer, service_keys = (
            auth_runtime.authority,
            auth_runtime.issuer,
            auth_runtime.keys,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime: HostedReadiness | None = None
        if readiness is None:
            try:
                runtime = await HostedReadiness.from_environment(os.environ)
                app.state.readiness_gate = runtime.gate
            except Exception:
                # Invalid configuration keeps public diagnostics available. Never
                # log validation errors, paths, dependency addresses or secrets.
                LOGGER.info("dependency_adapters=unavailable")
        app.state.dependency_runtime = runtime
        outbox = (
            asyncio.create_task(hosted_auth.passwords.run_outbox())
            if hosted_auth is not None and hosted_auth.passwords is not None
            else None
        )
        try:
            yield
        finally:
            app.state.readiness_gate = ReadinessGate()
            app.state.dependency_runtime = None
            if outbox is not None:
                outbox.cancel()
                with suppress(asyncio.CancelledError):
                    await outbox
            if auth_runtime is not None:
                await auth_runtime.close()
            if runtime is not None:
                try:
                    await runtime.close()
                except Exception:
                    LOGGER.info("dependency_adapters=shutdown_failed")

    app = FastAPI(
        title="ShipSense FastAPI Backend",
        description=(
            "Canonical diagnostics, internal authentication, sessions and protected workspace "
            "operations. Workspace calls require both a route-scoped web service credential and "
            "the canonical session handle. Use the Next.js reference for browser-facing routes."
        ),
        openapi_tags=[
            {"name": "Diagnostics", "description": "Version, liveness and storage readiness."},
            {"name": "Session bridge", "description": "BFF-only canonical sessions."},
            {
                "name": "Authentication",
                "description": "BFF-only OAuth and password proof exchanges.",
            },
            {
                "name": "Workspace",
                "description": "Protected project access, account methods, approvals and audit.",
            },
        ],
        swagger_ui_parameters={
            "docExpansion": "list",
            "displayRequestDuration": True,
            "persistAuthorization": False,
            "queryConfigEnabled": False,
            "validatorUrl": None,
        },
        swagger_ui_oauth2_redirect_url=None,
        version="0.1.0",
        responses={422: error_contract(422), 500: error_contract(500)},
        lifespan=lifespan,
    )
    app.state.readiness_gate = readiness if readiness is not None else ReadinessGate()

    @app.middleware("http")
    async def correlation(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.monotonic()
        supplied = request.headers.getlist("x-request-id")
        # Use the same ASGI root-path handling as the router.
        auth = get_route_path(request.scope).startswith(AUTH_ROUTE_PREFIX + "/")
        pattern = AUTH_CORRELATION_ID if auth else REQUEST_ID_PATTERN
        valid = len(supplied) == 1 and re.fullmatch(pattern, supplied[0]) is not None
        request.state.request_id = (
            supplied[0] if valid else (str(uuid4()) if auth else "req-" + uuid4().hex)
        )
        if supplied and not valid:
            response: Response = safe_error(request, 422)
        else:
            try:
                response = await call_next(request)
            except Exception:
                response = safe_error(request, 500)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        # Never log URL/query/header values, rejected payloads or exception text.
        route = getattr(request.scope.get("route"), "path", "<unmatched>")
        method = (
            request.method
            if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
            else "OTHER"
        )
        request_id = (
            request.state.request_id
            if auth or not valid or re.fullmatch(AUTH_CORRELATION_ID, request.state.request_id)
            else "<client-provided>"
        )
        LOGGER.log(
            logging.ERROR if response.status_code >= 500 else logging.INFO,
            "event=http.request request_id=%s method=%s route=%s status=%d duration_ms=%.1f",
            request_id,
            method,
            route,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        return safe_error(request, 422)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return safe_error(request, exc.status_code)

    @app.get(
        "/api/v1/version",
        tags=["Diagnostics"],
        summary="Read API version",
        description="Independent of storage readiness. Accepts an optional request ID for correlation.",
        response_model=VersionResponse,
        responses={
            200: {
                "content": {
                    "application/json": {
                        "example": {
                            "service": "shipsense-api",
                            "version": VERSION,
                            "apiVersion": "v1",
                            "observedAt": "2026-11-08T00:00:00Z",
                        }
                    }
                }
            }
        },
    )
    async def version(
        x_request_id: str | None = Header(
            default=None, min_length=1, max_length=64, pattern=REQUEST_ID_PATTERN
        ),
    ) -> VersionResponse:
        return VersionResponse(version=VERSION, observedAt=datetime.now(UTC))

    @app.get(
        "/health/live",
        tags=["Diagnostics"],
        summary="Check process liveness",
        description="Returns when the FastAPI process can serve requests.",
        response_model=LivenessResponse,
        responses={200: {"content": {"application/json": {"example": {"status": "alive"}}}}},
    )
    async def live() -> LivenessResponse:
        return LivenessResponse()

    @app.get(
        "/health/ready",
        tags=["Diagnostics"],
        summary="Check dependency readiness",
        description="Returns 503 when configured MongoDB or object storage is unavailable.",
        response_model=ReadinessResponse,
        responses={
            503: error_contract(503),
            200: {"content": {"application/json": {"example": {"status": "ready"}}}},
        },
    )
    async def ready(request: Request) -> ReadinessResponse | JSONResponse:
        if not await app.state.readiness_gate.ready():
            return safe_error(request, 503)
        return ReadinessResponse()

    @app.get(
        "/foundation",
        tags=["Diagnostics"],
        summary="Read foundation mode",
        response_model=FoundationResponse,
    )
    def foundation() -> FoundationResponse:
        # Explicit public local diagnostic: no customer data or dependencies.
        return FoundationResponse()

    app.include_router(session_router(session_authority, service_keys, issuer=session_issuer))
    app.include_router(
        oauth_router(
            hosted_auth.exchange if hosted_auth else None,
            service_keys,
            hosted_auth.passwords if hosted_auth else None,
        )
    )

    app.include_router(access_router(hosted_auth, service_keys, os.environ.get("NEXTAUTH_URL", "")))

    app.include_router(reference_router(hosted_auth.workspaces if hosted_auth else None))

    # Publish the shared domain models without exposing an unauthenticated domain route.
    schema = app.openapi()
    # Workspace authority requires both headers. Model the conjunction in OpenAPI.
    for path in schema["paths"].values():
        for operation in path.values():
            if "Workspace" in operation.get("tags", []):
                operation["security"] = [{"BffServiceCredential": [], "ShipSenseSession": []}]
    identity_schema = IdentityContract.model_json_schema(
        ref_template="#/components/schemas/{model}"
    )
    definitions = identity_schema.pop("$defs", {})
    schema["components"]["schemas"].update(definitions)
    schema["components"]["schemas"]["IdentityContract"] = identity_schema
    return app
