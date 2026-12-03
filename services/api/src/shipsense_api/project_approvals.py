"""WebAuthn-bound decisions for one ShipSense-owned non-production binding."""

import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pymongo.asynchronous.client_session import AsyncClientSession
from shipsense_domain.approval_policy import STEP_UP_WINDOW
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from shipsense_api import project_access as a
from shipsense_api.project_access import WorkspaceConflict, WorkspaceHidden
from shipsense_api.project_runtime import CEREMONIES, PASSKEYS, PROPOSALS, ProjectWorkspace, digest

POLICY = "nonproduction-binding-v1"
UV = UserVerificationRequirement.REQUIRED


def trusted(origin: str) -> None:
    if origin != "https://localhost:3000":
        raise WorkspaceHidden()


def current_revision(p: a.ProjectRecord, service: UUID, environment: UUID) -> int:
    return next(
        (b.revision for b in p.bindings if b.service == service and b.environment == environment), 0
    )


def check(p: a.ProjectRecord, row: dict[str, Any], actor: UUID) -> tuple[UUID, UUID]:
    service, env = UUID(row["service"]), UUID(row["environment"])
    p.require(actor, "approve", service, env)
    p.require(UUID(row["proposer"]), "propose", service, env)
    p.resource(service, "service")
    if actor == UUID(row["proposer"]) or p.resource(env, "environment").production:
        raise WorkspaceHidden()
    if (
        row["expires"] <= datetime.now(UTC)
        or row["policy"] != POLICY
        or current_revision(p, service, env) != row["revision"]
        or row["digest"] != candidate_digest(row)
    ):
        raise WorkspaceConflict()
    return service, env


def candidate_digest(row: dict[str, Any]) -> str:
    fields = (
        "_id",
        "project",
        "tenant",
        "service",
        "environment",
        "proposer",
        "enabled",
        "revision",
        "policy",
        "expires",
    )
    return digest(json.dumps([str(row[k]) for k in fields], separators=(",", ":")))


async def start(
    ws: ProjectWorkspace,
    tx: AsyncClientSession,
    actor: UUID,
    handle: str,
    origin: str,
    row: dict[str, Any] | None,
) -> dict[str, Any]:
    trusted(origin)
    challenge = secrets.token_bytes(32)
    ref = str(uuid4())
    keys = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(str(k["_id"])))
        async for k in ws._db[PASSKEYS].find({"account": str(actor)}, session=tx)
    ]
    if row is None:
        options = options_to_json(
            generate_registration_options(
                rp_id="localhost",
                rp_name="ShipSense",
                user_name=str(actor),
                user_id=actor.bytes,
                challenge=challenge,
                exclude_credentials=keys,
                authenticator_selection=AuthenticatorSelectionCriteria(user_verification=UV),
            )
        )
    else:
        if not keys:
            raise WorkspaceConflict()
        options = options_to_json(
            generate_authentication_options(
                rp_id="localhost", challenge=challenge, allow_credentials=keys, user_verification=UV
            )
        )
    await ws._db[CEREMONIES].insert_one(
        {
            "_id": ref,
            "kind": "register" if row is None else "approve",
            "account": str(actor),
            "session": digest(handle),
            "origin": origin,
            "challenge": challenge,
            "proposal": row["_id"] if row else None,
            "project": row["project"] if row else None,
            "digest": row["digest"] if row else None,
            "expires": datetime.now(UTC) + timedelta(minutes=3),
        },
        session=tx,
    )
    return {"challenge": ref, "options": json.loads(options), "registration": row is None}


async def ceremony(
    ws: ProjectWorkspace,
    tx: AsyncClientSession,
    actor: UUID,
    handle: str,
    cmd: a.Enroll | a.Ceremony,
    origin: str,
) -> dict[str, Any]:
    trusted(origin)
    if isinstance(cmd, a.Enroll):
        grant = await ws._db[CEREMONIES].find_one_and_delete(
            {
                "_id": digest(cmd.token),
                "account": str(actor),
                "kind": "operatorGrant",
                "expires": {"$gt": datetime.now(UTC)},
            },
            session=tx,
        )
        if not grant:
            raise WorkspaceHidden()
        result = await start(ws, tx, actor, handle, origin, None)
        await ws.security_event(tx, actor, "passkey.enrollment.started")
        return result
    attempt = await ws._db[CEREMONIES].find_one_and_delete(
        {
            "_id": str(cmd.challenge),
            "origin": origin,
            "account": str(actor),
            "session": digest(handle),
            "expires": {"$gt": datetime.now(UTC)},
        },
        session=tx,
    )
    if not attempt or not isinstance(attempt["challenge"], bytes):
        raise WorkspaceHidden()
    try:
        response = cmd.credential.get("response")
        if not isinstance(response, dict) or not isinstance(response.get("clientDataJSON"), str):
            raise WorkspaceHidden()
        client_data = json.loads(base64url_to_bytes(response["clientDataJSON"]))
        if not isinstance(client_data, dict) or client_data.get("crossOrigin", False) is not False:
            raise WorkspaceHidden()
        if attempt["kind"] == "register":
            registration = verify_registration_response(
                credential=cmd.credential,
                expected_rp_id="localhost",
                expected_origin=origin,
                expected_challenge=bytes(attempt["challenge"]),
                require_user_verification=True,
            )
            await ws._db[PASSKEYS].insert_one(
                {
                    "_id": bytes_to_base64url(registration.credential_id),
                    "account": str(actor),
                    "public": registration.credential_public_key,
                    "count": registration.sign_count,
                },
                session=tx,
            )
            await ws.security_event(tx, actor, "passkey.enrolled")
            return {}
        project = await ws.project(tx, UUID(str(attempt["project"])), actor)
        row = await ws._db[PROPOSALS].find_one(
            {
                "_id": attempt["proposal"],
                "project": str(project.id),
                "state": "pending",
                "digest": attempt["digest"],
            },
            session=tx,
        )
        if not row:
            raise WorkspaceHidden()
        check(project, row, actor)
        await ws.active(tx, UUID(str(row["proposer"])))
        if not isinstance(cmd.credential.get("id"), str):
            raise WorkspaceHidden()
        key = await ws._db[PASSKEYS].find_one(
            {"_id": cmd.credential.get("id"), "account": str(actor)}, session=tx
        )
        if not key or not isinstance(key["public"], bytes) or not isinstance(key["count"], int):
            raise WorkspaceHidden()
        assertion = verify_authentication_response(
            credential=cmd.credential,
            expected_rp_id="localhost",
            expected_origin=origin,
            expected_challenge=bytes(attempt["challenge"]),
            credential_public_key=bytes(key["public"]),
            credential_current_sign_count=int(key["count"]),
            require_user_verification=True,
        )
        await ws._db[PASSKEYS].update_one(
            {"_id": key["_id"]}, {"$set": {"count": assertion.new_sign_count}}, session=tx
        )
    except WebAuthnException, ValueError, TypeError:
        raise WorkspaceHidden() from None
    await ws._db[PROPOSALS].update_one(
        {"_id": row["_id"]},
        {
            "$set": {
                "state": "approved",
                "approver": str(actor),
                "session": digest(handle),
                "approved": datetime.now(UTC),
            }
        },
        session=tx,
    )
    await ws.event(
        tx,
        project,
        actor,
        "proposal.approved",
        str(row["_id"]),
        service=row["service"],
        environment=row["environment"],
    )
    return {}


async def govern(
    ws: ProjectWorkspace,
    tx: AsyncClientSession,
    project: a.ProjectRecord,
    actor: UUID,
    handle: str,
    cmd: a.Propose | a.Proposals | a.ApprovalTarget,
    origin: str,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    if isinstance(cmd, a.Propose):
        project.require(actor, "propose", cmd.service, cmd.environment)
        project.resource(cmd.service, "service")
        if project.resource(cmd.environment, "environment").production:
            raise WorkspaceHidden()
        expires = (now + timedelta(minutes=15)).replace(microsecond=0)
        row: dict[str, Any] = {
            "_id": str(uuid4()),
            "project": str(project.id),
            "tenant": str(project.tenant),
            "proposer": str(actor),
            "service": str(cmd.service),
            "environment": str(cmd.environment),
            "enabled": cmd.enabled,
            "revision": current_revision(project, cmd.service, cmd.environment),
            "policy": POLICY,
            "expires": expires,
            "state": "pending",
        }
        row["digest"] = candidate_digest(row)
        await ws._db[PROPOSALS].insert_one(row, session=tx)
        for action in ("proposal.created", "policy.independentPasskeyRequired"):
            await ws.event(
                tx,
                project,
                actor,
                action,
                row["_id"],
                service=row["service"],
                environment=row["environment"],
                digest=row["digest"],
                enabled=cmd.enabled,
                policy=POLICY,
            )
        return {"proposal": row["_id"]}
    if isinstance(cmd, a.Proposals):
        rows = []
        async for item in (
            ws._db[PROPOSALS]
            .find({"project": str(project.id), "tenant": str(project.tenant)}, session=tx)
            .sort("expires", -1)
        ):
            s, e = UUID(str(item["service"])), UUID(str(item["environment"]))
            if not project.allows(actor, "inventory", s, e):
                continue
            if not isinstance(item["expires"], datetime) or (
                item["state"] == "approved" and not isinstance(item["approved"], datetime)
            ):
                raise WorkspaceConflict()
            state = item["state"]
            if state in ("pending", "approved"):
                if item["revision"] != current_revision(project, s, e):
                    state = "superseded"
                elif item["expires"] <= now or (
                    state == "approved"
                    and isinstance(item["approved"], datetime)
                    and item["approved"] + STEP_UP_WINDOW <= now
                ):
                    state = "expired"
            rows.append(
                {
                    **{
                        k: item[k]
                        for k in (
                            "_id",
                            "proposer",
                            "service",
                            "environment",
                            "enabled",
                            "expires",
                            "revision",
                        )
                    },
                    "state": state,
                    "canApprove": project.allows(actor, "approve", s, e)
                    and item["proposer"] != str(actor),
                    "canApply": item.get("approver") == str(actor)
                    and item.get("session") == digest(handle),
                }
            )
            if len(rows) == 100:
                break
        await ws.event(tx, project, actor, "proposals.read", str(uuid4()))
        return {"proposals": rows}
    if cmd.kind in ("approveStart", "apply"):
        trusted(origin)
    found = await ws._db[PROPOSALS].find_one(
        {"_id": str(cmd.proposal), "project": str(project.id), "tenant": str(project.tenant)},
        session=tx,
    )
    if not found:
        raise WorkspaceHidden()
    if cmd.kind == "apply" and found["state"] == "applied" and found.get("approver") == str(actor):
        project.require(
            actor, "approve", UUID(str(found["service"])), UUID(str(found["environment"]))
        )
        return {"state": "applied"}
    service, env = check(project, found, actor)
    await ws.active(tx, UUID(str(found["proposer"])))
    if cmd.kind == "approveStart" and found["state"] == "pending":
        result = await start(ws, tx, actor, handle, origin, found)
        await ws.event(
            tx,
            project,
            actor,
            "approval.started",
            str(cmd.proposal),
            service=str(service),
            environment=str(env),
        )
        return result
    if cmd.kind == "declineProposal" and found["state"] == "pending":
        state = "declined"
    elif (
        cmd.kind == "apply"
        and found["state"] == "approved"
        and found["approver"] == str(actor)
        and found["session"] == digest(handle)
        and isinstance(found["approved"], datetime)
        and isinstance(found["revision"], int)
        and found["approved"] + STEP_UP_WINDOW > datetime.now(UTC)
    ):
        binding = a.Binding(
            service=service,
            environment=env,
            enabled=bool(found["enabled"]),
            revision=int(found["revision"]) + 1,
        )
        bindings = tuple(
            b for b in project.bindings if (b.service, b.environment) != (service, env)
        )
        await ws.save(tx, project.model_copy(update={"bindings": (*bindings, binding)}))
        state = "applied"
    else:
        raise WorkspaceConflict()
    await ws._db[PROPOSALS].update_one(
        {"_id": found["_id"]}, {"$set": {"state": state}}, session=tx
    )
    await ws.event(
        tx,
        project,
        actor,
        "proposal." + state,
        str(cmd.proposal),
        service=str(service),
        environment=str(env),
        digest=found["digest"],
        enabled=found["enabled"],
    )
    return {"state": state}
