"""Explicit local-only MongoDB composition for browser session verification."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit
from uuid import UUID

from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from shipsense_api.service_credentials import ServiceKey
from shipsense_api.session_authority import CanonicalSessionAuthority
from shipsense_api.session_driver_policy import PinnedSessionDriverPolicy
from shipsense_api.session_issuance import MongoSessionIssuer
from shipsense_api.session_storage_transactions import MongoSessionTransactions


@dataclass
class LocalAuthRuntime:
    clients: tuple[AsyncMongoClient[dict[str, object]], ...]
    authority: CanonicalSessionAuthority
    issuer: MongoSessionIssuer
    keys: dict[str, ServiceKey]

    async def close(self) -> None:
        for client in self.clients:
            await client.close()


def _local_uri(value: str, name: str) -> tuple[str, int]:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "mongodb"
        or parsed.hostname != "127.0.0.1"
        or parsed.port is None
        or parsed.port < 1024
        or parsed.path not in ("", "/")
        or parsed.fragment
        or not parsed.username
        or not parsed.password
        or parse_qsl(parsed.query, keep_blank_values=True) != [("authSource", name)]
    ):
        raise ValueError()
    return unquote(parsed.username), parsed.port


def local_auth_runtime(env: Mapping[str, str]) -> LocalAuthRuntime | None:
    if env.get("SHIPSENSE_AUTH_RUNTIME") != "isolated":
        return None
    try:
        name = env["SHIPSENSE_AUTH_DATABASE"]
        if not re.fullmatch(r"shipsense_p02_[a-z0-9_]{1,35}", name):
            raise ValueError()
        reader_uri = env["SHIPSENSE_AUTH_SESSION_URI"]
        issuer_uri = env["SHIPSENSE_AUTH_ISSUER_URI"]
        reader, reader_port = _local_uri(reader_uri, name)
        issuer_name, issuer_port = _local_uri(issuer_uri, name)
        if reader == issuer_name or reader_port != issuer_port:
            raise ValueError()
        audit_id = UUID(env["SHIPSENSE_AUTH_AUDIT_UUID"])
        session_id = UUID(env["SHIPSENSE_AUTH_SESSION_UUID"])
        kid = env["SHIPSENSE_AUTH_BFF_KID"]
        pem = env["SHIPSENSE_AUTH_BFF_PUBLIC_PEM"].replace("\\n", "\n").encode("ascii")
        not_before = int(env["SHIPSENSE_AUTH_BFF_NOT_BEFORE"])
        not_after = int(env["SHIPSENSE_AUTH_BFF_NOT_AFTER"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kid) or not 0 <= not_before < not_after:
            raise ValueError()
    except KeyError, UnicodeError, ValueError:
        raise RuntimeError("Invalid isolated authentication configuration.") from None

    def client(uri: str) -> AsyncMongoClient[dict[str, object]]:
        return AsyncMongoClient(
            uri,
            connect=False,
            directConnection=True,
            retryReads=False,
            retryWrites=False,
            max_adaptive_retries=0,
            serverSelectionTimeoutMS=1000,
        )

    try:
        resolver = client(reader_uri)
        issuer = client(issuer_uri)
    except ValueError, PyMongoError:
        raise RuntimeError("Invalid isolated authentication configuration.") from None
    db = resolver[name]
    return LocalAuthRuntime(
        (resolver, issuer),
        CanonicalSessionAuthority(
            MongoSessionTransactions(db, PinnedSessionDriverPolicy(db, audit_id))
        ),
        MongoSessionIssuer(issuer[name], session_id=session_id, audit_id=audit_id),
        {kid: ServiceKey(pem, "active", not_before, not_after)},
    )
