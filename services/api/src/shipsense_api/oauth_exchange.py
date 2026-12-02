"""Server-owned provider sign-in transactions and canonical account resolution."""

import asyncio
import base64
import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import httpx
from bson import Int64
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey, RSAPublicNumbers
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError
from shipsense_domain.provider_mailbox import ProviderMailbox
from shipsense_domain.sessions import SessionDenied

from shipsense_api.github_identity import verify_github_access_token
from shipsense_api.google_identity import verify_google_id_token
from shipsense_api.service_credentials import unique_object
from shipsense_api.session_bridge import AuthorityUnavailable
from shipsense_api.session_driver_policy import PinnedSessionDriverPolicy
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION, ISSUANCE_PROOF_COLLECTION
from shipsense_api.session_storage_transactions import CommitOutcome

OAUTH_ATTEMPTS = "auth_oauth_attempts"
IDENTITIES = "auth_identity_profiles"
BINDINGS = "auth_provider_bindings"
JOURNEY_AUDIT = "auth_journey_audit"
Provider = Literal["google", "github"]
_MARKER = r"^[A-Za-z0-9_-]{32,256}$"


class OAuthStart(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    provider: Provider
    state: str = Field(pattern=_MARKER)
    nonce: str | None = Field(default=None, pattern=_MARKER)


class OAuthProof(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    provider: Provider
    state: str = Field(pattern=_MARKER)
    token: str = Field(min_length=1, max_length=8192, repr=False)


class OAuthStarted(BaseModel):
    accepted: Literal[True] = True


class AuthenticationProof(BaseModel):
    proofId: UUID


def email_key(value: str) -> str:
    local, separator, domain = value.strip().partition("@")
    if (
        separator != "@"
        or not local
        or len(local.encode()) > 64
        or not domain
        or any(not ch.isprintable() or ch.isspace() for ch in value.strip())
    ):
        raise SessionDenied()
    try:
        suffix = domain.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise SessionDenied() from None
    labels = suffix.split(".")
    if len(labels) < 2 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels
    ):
        raise SessionDenied()
    key = local.casefold() + "@" + suffix
    if len(key.encode()) > 254:
        raise SessionDenied()
    return key


async def _json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    auth: tuple[str, str] | None = None,
    payload: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> object:
    async with client.stream(method, url, auth=auth, json=payload, headers=headers) as response:
        if response.status_code != 200 or response.headers.get("Content-Encoding", "identity") != (
            "identity"
        ):
            raise SessionDenied()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > 32_768:
                raise SessionDenied()
            body.extend(chunk)
    return json.loads(body, object_pairs_hook=unique_object)


def _rsa_value(value: str) -> int:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,1024}", value):
        raise SessionDenied()
    return int.from_bytes(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))


class GoogleKeys:
    """Bound provider traffic with a short cache and serialized refresh."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._keys: dict[str, RSAPublicKey] = {}
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def current(self) -> dict[str, RSAPublicKey]:
        async with self._lock:
            now = time.monotonic()
            if now < self._expires:
                return self._keys
            payload = await _json(self._client, "GET", "https://www.googleapis.com/oauth2/v3/certs")
            if not isinstance(payload, dict):
                raise SessionDenied()
            keys = payload.get("keys")
            if not isinstance(keys, list) or not 1 <= len(keys) <= 8:
                raise SessionDenied()
            trusted: dict[str, RSAPublicKey] = {}
            for row in keys:
                if not isinstance(row, dict):
                    raise SessionDenied()
                kid = row.get("kid")
                if (
                    row.get("kty") != "RSA"
                    or row.get("alg") != "RS256"
                    or row.get("use") != "sig"
                    or not isinstance(kid, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kid)
                    or kid in trusted
                    or not isinstance(row.get("n"), str)
                    or not isinstance(row.get("e"), str)
                ):
                    raise SessionDenied()
                key = RSAPublicNumbers(_rsa_value(row["e"]), _rsa_value(row["n"])).public_key()
                if key.key_size < 2048:
                    raise SessionDenied()
                trusted[kid] = key
            self._keys, self._expires = trusted, now + 60
            return trusted


@dataclass(frozen=True)
class OAuthClients:
    google_id: str
    github_id: str
    github_secret: str


class MongoOAuthExchange:
    def __init__(
        self,
        database: AsyncDatabase[dict[str, object]],
        audit_uuid: UUID,
        client: httpx.AsyncClient,
        providers: OAuthClients,
    ) -> None:
        self._db = database
        self._policy = PinnedSessionDriverPolicy(database, audit_uuid)
        self._client = client
        self._providers = providers
        self._google_keys = GoogleKeys(client)

    @staticmethod
    def _digest(state: str) -> str:
        return hashlib.sha256(state.encode("ascii")).hexdigest()

    async def start(self, request: OAuthStart) -> None:
        if (request.provider == "google") != (request.nonce is not None):
            raise SessionDenied()
        if not self._configured(request.provider):
            raise AuthorityUnavailable()
        try:
            await self._db[OAUTH_ATTEMPTS].insert_one(
                {
                    "_id": self._digest(request.state),
                    "schema_version": 1,
                    "provider": request.provider,
                    "nonce": request.nonce,
                    "expires_at": datetime.now(UTC) + timedelta(minutes=5),
                    "consumed": False,
                }
            )
        except PyMongoError:
            raise AuthorityUnavailable() from None

    def _configured(self, provider: Provider) -> bool:
        if provider == "google":
            return bool(self._providers.google_id)
        return bool(
            re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self._providers.github_id)
            and self._providers.github_secret
        )

    async def _provider_identity(self, request: OAuthProof, nonce: object) -> ProviderMailbox:
        try:
            async with asyncio.timeout(8):
                if request.provider == "google" and isinstance(nonce, str):
                    identity = verify_google_id_token(
                        request.token,
                        client_id=self._providers.google_id,
                        expected_nonce=nonce,
                        trusted_keys=await self._google_keys.current(),
                        now=int(time.time()),
                    )
                elif request.provider == "github" and nonce is None:
                    app_id = self._providers.github_id
                    token = await _json(
                        self._client,
                        "POST",
                        f"https://api.github.com/applications/{app_id}/token",
                        auth=(app_id, self._providers.github_secret),
                        payload={"access_token": request.token},
                        headers={
                            "Accept": "application/vnd.github+json",
                            "X-GitHub-Api-Version": "2026-03-10",
                        },
                    )
                    if not isinstance(token, dict) or not isinstance(token.get("user"), dict):
                        raise SessionDenied()
                    app = token.get("app")
                    if not isinstance(app, dict) or app.get("client_id") != app_id:
                        raise SessionDenied()
                    identity = await verify_github_access_token(request.token)
                    if identity and str(token["user"].get("id")) != identity.subject.subject:
                        raise SessionDenied()
                else:
                    raise SessionDenied()
        except httpx.HTTPError, TimeoutError, ValueError, TypeError:
            raise AuthorityUnavailable() from None
        if identity is None:
            raise SessionDenied()
        return identity

    async def verify(self, request: OAuthProof, correlation_id: str) -> UUID:
        if not self._configured(request.provider):
            raise AuthorityUnavailable()
        attempt_filter = {
            "_id": self._digest(request.state),
            "schema_version": 1,
            "provider": request.provider,
            "consumed": False,
            "expires_at": {"$gt": datetime.now(UTC)},
        }
        try:
            attempt = await self._db[OAUTH_ATTEMPTS].find_one(attempt_filter)
        except PyMongoError:
            raise AuthorityUnavailable() from None
        if attempt is None:
            raise SessionDenied()
        evidence = await self._provider_identity(request, attempt.get("nonce"))
        key = email_key(evidence.email)
        proof_id = uuid4()
        deadline = asyncio.get_running_loop().time() + 2
        try:
            async with (
                asyncio.timeout_at(deadline),
                self._policy.open(deadline=deadline, cleanup_limit=0.25) as tx,
            ):
                attempt_filter["expires_at"] = {"$gt": datetime.now(UTC)}
                consumed = await self._db[OAUTH_ATTEMPTS].find_one_and_update(
                    attempt_filter,
                    {"$set": {"consumed": True}},
                    return_document=ReturnDocument.BEFORE,
                    session=tx,
                )
                if consumed is None or consumed.get("nonce") != attempt.get("nonce"):
                    raise SessionDenied()
                subject = f"{evidence.subject.provider}:{evidence.subject.subject}"
                binding = await self._db[BINDINGS].find_one({"_id": subject}, session=tx)
                if binding is None:
                    current = await self._db[IDENTITIES].find_one({"email_key": key}, session=tx)
                    if current is not None:
                        raise SessionDenied()
                    account_id = str(uuid4())
                    account = {
                        "_id": account_id,
                        "schema_version": 1,
                        "fence": Int64(1),
                        "revision": Int64(1),
                        "authentication_epoch": Int64(1),
                        "status": "active",
                    }
                    await self._db[ACCOUNT_COLLECTION].insert_one(account, session=tx)
                    await self._db[IDENTITIES].insert_one(
                        {"_id": account_id, "schema_version": 1, "email_key": key, "full_name": ""},
                        session=tx,
                    )
                    await self._db[BINDINGS].insert_one(
                        {
                            "_id": subject,
                            "schema_version": 1,
                            "account_id": account_id,
                            "provider": evidence.subject.provider,
                        },
                        session=tx,
                    )
                else:
                    bound_id = binding.get("account_id")
                    if not isinstance(bound_id, str) or str(UUID(bound_id)) != bound_id:
                        raise AuthorityUnavailable()
                    account_id = bound_id
                    active_account = await self._db[ACCOUNT_COLLECTION].find_one_and_update(
                        {"_id": account_id, "status": "active"},
                        {"$inc": {"fence": Int64(1)}},
                        return_document=ReturnDocument.BEFORE,
                        session=tx,
                    )
                    if active_account is None:
                        raise SessionDenied()
                    account = active_account
                epoch = account.get("authentication_epoch")
                if type(epoch) is not Int64:
                    raise AuthorityUnavailable()
                now = int(time.time())
                await self._db[ISSUANCE_PROOF_COLLECTION].insert_one(
                    {
                        "_id": str(proof_id),
                        "schema_version": 1,
                        "account_id": account_id,
                        "authentication_epoch": epoch,
                        "created_at": Int64(now),
                        "expires_at": Int64(now + 60),
                        "consumed_at": None,
                    },
                    session=tx,
                )
                await self._db[JOURNEY_AUDIT].insert_one(
                    {
                        "_id": str(uuid4()),
                        "schema_version": 1,
                        "action": "oauth.verify",
                        "provider": request.provider,
                        "occurred_at": datetime.now(UTC),
                        "correlation_id": correlation_id,
                    },
                    session=tx,
                )
                if (
                    await self._policy.commit(tx, deadline=deadline, send_limit=0.5)
                    is not CommitOutcome.CONFIRMED_COMMIT
                ):
                    raise AuthorityUnavailable()
        except PyMongoError, TimeoutError, ValueError:
            raise AuthorityUnavailable() from None
        if asyncio.get_running_loop().time() >= deadline:
            raise AuthorityUnavailable()
        return proof_id
