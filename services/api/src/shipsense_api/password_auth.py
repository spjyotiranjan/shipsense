"""Canonical password registration, proof verification, recovery and mail outbox."""

import asyncio
import hashlib
import hmac
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from secrets import token_bytes, token_urlsafe
from typing import Literal
from uuid import UUID, uuid4

from bson import Int64
from cryptography.exceptions import InvalidKey
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError
from shipsense_domain.sessions import SessionDenied

from shipsense_api.azure_email import AzureEmail
from shipsense_api.oauth_exchange import IDENTITIES, email_key
from shipsense_api.session_bridge import AuthorityUnavailable
from shipsense_api.session_driver_policy import PinnedSessionDriverPolicy
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION, ISSUANCE_PROOF_COLLECTION
from shipsense_api.session_storage_transactions import CommitOutcome

HASH_COLLECTION = "auth_passwords"
CHALLENGES = "auth_email_challenges"
OUTBOX = "auth_email_outbox"
LIMITS = "auth_password_limits"
RECEIPTS = "auth_password_audit"

Purpose = Literal["register", "reset"]
_PROOF_PATTERN = r"^[A-Za-z0-9_-]{43}$"


class PrivateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BeginPasswordFlow(PrivateInput):
    purpose: Purpose
    email: str = Field(min_length=3, max_length=320)
    fullName: str = Field(default="", max_length=120)
    password: str = Field(default="", max_length=128, repr=False)
    browser: str = Field(pattern=_PROOF_PATTERN, repr=False)


class ConfirmPasswordFlow(PrivateInput):
    purpose: Purpose
    token: str = Field(pattern=_PROOF_PATTERN, repr=False)
    password: str = Field(min_length=15, max_length=128, repr=False)
    browser: str = Field(pattern=_PROOF_PATTERN, repr=False)


class PasswordSignIn(PrivateInput):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128, repr=False)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _hash_password(value: str) -> str:
    return Argon2id(
        salt=token_bytes(16), length=32, iterations=2, lanes=1, memory_cost=19456
    ).derive_phc_encoded(value.encode())


def _valid_password(value: str, encoded: str) -> bool:
    # Bound parameters before allocating memory even for a malformed stored row.
    if not encoded.startswith("$argon2id$v=19$m=19456,t=2,p=1$"):
        return False
    try:
        Argon2id.verify_phc_encoded(value.encode(), encoded)
    except InvalidKey, ValueError:
        return False
    return True


def _new_password(value: str) -> None:
    if not 15 <= len(value) <= 128 or len(value.encode()) > 512:
        raise SessionDenied()
    if value.casefold() in {"passwordpassword", "password123456789", "123456789012345"}:
        raise SessionDenied()


class MongoPasswords:
    def __init__(
        self,
        database: AsyncDatabase[dict[str, object]],
        audit_uuid: UUID,
        mail: AzureEmail,
        key: bytes,
        origin: str,
        daily_budget: int,
    ) -> None:
        self._db = database
        self._policy = PinnedSessionDriverPolicy(database, audit_uuid)
        self._encrypt = Fernet(key)
        self._limiter = hashlib.sha256(key + b"password-limits-v1").digest()
        self._hashing = asyncio.Semaphore(4)
        self._dummy = _hash_password(token_urlsafe(32))
        self._mail = mail
        self._origin = origin
        self._daily_budget = daily_budget

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncClientSession]:
        deadline = asyncio.get_running_loop().time() + 2
        async with (
            asyncio.timeout_at(deadline),
            self._policy.open(deadline=deadline, cleanup_limit=0.25) as tx,
        ):
            yield tx
            result = await self._policy.commit(tx, deadline=deadline, send_limit=0.5)
            if result is not CommitOutcome.CONFIRMED_COMMIT:
                raise AuthorityUnavailable()
        if asyncio.get_running_loop().time() >= deadline:
            raise AuthorityUnavailable()

    async def _hash(self, value: str) -> str:
        async with asyncio.timeout(5), self._hashing:
            return await asyncio.to_thread(_hash_password, value)

    async def _verify(self, value: str, encoded: str) -> bool:
        async with asyncio.timeout(5), self._hashing:
            return await asyncio.to_thread(_valid_password, value, encoded)

    async def _take(
        self,
        key: str,
        action: str,
        now: datetime,
        limit: int,
        interval: int,
        tx: AsyncClientSession | None = None,
    ) -> bool:
        bucket = int(now.timestamp()) // interval
        rate_id = hmac.new(self._limiter, f"{action}:{bucket}:{key}".encode(), "sha256").hexdigest()
        record = await self._db[LIMITS].find_one_and_update(
            {"_id": rate_id},
            {
                "$setOnInsert": {"expires_at": now + timedelta(seconds=2 * interval)},
                "$inc": {"count": 1},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
            session=tx,
        )
        return record is not None and isinstance(record["count"], int) and record["count"] <= limit

    async def _audit(self, tx: AsyncClientSession, action: str, correlation: str) -> None:
        await self._db[RECEIPTS].insert_one(
            {
                "_id": str(uuid4()),
                "action": action,
                "at": datetime.now(UTC),
                "correlation_id": correlation,
            },
            session=tx,
        )

    async def begin(self, body: BeginPasswordFlow, correlation: str) -> None:
        key = email_key(body.email)
        name = body.fullName.strip()
        if body.purpose == "register":
            _new_password(body.password)
            if not name or not name.isprintable():
                raise SessionDenied()
        elif body.password or name:
            raise SessionDenied()
        now = datetime.now(UTC)
        token = token_urlsafe(32)
        token_hash = digest(token)
        pending_id = self._challenge_id(body.purpose, key)
        browser = digest(body.browser)
        new_hash = await self._hash(body.password) if body.purpose == "register" else ""
        async with self._transaction() as tx:
            if not await self._take(key, "mail", now, 3, 900, tx):
                return
            previous = await self._db[CHALLENGES].find_one(
                {"_id": pending_id, "issued_at": {"$gt": now - timedelta(seconds=60)}}, session=tx
            )
            if previous is not None:
                return
            identity = await self._db[IDENTITIES].find_one({"email_key": key}, session=tx)
            target: str | None = None
            credential = None
            if body.purpose == "register" and identity is not None:
                return
            if body.purpose == "reset":
                target = str(identity["_id"]) if identity else None
                if target is not None:
                    credential = await self._db[HASH_COLLECTION].find_one(
                        {"_id": target}, session=tx
                    )
                if credential is None:
                    return
            if not await self._take("global", "delivery", now, self._daily_budget, 86400, tx):
                return
            expiry = now + timedelta(minutes=30 if body.purpose == "register" else 15)
            await self._db[CHALLENGES].replace_one(
                {"_id": pending_id},
                {
                    "_id": pending_id,
                    "purpose": body.purpose,
                    "token_hash": token_hash,
                    "browser_hash": browser,
                    "email_key": key,
                    "full_name": name,
                    "pending_password": new_hash,
                    "account_id": target,
                    "credential_version": credential["version"] if credential else 0,
                    "issued_at": now,
                    "expires_at": expiry,
                    "consumed": False,
                },
                upsert=True,
                session=tx,
            )
            operation = str(uuid4())
            await self._db[OUTBOX].insert_one(
                {
                    "_id": operation,
                    "challenge": pending_id,
                    "token_hash": token_hash,
                    "delivery": self._encrypt.encrypt(body.email.strip().encode()).decode("ascii"),
                    "proof": self._encrypt.encrypt(token.encode()).decode("ascii"),
                    "purpose": body.purpose,
                    "state": "queued",
                    "queued_at": now,
                    "due_at": now,
                    "expires_at": expiry,
                },
                session=tx,
            )
            await self._audit(tx, f"password.{body.purpose}.started", correlation)

    def _challenge_id(self, purpose: Purpose, key: str) -> str:
        return hmac.new(self._limiter, f"{purpose}:{key}".encode(), "sha256").hexdigest()

    async def confirm(self, body: ConfirmPasswordFlow, correlation: str) -> None:
        _new_password(body.password)
        locator = {
            "purpose": body.purpose,
            "token_hash": digest(body.token),
            "browser_hash": digest(body.browser),
            "consumed": False,
            "expires_at": {"$gt": datetime.now(UTC)},
        }
        existing = await self._db[CHALLENGES].find_one(locator)
        if existing is None:
            raise SessionDenied()
        if body.purpose == "register":
            encoded = str(existing["pending_password"])
            if not await self._verify(body.password, encoded):
                raise SessionDenied()
        else:
            encoded = await self._hash(body.password)
        try:
            async with self._transaction() as tx:
                locator["expires_at"] = {"$gt": datetime.now(UTC)}
                proof = await self._db[CHALLENGES].find_one_and_update(
                    locator,
                    {"$set": {"consumed": True, "pending_password": ""}},
                    return_document=ReturnDocument.BEFORE,
                    session=tx,
                )
                if proof is None:
                    raise SessionDenied()
                if body.purpose == "register":
                    account = str(uuid4())
                    await self._db[ACCOUNT_COLLECTION].insert_one(
                        {
                            "_id": account,
                            "schema_version": 1,
                            "fence": Int64(1),
                            "revision": Int64(1),
                            "authentication_epoch": Int64(1),
                            "status": "active",
                        },
                        session=tx,
                    )
                    await self._db[IDENTITIES].insert_one(
                        {
                            "_id": account,
                            "schema_version": 1,
                            "email_key": proof["email_key"],
                            "full_name": proof["full_name"],
                        },
                        session=tx,
                    )
                    await self._db[HASH_COLLECTION].insert_one(
                        {"_id": account, "password": encoded, "version": Int64(1)}, session=tx
                    )
                else:
                    account = str(proof["account_id"])
                    credential = await self._db[HASH_COLLECTION].update_one(
                        {"_id": account, "version": proof["credential_version"]},
                        {"$set": {"password": encoded}, "$inc": {"version": Int64(1)}},
                        session=tx,
                    )
                    state = await self._db[ACCOUNT_COLLECTION].update_one(
                        {"_id": account, "status": "active"},
                        {
                            "$inc": {
                                "fence": Int64(1),
                                "revision": Int64(1),
                                "authentication_epoch": Int64(1),
                            }
                        },
                        session=tx,
                    )
                    if credential.modified_count != 1 or state.modified_count != 1:
                        raise SessionDenied()
                await self._audit(tx, f"password.{body.purpose}.confirmed", correlation)
        except DuplicateKeyError:
            raise SessionDenied() from None

    async def authenticate(self, body: PasswordSignIn, correlation: str) -> UUID:
        key = email_key(body.email)
        if not await self._take(key, "password", datetime.now(UTC), 5, 900):
            raise SessionDenied()
        identity = await self._db[IDENTITIES].find_one({"email_key": key})
        account = str(identity["_id"]) if identity else ""
        credential = await self._db[HASH_COLLECTION].find_one({"_id": account}) if account else None
        encoded = str(credential["password"]) if credential else self._dummy
        if not await self._verify(body.password, encoded) or credential is None:
            raise SessionDenied()
        proof_id = uuid4()
        async with self._transaction() as tx:
            current = await self._db[HASH_COLLECTION].find_one(
                {"_id": account, "version": credential["version"], "password": encoded}, session=tx
            )
            active = await self._db[ACCOUNT_COLLECTION].find_one_and_update(
                {"_id": account, "status": "active"},
                {"$inc": {"fence": Int64(1)}},
                return_document=ReturnDocument.BEFORE,
                session=tx,
            )
            if (
                current is None
                or active is None
                or type(active["authentication_epoch"]) is not Int64
            ):
                raise SessionDenied()
            now = int(time.time())
            await self._db[ISSUANCE_PROOF_COLLECTION].insert_one(
                {
                    "_id": str(proof_id),
                    "schema_version": 1,
                    "account_id": account,
                    "authentication_epoch": active["authentication_epoch"],
                    "created_at": Int64(now),
                    "expires_at": Int64(now + 60),
                    "consumed_at": None,
                },
                session=tx,
            )
            await self._audit(tx, "password.verified", correlation)
        return proof_id

    async def deliver_next(self) -> None:
        now = datetime.now(UTC)
        item = await self._db[OUTBOX].find_one_and_update(
            {"state": "queued", "expires_at": {"$gt": now}, "due_at": {"$lte": now}},
            {"$set": {"state": "sending", "due_at": now + timedelta(seconds=15)}},
            sort=[("queued_at", 1)],
            return_document=ReturnDocument.BEFORE,
        )
        if item is None:
            return
        operation = UUID(str(item["_id"]))
        active = await self._db[CHALLENGES].find_one(
            {
                "_id": item["challenge"],
                "token_hash": item["token_hash"],
                "consumed": False,
                "expires_at": {"$gt": datetime.now(UTC)},
            }
        )
        outcome = "expired"
        if active is not None:
            try:
                token = self._encrypt.decrypt(str(item["proof"]).encode()).decode("ascii")
                address = self._encrypt.decrypt(str(item["delivery"]).encode()).decode()
            except InvalidToken, UnicodeError:
                outcome = "rejected"
            else:
                purpose = str(item["purpose"])
                link = f"{self._origin}/sign-in?flow={purpose}#proof={token}"
                if purpose == "link":
                    link = f"{self._origin}/account#proof={token}"
                sent = await self._mail.submit(
                    attempt_id=operation,
                    recipient=address,
                    subject="Verify your ShipSense email"
                    if purpose in ("register", "link")
                    else "Reset your ShipSense password",
                    body=f"Continue in the browser where you made the request.\n\n{link}",
                )
                outcome = sent.outcome
        await self._db[OUTBOX].update_one(
            {"_id": str(operation), "state": "sending"},
            {
                "$set": {
                    "state": outcome,
                    "proof": None,
                    "delivery": None,
                    "due_at": now + timedelta(seconds=20),
                }
            },
        )

    async def reconcile_next(self) -> None:
        now = datetime.now(UTC)
        item = await self._db[OUTBOX].find_one_and_update(
            {
                "state": {"$in": ["sending", "unknown"]},
                "due_at": {"$lte": now},
                "expires_at": {"$gt": now},
            },
            {"$set": {"due_at": now + timedelta(seconds=20), "proof": None, "delivery": None}},
            return_document=ReturnDocument.BEFORE,
        )
        if item is None:
            return
        operation = UUID(str(item["_id"]))
        result = await self._mail.operation(operation)
        if result != "unknown":
            await self._db[OUTBOX].update_one(
                {"_id": str(operation), "state": {"$in": ["sending", "unknown"]}},
                {"$set": {"state": result}},
            )

    async def run_outbox(self) -> None:
        while True:
            try:
                await self.deliver_next()
                await self.reconcile_next()
            except PyMongoError, TimeoutError, ValueError:
                pass
            await asyncio.sleep(2)
