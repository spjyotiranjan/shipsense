"""Project and account operations exposed only to the authenticated web backend."""

import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader, HTTPBearer
from pymongo.errors import OperationFailure
from shipsense_domain.sessions import SessionDenied

from shipsense_api.account_methods import MethodCommand, MethodList, ProviderCommand, methods
from shipsense_api.hosted_auth_runtime import HostedAuthRuntime
from shipsense_api.project_access import (
    Dashboard,
    Inventory,
    Members,
    ProjectCommand,
    Proposals,
    Timeline,
    WorkspaceConflict,
    WorkspaceHidden,
)
from shipsense_api.service_credentials import (
    InvalidServiceCredential,
    Scope,
    ServiceKey,
    verify_service_credential,
)
from shipsense_api.session_bridge import AuthorityUnavailable


def access_router(
    runtime: HostedAuthRuntime | None, keys: dict[str, ServiceKey] | None, origin: str
) -> APIRouter:
    router = APIRouter(
        prefix="/api/v1",
        tags=["Workspace"],
        dependencies=[
            Depends(HTTPBearer(auto_error=False, scheme_name="BffServiceCredential")),
            Depends(
                APIKeyHeader(
                    name="X-ShipSense-Session",
                    auto_error=False,
                    scheme_name="ShipSenseSession",
                    description="Opaque canonical session handle. The browser never sees this value.",
                )
            ),
        ],
        responses={
            401: {"description": "Sign in again."},
            404: {"description": "Action or resource unavailable."},
            409: {"description": "The command conflicts with the current state."},
            503: {"description": "Storage or verification unavailable."},
        },
    )

    async def call(
        request: Request, scope: Scope, execute: Callable[[str], Awaitable[dict[str, Any]]]
    ) -> dict[str, Any] | JSONResponse:
        try:
            auth = request.headers.getlist("authorization")
            sessions = request.headers.getlist("x-shipsense-session")
            if (
                len(auth) != 1
                or not re.fullmatch(r"Bearer [A-Za-z0-9_.-]{1,4096}", auth[0])
                or len(sessions) != 1
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", sessions[0])
            ):
                raise InvalidServiceCredential()
            verify_service_credential(auth[0][7:], scope, keys or {}, int(time.time()), skew=0)
            return await execute(sessions[0])
        except InvalidServiceCredential, SessionDenied:
            return JSONResponse({"state": "denied"}, 401)
        except WorkspaceHidden:
            return JSONResponse({"state": "not_found"}, 404)
        except WorkspaceConflict:
            return JSONResponse({"state": "conflict"}, 409)
        except OperationFailure as exc:
            if exc.has_error_label("TransientTransactionError"):
                return JSONResponse({"state": "conflict"}, 409)
            return JSONResponse({"state": "unavailable"}, 503)
        except Exception:
            return JSONResponse({"state": "unavailable"}, 503)

    @router.post(
        "/projects/actions", summary="Manage project access, resources, approvals and history"
    )
    async def project(request: Request, body: ProjectCommand) -> Any:
        """The command kind selects the required capability. The canonical session supplies the actor."""

        async def run(handle: str) -> dict[str, Any]:
            if not runtime or not runtime.workspaces:
                raise AuthorityUnavailable()
            return await runtime.workspaces.run(handle, body, origin)

        return await call(
            request,
            "workspace:read"
            if isinstance(body, (Dashboard, Inventory, Members, Timeline, Proposals))
            else "workspace:manage",
            run,
        )

    @router.post("/tools/inventory", summary="List the current user's authorized project inventory")
    async def tool(request: Request, body: Inventory) -> Any:
        return await project(request, body)

    async def account(request: Request, body: MethodCommand | ProviderCommand) -> Any:
        async def run(handle: str) -> dict[str, Any]:
            if not runtime or not runtime.workspaces:
                raise AuthorityUnavailable()
            return await methods(
                runtime.workspaces, handle, body, runtime.exchange, runtime.passwords
            )

        return await call(
            request, "workspace:read" if isinstance(body, MethodList) else "workspace:manage", run
        )

    @router.post("/account/methods", summary="List, connect, confirm or remove a sign-in method")
    async def account_method(request: Request, body: MethodCommand) -> Any:
        return await account(request, body)

    @router.post(
        "/account/provider-proof", summary="Bind a validated provider callback to an account change"
    )
    async def provider_method(request: Request, body: ProviderCommand) -> Any:
        """BFF OAuth handler only. Uses the current browser session and a one-use method intent."""
        return await account(request, body)

    return router
