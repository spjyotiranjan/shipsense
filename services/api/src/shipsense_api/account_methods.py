"""Explicit session-bound reauthentication and credential changes."""

import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from bson import Int64
from pydantic import Field
from pymongo.errors import DuplicateKeyError
from shipsense_domain.models import Contract
from shipsense_domain.sessions import SessionDenied

from shipsense_api.oauth_exchange import (
    BINDINGS,
    IDENTITIES,
    MongoOAuthExchange,
    OAuthProof,
    Provider,
    email_key,
)
from shipsense_api.password_auth import (
    CHALLENGES,
    HASH_COLLECTION,
    OUTBOX,
    MongoPasswords,
    _new_password,
)
from shipsense_api.project_access import WorkspaceConflict, WorkspaceHidden
from shipsense_api.project_runtime import INTENTS, SECURITY, ProjectWorkspace, digest
from shipsense_api.session_bridge import AuthorityUnavailable
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION

Method = Literal["google", "github", "password"]


class MethodList(Contract):
    kind: Literal["methods"]


class Begin(Contract):
    kind: Literal["beginMethod"]
    target: Method
    purpose: Literal["add", "remove"]
    verify_with: Method


class Intent(Contract):
    intent: UUID


class Cancel(Intent):
    kind: Literal["cancelMethod", "confirmMethod", "sendMailbox"]


class PasswordProof(Intent):
    kind: Literal["verifyPassword", "mailboxProof"]
    password: str = Field(min_length=1, max_length=128, repr=False)
    token: str = Field(default="", max_length=43, repr=False)


MethodCommand = Annotated[MethodList | Begin | Cancel | PasswordProof, Field(discriminator="kind")]


class ProviderStart(Intent):
    kind: Literal["providerStart"]
    provider: Provider
    state: str = Field(pattern=r"^[A-Za-z0-9_-]{32,256}$")
    nonce: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{32,256}$")


class ProviderFinish(Intent):
    kind: Literal["providerFinish"]
    proof: OAuthProof


ProviderCommand = Annotated[ProviderStart | ProviderFinish, Field(discriminator="kind")]


async def methods(
    ws: ProjectWorkspace,
    handle: str,
    cmd: MethodCommand | ProviderCommand,
    exchange: MongoOAuthExchange,
    passwords: MongoPasswords | None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    session_key = digest(handle)
    evidence = None
    if isinstance(cmd, ProviderFinish):
        attempt = await ws._db[INTENTS].find_one(
            {
                "_id": str(cmd.intent),
                "session": session_key,
                "oauth_state": digest(cmd.proof.state),
                "expires": {"$gt": now},
            }
        )
        if not attempt:
            raise WorkspaceHidden()
        evidence = await exchange._provider_identity(cmd.proof, attempt.get("nonce"))
    if isinstance(cmd, PasswordProof) and cmd.kind == "verifyPassword" and passwords:
        if not await passwords._take(session_key, "method.reauth", now, 5, 300):
            raise WorkspaceHidden()
    try:
        async with ws.transaction() as tx:
            session = await ws._principal(tx, handle)
            actor = session.account_id
            account = str(actor)
            profile = await ws._db[IDENTITIES].find_one({"_id": account}, session=tx)
            if not profile:
                raise SessionDenied()
            mailbox = str(profile["email_key"])
            connected = [
                str(row["provider"])
                async for row in ws._db[BINDINGS].find({"account_id": account}, session=tx)
            ]
            if await ws._db[HASH_COLLECTION].find_one({"_id": account}, session=tx):
                connected.append("password")
            providers: tuple[Provider, ...] = ("google", "github")
            usable: list[Method] = [
                provider
                for provider in providers
                if provider in connected and exchange._configured(provider)
            ]
            if passwords is not None and "password" in connected:
                usable.append("password")
            locator = {"account": account, "session": session_key, "expires": {"$gt": now}}
            if isinstance(cmd, MethodList):
                current = await ws._db[INTENTS].find_one(locator, session=tx)
                events = (
                    await ws._db[SECURITY]
                    .find(
                        {"account": account, "action": {"$regex": "^(method|passkey)"}}, session=tx
                    )
                    .sort("at", -1)
                    .limit(30)
                    .to_list()
                )
                return {
                    "connected": connected,
                    "email": mailbox,
                    "events": events,
                    "active": {
                        k: current[k] for k in ("_id", "target", "purpose", "verify", "stage")
                    }
                    if current
                    else None,
                }
            expires = min(session.absolute_expires_at, session.idle_expires_at)
            if time.time() >= expires:
                raise SessionDenied()
            if isinstance(cmd, Begin):
                if (
                    cmd.verify_with not in usable
                    or (cmd.purpose == "add") == (cmd.target in connected)
                    or (cmd.purpose == "remove" and cmd.target == cmd.verify_with)
                ):
                    raise WorkspaceConflict()
                await ws._db[INTENTS].delete_many(
                    {"account": account, "session": session_key}, session=tx
                )
                ref = str(uuid4())
                await ws._db[INTENTS].insert_one(
                    {
                        "_id": ref,
                        **locator,
                        "expires": now + timedelta(minutes=5),
                        "target": cmd.target,
                        "purpose": cmd.purpose,
                        "verify": cmd.verify_with,
                        "stage": "reauth",
                    },
                    session=tx,
                )
                await ws.security_event(tx, actor, "method.change.started")
                return {"intent": ref}
            row = await ws._db[INTENTS].find_one({**locator, "_id": str(cmd.intent)}, session=tx)
            if not row or not isinstance(row["expires"], datetime):
                raise WorkspaceHidden()
            intent_expiry = row["expires"]
            stage = row["stage"]
            target = str(row["target"])
            expected = str(row["verify"] if stage == "reauth" else target)
            next_stage = "target" if stage == "reauth" and row["purpose"] == "add" else "confirm"
            fields: dict[str, Any] = {"stage": next_stage}
            if cmd.kind == "cancelMethod":
                await ws._db[INTENTS].delete_one({"_id": row["_id"]}, session=tx)
                await ws.security_event(tx, actor, "method.change.cancelled")
                return {}
            if isinstance(cmd, ProviderStart):
                if (
                    stage not in ("reauth", "target")
                    or cmd.provider != expected
                    or (cmd.provider == "google") != (cmd.nonce is not None)
                ):
                    raise WorkspaceHidden()
                fields = {"oauth_state": digest(cmd.state), "nonce": cmd.nonce}
            elif isinstance(cmd, ProviderFinish):
                proof = cmd.proof
                if (
                    stage not in ("reauth", "target")
                    or expected != proof.provider
                    or digest(proof.state) != row.get("oauth_state")
                ):
                    raise WorkspaceHidden()
                if evidence is None:
                    raise WorkspaceHidden()
                subject = f"{evidence.subject.provider}:{evidence.subject.subject}"
                bound = await ws._db[BINDINGS].find_one({"_id": subject}, session=tx)
                if stage == "reauth":
                    if not bound or bound["account_id"] != account:
                        raise WorkspaceHidden()
                elif bound:
                    raise WorkspaceConflict()
                else:
                    other = await ws._db[IDENTITIES].find_one(
                        {"email_key": email_key(evidence.email), "_id": {"$ne": account}},
                        session=tx,
                    )
                    if other:
                        raise WorkspaceConflict()
                    fields["subject"] = subject
                fields["oauth_state"] = None
            elif isinstance(cmd, PasswordProof):
                if passwords is None:
                    raise AuthorityUnavailable()
                if expected != "password":
                    raise WorkspaceHidden()
                if cmd.kind == "verifyPassword" and stage == "reauth":
                    credential = await ws._db[HASH_COLLECTION].find_one(
                        {"_id": account}, session=tx
                    )
                    if not credential or not await passwords._verify(
                        cmd.password, str(credential["password"])
                    ):
                        raise WorkspaceHidden()
                elif cmd.kind == "mailboxProof" and stage == "target":
                    if not await ws._db[CHALLENGES].find_one_and_update(
                        {
                            "_id": row["_id"],
                            "account_id": account,
                            "browser_hash": session_key,
                            "purpose": "link",
                            "token_hash": digest(cmd.token),
                            "consumed": False,
                            "expires_at": {"$gt": now},
                        },
                        {"$set": {"consumed": True}},
                        session=tx,
                    ):
                        raise WorkspaceHidden()
                    _new_password(cmd.password)
                    fields["password"] = await passwords._hash(cmd.password)
                else:
                    raise WorkspaceHidden()
            elif cmd.kind == "sendMailbox":
                if not passwords:
                    raise AuthorityUnavailable()
                if stage != "target" or target != "password":
                    raise WorkspaceHidden()
                if not await passwords._take(
                    mailbox, "mail", now, 3, 900, tx
                ) or not await passwords._take(
                    "global", "delivery", now, passwords._daily_budget, 86400, tx
                ):
                    raise WorkspaceConflict()
                token = secrets.token_urlsafe(32)
                await ws._db[CHALLENGES].replace_one(
                    {"_id": row["_id"]},
                    {
                        "_id": row["_id"],
                        "purpose": "link",
                        "token_hash": digest(token),
                        "browser_hash": session_key,
                        "email_key": mailbox,
                        "full_name": "",
                        "pending_password": "",
                        "account_id": account,
                        "credential_version": 0,
                        "issued_at": now,
                        "expires_at": row["expires"],
                        "consumed": False,
                    },
                    upsert=True,
                    session=tx,
                )
                await ws._db[OUTBOX].insert_one(
                    {
                        "_id": str(uuid4()),
                        "challenge": row["_id"],
                        "token_hash": digest(token),
                        "delivery": passwords._encrypt.encrypt(mailbox.encode()).decode(),
                        "proof": passwords._encrypt.encrypt(token.encode()).decode(),
                        "purpose": "link",
                        "state": "queued",
                        "queued_at": now,
                        "due_at": now,
                        "expires_at": row["expires"],
                    },
                    session=tx,
                )
                return {"state": "check_email"}
            elif cmd.kind == "confirmMethod" and stage == "confirm":
                if time.time() >= expires or datetime.now(UTC) >= intent_expiry:
                    raise SessionDenied()
                if row["purpose"] == "remove":
                    if row["verify"] not in usable or target == row["verify"] or len(connected) < 2:
                        raise WorkspaceConflict()
                    if target == "password":
                        await ws._db[HASH_COLLECTION].delete_one({"_id": account}, session=tx)
                    else:
                        await ws._db[BINDINGS].delete_one(
                            {"account_id": account, "provider": target}, session=tx
                        )
                elif target == "password":
                    await ws._db[HASH_COLLECTION].insert_one(
                        {"_id": account, "password": row["password"], "version": Int64(1)},
                        session=tx,
                    )
                else:
                    await ws._db[BINDINGS].insert_one(
                        {
                            "_id": row["subject"],
                            "account_id": account,
                            "provider": target,
                            "schema_version": 1,
                        },
                        session=tx,
                    )
                await ws._db[ACCOUNT_COLLECTION].update_one(
                    {"_id": account},
                    {"$inc": {"authentication_epoch": Int64(1), "revision": Int64(1)}},
                    session=tx,
                )
                await ws._db[INTENTS].delete_many({"account": account}, session=tx)
                await ws.security_event(tx, actor, "method." + str(row["purpose"]) + "." + target)
                return {"state": "sign_in"}
            else:
                raise WorkspaceHidden()
            changed = await ws._db[INTENTS].update_one(
                {"_id": row["_id"], "expires": {"$gt": datetime.now(UTC)}},
                {"$set": fields},
                session=tx,
            )
            if changed.matched_count != 1:
                raise WorkspaceHidden()
            if time.time() >= min(session.absolute_expires_at, session.idle_expires_at):
                raise SessionDenied()
            return {"state": "continue"}
    except DuplicateKeyError:
        raise WorkspaceConflict() from None
