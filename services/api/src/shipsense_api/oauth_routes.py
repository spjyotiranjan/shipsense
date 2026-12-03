"""Signed browser-service boundary for the canonical OAuth exchange."""

import re
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from shipsense_domain.sessions import SessionDenied

from shipsense_api.oauth_exchange import (
    AuthenticationProof,
    MongoOAuthExchange,
    OAuthProof,
    OAuthStart,
    OAuthStarted,
)
from shipsense_api.password_auth import (
    BeginPasswordFlow,
    ConfirmPasswordFlow,
    MongoPasswords,
    PasswordSignIn,
)
from shipsense_api.service_credentials import (
    InvalidServiceCredential,
    Scope,
    ServiceKey,
    verify_service_credential,
)
from shipsense_api.session_bridge import AUTH_ROUTE_PREFIX, BridgeFailure
from shipsense_api.telemetry import logger


def oauth_router(
    exchange: MongoOAuthExchange | None,
    keys: dict[str, ServiceKey] | None,
    passwords: MongoPasswords | None,
) -> APIRouter:
    router = APIRouter(
        prefix=AUTH_ROUTE_PREFIX,
        tags=["Authentication"],
        dependencies=[Depends(HTTPBearer(auto_error=False, scheme_name="BffServiceCredential"))],
    )
    registry = dict(keys or {})
    responses: dict[int | str, dict[str, object]] = {
        401: {"model": BridgeFailure},
        503: {"model": BridgeFailure},
    }

    def authenticate(request: Request, scope: Scope) -> None:
        values = request.headers.getlist("authorization")
        if len(values) != 1 or not re.fullmatch(r"Bearer [A-Za-z0-9_.-]{1,4096}", values[0]):
            raise InvalidServiceCredential()
        verify_service_credential(values[0][7:], scope, registry, int(time.time()), skew=0)

    def failure(request: Request, status: int, reason: str = "runtime_unavailable") -> JSONResponse:
        route = getattr(request.scope.get("route"), "path", "<unmatched>")
        log = logger.getChild("auth")
        record = log.warning if status == 401 else log.error
        record(
            "event=auth.request outcome=failed request_id=%s route=%s reason=%s",
            request.state.request_id,
            route,
            reason,
        )
        return JSONResponse(
            BridgeFailure(
                state="denied" if status == 401 else "unavailable",
                requestId=request.state.request_id,
            ).model_dump(),
            status_code=status,
        )

    @router.post("/oauth/start", response_model=OAuthStarted, responses=responses)
    async def start(request: Request, body: OAuthStart) -> object:
        """Requires oauth:start. Creates a one-use provider exchange for the web backend."""
        try:
            authenticate(request, "oauth:start")
            if exchange is None:
                return failure(request, 503)
            await exchange.start(body)
            return OAuthStarted()
        except (InvalidServiceCredential, SessionDenied) as exc:
            return failure(request, 401, type(exc).__name__)
        except Exception as exc:
            return failure(request, 503, type(exc).__name__)

    @router.post("/oauth/verify", response_model=AuthenticationProof, responses=responses)
    async def verify(request: Request, body: OAuthProof) -> object:
        """Requires oauth:verify. Validates provider evidence and produces an issuance proof."""
        try:
            authenticate(request, "oauth:verify")
            if exchange is None:
                return failure(request, 503)
            return AuthenticationProof(
                proofId=await exchange.verify(body, request.state.request_id)
            )
        except (InvalidServiceCredential, SessionDenied) as exc:
            return failure(request, 401, type(exc).__name__)
        except Exception as exc:
            return failure(request, 503, type(exc).__name__)

    @router.post(
        "/password/start", status_code=202, response_model=OAuthStarted, responses=responses
    )
    async def start_password(request: Request, body: BeginPasswordFlow) -> object:
        """Requires password:start. Accepts a browser-bound registration or recovery challenge and can queue email."""
        try:
            authenticate(request, "password:start")
            if passwords is None:
                return failure(request, 503)
            await passwords.begin(body, request.state.request_id)
            return OAuthStarted()
        except (InvalidServiceCredential, SessionDenied) as exc:
            return failure(request, 401, type(exc).__name__)
        except Exception as exc:
            return failure(request, 503, type(exc).__name__)

    @router.post("/password/confirm", response_model=OAuthStarted, responses=responses)
    async def confirm_password(request: Request, body: ConfirmPasswordFlow) -> object:
        """Requires password:confirm. Consumes a one-use registration or recovery proof from the bound browser."""
        try:
            authenticate(request, "password:confirm")
            if passwords is None:
                return failure(request, 503)
            await passwords.confirm(body, request.state.request_id)
            return OAuthStarted()
        except (InvalidServiceCredential, SessionDenied) as exc:
            return failure(request, 401, type(exc).__name__)
        except Exception as exc:
            return failure(request, 503, type(exc).__name__)

    @router.post("/password/verify", response_model=AuthenticationProof, responses=responses)
    async def verify_password(request: Request, body: PasswordSignIn) -> object:
        """Requires password:verify. Verifies email and password and produces an issuance proof."""
        try:
            authenticate(request, "password:verify")
            if passwords is None:
                return failure(request, 503)
            return AuthenticationProof(
                proofId=await passwords.authenticate(body, request.state.request_id)
            )
        except (InvalidServiceCredential, SessionDenied) as exc:
            return failure(request, 401, type(exc).__name__)
        except Exception as exc:
            return failure(request, 503, type(exc).__name__)

    return router
