"""Atomic issuance from an independently verified, persisted one-use sign-in proof."""

import asyncio
import time
from collections.abc import Callable
from contextlib import AsyncExitStack
from secrets import token_urlsafe
from uuid import UUID, uuid4

from bson import Int64
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from shipsense_domain.sessions import (
    SessionAudit,
    SessionDenied,
    auth_correlation_id,
    handle_digest,
)

from shipsense_api.session_audit_append import MongoBoundInsert
from shipsense_api.session_bridge import AuthorityUnavailable, IssuedSession, SessionSnapshot
from shipsense_api.session_driver_policy import PinnedSessionDriverPolicy
from shipsense_api.session_storage_body import StorageBodyFailed
from shipsense_api.session_storage_codec import (
    ACCOUNT_COLLECTION,
    ISSUANCE_PROOF_COLLECTION,
    MAX_INT64,
    SESSION_COLLECTION,
    decode_account,
    encode_audit,
)
from shipsense_api.session_storage_transactions import (
    _CLEANUP_LIMIT,
    _OPERATION_LIMIT,
    _SEND_LIMIT,
    CommitOutcome,
)
from shipsense_api.telemetry import logger


class MongoSessionIssuer:
    def __init__(
        self,
        database: AsyncDatabase[dict[str, object]],
        *,
        session_id: UUID,
        audit_id: UUID,
        clock: Callable[[], int] = lambda: int(time.time()),
    ) -> None:
        self._database = database
        self._policy = PinnedSessionDriverPolicy(database, audit_id)
        self._insert_session = MongoBoundInsert(database, session_id, SESSION_COLLECTION)
        self._clock = clock

    async def issue(self, proof_id: UUID, correlation_id: str) -> IssuedSession:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _OPERATION_LIMIT
        request_id = auth_correlation_id(correlation_id)
        stage = "open_transaction"
        try:
            async with AsyncExitStack() as cleanup, asyncio.timeout_at(deadline):
                tx = await cleanup.enter_async_context(
                    self._policy.open(deadline=deadline, cleanup_limit=_CLEANUP_LIMIT)
                )
                stage = "consume_proof"
                now = self._clock()
                proof = await self._database[ISSUANCE_PROOF_COLLECTION].find_one_and_update(
                    {
                        "_id": str(proof_id),
                        "schema_version": 1,
                        "consumed_at": {"$type": "null"},
                        "expires_at": {"$type": "long", "$gt": Int64(now)},
                        "created_at": {"$type": "long", "$lte": Int64(now)},
                    },
                    {"$set": {"consumed_at": Int64(now)}},
                    return_document=ReturnDocument.BEFORE,
                    session=tx,
                )
                if proof is None:
                    raise SessionDenied()
                if (
                    set(proof)
                    != {
                        "_id",
                        "schema_version",
                        "consumed_at",
                        "expires_at",
                        "account_id",
                        "authentication_epoch",
                        "created_at",
                    }
                    or proof["_id"] != str(proof_id)
                    or proof["consumed_at"] is not None
                    or type(proof["schema_version"]) is not int
                    or proof["schema_version"] != 1
                ):
                    raise StorageBodyFailed()
                raw_account_id = proof["account_id"]
                epoch = proof["authentication_epoch"]
                expires = proof["expires_at"]
                created = proof["created_at"]
                if (
                    not isinstance(raw_account_id, str)
                    or type(epoch) is not Int64
                    or type(expires) is not Int64
                    or type(created) is not Int64
                    or not 0 <= created <= now < expires <= min(MAX_INT64, created + 300)
                ):
                    raise StorageBodyFailed()
                account_id = UUID(raw_account_id)
                if str(account_id) != raw_account_id:
                    raise StorageBodyFailed()
                stage = "resolve_account"
                row = await self._database[ACCOUNT_COLLECTION].find_one_and_update(
                    {"_id": str(account_id)},
                    {"$inc": {"fence": Int64(1)}},
                    return_document=ReturnDocument.BEFORE,
                    session=tx,
                )
                if row is None:
                    raise SessionDenied()
                if row.get("fence") == MAX_INT64:
                    raise StorageBodyFailed()
                account = decode_account(row, account_id)
                now = self._clock()
                if (
                    account.status != "active"
                    or account.authentication_epoch != epoch
                    or now >= expires
                ):
                    raise SessionDenied()
                handle = token_urlsafe(32)
                snapshot = SessionSnapshot(
                    createdAt=now,
                    lastActivityAt=now,
                    absoluteExpiresAt=now + 900,
                    idleExpiresAt=now + 600,
                )
                stage = "insert_session"
                if not await self._insert_session(
                    tx,
                    {
                        "_id": handle_digest(handle),
                        "schema_version": 1,
                        "fence": Int64(1),
                        "account_id": str(account_id),
                        "authentication_epoch": Int64(account.authentication_epoch),
                        "revision": Int64(1),
                        "created_at": Int64(now),
                        "last_activity_at": Int64(now),
                        "absolute_expires_at": Int64(snapshot.absoluteExpiresAt),
                        "idle_expires_at": Int64(snapshot.idleExpiresAt),
                        "revoked_at": None,
                    },
                ):
                    raise StorageBodyFailed()
                receipt = SessionAudit(
                    event_id=uuid4(),
                    action="session.issue",
                    outcome="issued",
                    recorded_at=now,
                    correlation_id=request_id,
                )
                stage = "append_audit"
                if not await self._policy.append_receipt(tx, encode_audit(receipt)):
                    raise StorageBodyFailed()
                if self._clock() >= expires:
                    raise SessionDenied()
                stage = "commit"
                if (
                    await self._policy.commit(tx, deadline=deadline, send_limit=_SEND_LIMIT)
                    is not CommitOutcome.CONFIRMED_COMMIT
                ):
                    raise StorageBodyFailed()
            if loop.time() >= deadline:
                raise StorageBodyFailed()
            release_at = self._clock()
            if release_at >= expires:
                raise SessionDenied()
            snapshot.check(release_at)
            return IssuedSession(handle=handle, snapshot=snapshot)
        except SessionDenied:
            logger.getChild("auth").info(
                "event=session.issue outcome=denied stage=%s request_id=%s", stage, request_id
            )
            raise
        except Exception as exc:
            logger.getChild("auth").error(
                "event=session.issue outcome=failed stage=%s request_id=%s reason=%s",
                stage,
                request_id,
                type(exc).__name__,
            )
            raise AuthorityUnavailable() from None
