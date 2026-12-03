"""Bounded worker inventory jobs and signed GitHub delivery receipts."""

import hashlib
import hmac
import json
import os
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pymongo.asynchronous.client_session import AsyncClientSession
from shipsense_domain.models import Contract
from shipsense_domain.sessions import SessionDenied

from shipsense_api.project_access import ProjectRecord, WorkspaceHidden
from shipsense_api.project_runtime import ProjectWorkspace

JOBS = "access_worker_jobs"
DELIVERIES = "access_github_deliveries"


async def delegate(
    ws: ProjectWorkspace,
    tx: AsyncClientSession,
    p: ProjectRecord,
    actor: UUID,
    worker: UUID,
    session_key: str,
) -> dict[str, Any]:
    p.require(actor, "manage")
    p.resource(worker, "serviceAccount")
    job = str(uuid4())
    await ws._db[JOBS].insert_one(
        {
            "_id": job,
            "tenant": str(p.tenant),
            "project": str(p.id),
            "worker": str(worker),
            "actor": str(actor),
            "session": session_key,
            "used": False,
            "expires": datetime.now(UTC) + timedelta(minutes=2),
        },
        session=tx,
    )
    await ws.event(tx, p, actor, "worker.delegated", job, worker=str(worker))
    return {"job": job}


class Count(Contract):
    job: UUID


def reference_router(ws: ProjectWorkspace | None) -> APIRouter:
    router = APIRouter(tags=["Scoped integrations"])

    def denied() -> JSONResponse:
        return JSONResponse({"state": "denied"}, 401)

    @router.post("/internal/v1/worker/inventory", summary="Run one delegated inventory count")
    async def count(request: Request, body: Count) -> Any:
        secret = os.environ.get("SHIPSENSE_WORKER_SIGNING_KEY", "")
        if not ws or len(secret) < 43:
            return JSONResponse({"state": "unavailable"}, 503)
        values = request.headers.getlist("authorization")
        if len(values) != 1 or not re.fullmatch(r"Bearer [A-Za-z0-9_.-]{1,2048}", values[0]):
            return denied()
        try:
            claims = jwt.decode(
                values[0][7:],
                secret,
                algorithms=["HS256"],
                issuer="shipsense-reference-worker",
                audience="shipsense-worker",
                options={"require": ["exp", "iat", "sub", "job"], "strict_aud": True},
            )
            if (
                claims["sub"] != os.environ.get("SHIPSENSE_WORKER_ID")
                or claims["job"] != str(body.job)
                or type(claims["iat"]) is not int
                or type(claims["exp"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= 60
            ):
                return denied()
            async with ws.transaction() as tx:
                job = await ws._db[JOBS].find_one(
                    {
                        "_id": str(body.job),
                        "worker": claims["sub"],
                        "used": False,
                        "expires": {"$gt": datetime.now(UTC)},
                    },
                    session=tx,
                )
                if not job:
                    raise WorkspaceHidden()
                from shipsense_domain.sessions import resolve_session

                from shipsense_api.session_storage_body import MongoSessionBody

                fenced = MongoSessionBody(ws._db, tx)
                session = await fenced.session(str(job["session"]))
                account = await fenced.account(session.account_id) if session else None
                live = resolve_session(session, account, int(time.time()))
                actor = live.account_id
                if str(actor) != job["actor"]:
                    raise WorkspaceHidden()
                p = await ws.project(tx, UUID(str(job["project"])), actor)
                p.require(actor, "manage")
                if str(p.tenant) != job["tenant"]:
                    raise WorkspaceHidden()
                p.resource(UUID(claims["sub"]), "serviceAccount")
                result = len(p.inventory(actor))
                await ws.event(tx, p, UUID(claims["sub"]), "worker.inventory", str(body.job))
                await ws._db[JOBS].update_one(
                    {"_id": str(body.job)}, {"$set": {"used": True}}, session=tx
                )
                expiry = min(claims["exp"], live.absolute_expires_at, live.idle_expires_at)
                if time.time() >= expiry:
                    raise WorkspaceHidden()
            return {"count": result} if time.time() < expiry else denied()
        except jwt.InvalidTokenError, KeyError, ValueError, WorkspaceHidden, SessionDenied:
            return denied()

    @router.post("/callbacks/github", summary="Verify a GitHub delivery for the configured project")
    async def callback(request: Request) -> Any:
        secret = os.environ.get("SHIPSENSE_GITHUB_WEBHOOK_SECRET", "")
        repo = os.environ.get("SHIPSENSE_GITHUB_WEBHOOK_REPOSITORY_ID", "")
        project = os.environ.get("SHIPSENSE_GITHUB_WEBHOOK_PROJECT_ID", "")
        if not ws or len(secret) < 32 or not repo.isdecimal() or not project:
            return JSONResponse({"state": "unavailable"}, 503)
        try:
            signatures = request.headers.getlist("x-hub-signature-256")
            ids = request.headers.getlist("x-github-delivery")
            if (
                len(ids) != 1
                or len(signatures) != 1
                or not re.fullmatch("sha256=[a-f0-9]{64}", signatures[0])
            ):
                return denied()
            delivery = str(UUID(ids[0]))
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 262144:
                    return JSONResponse({"state": "too_large"}, 413)
                raw.extend(chunk)
            expected = "sha256=" + hmac.new(secret.encode(), raw, "sha256").hexdigest()
            if not hmac.compare_digest(signatures[0], expected):
                return denied()
            payload = json.loads(raw)
            repository = payload["repository"]["id"]
            if type(repository) is not int or str(repository) != repo:
                return denied()
            fingerprint = hashlib.sha256(raw).hexdigest()
            async with ws.transaction() as tx:
                p = await ws.project(tx, UUID(project))
                key = project + ":" + delivery
                previous = await ws._db[DELIVERIES].find_one({"_id": key}, session=tx)
                if previous and previous["digest"] != fingerprint:
                    return denied()
                if not previous:
                    duplicate = await ws._db[DELIVERIES].find_one(
                        {"project": project, "digest": fingerprint}, session=tx
                    )
                    if not duplicate:
                        await ws._db[DELIVERIES].insert_one(
                            {
                                "_id": key,
                                "project": project,
                                "tenant": str(p.tenant),
                                "repository": repo,
                                "digest": fingerprint,
                            },
                            session=tx,
                        )
                        await ws.event(
                            tx, p, p.id, "github.delivery.verified", delivery, repository=repo
                        )
            return {"accepted": True}
        except KeyError, ValueError, TypeError, WorkspaceHidden:
            return denied()

    return router
