"""Compose the dedicated hosted authentication runtime from server-only settings."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit
from uuid import UUID

import httpx
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from shipsense_api.azure_email import AzureEmail
from shipsense_api.mongo_database import configured_database
from shipsense_api.oauth_exchange import MongoOAuthExchange, OAuthClients
from shipsense_api.password_auth import MongoPasswords
from shipsense_api.project_runtime import ProjectWorkspace
from shipsense_api.service_credentials import ServiceKey
from shipsense_api.session_authority import CanonicalSessionAuthority
from shipsense_api.session_driver_policy import PinnedSessionDriverPolicy
from shipsense_api.session_issuance import MongoSessionIssuer
from shipsense_api.session_storage_transactions import MongoSessionTransactions

SCOPED_URI_KEYS = (
    "SHIPSENSE_AUTH_SESSION_URI",
    "SHIPSENSE_AUTH_ISSUER_URI",
    "SHIPSENSE_AUTH_IDENTITY_URI",
    "SHIPSENSE_AUTH_TENANT_URI",
)
LOCAL_HTTP_ORIGIN = "http://localhost:3000"
LOCAL_HTTPS_ORIGIN = "https://localhost:3000"
LOCAL_AUTH_ORIGINS = frozenset({LOCAL_HTTP_ORIGIN, LOCAL_HTTPS_ORIGIN})


def hosted_database_uris(env: Mapping[str, str]) -> tuple[str, ...]:
    """Resolve local development or independently scoped database connections."""
    database = configured_database(env)
    if not any(env.get(key) for key in SCOPED_URI_KEYS):
        if (
            env.get("SHIPSENSE_PROFILE") != "local"
            or env.get("NEXTAUTH_URL") not in LOCAL_AUTH_ORIGINS
        ):
            raise ValueError()
        # Every database handle is selected explicitly. Leave the provided URI
        # untouched so its existing authentication database remains the same.
        uri = env["SHIPSENSE_MONGODB_URI"]
        parsed = urlsplit(uri)
        if not (
            parsed.scheme == "mongodb+srv"
            and (parsed.hostname or "").endswith(".mongodb.net")
            and parsed.username
            and parsed.password
            and not parsed.fragment
        ):
            raise ValueError()
        return (uri,)

    uris = tuple(env[key] for key in SCOPED_URI_KEYS[:3])
    if env.get(SCOPED_URI_KEYS[3]):
        uris += (env[SCOPED_URI_KEYS[3]],)
    parsed_uris = [urlsplit(uri) for uri in uris]
    if (
        any(
            parsed.scheme != "mongodb+srv"
            or not parsed.hostname
            or not parsed.username
            or not parsed.password
            or parsed.path != "/" + database
            or parsed.fragment
            for parsed in parsed_uris
        )
        or len({parsed.hostname for parsed in parsed_uris}) != 1
        or len({unquote(parsed.username or "") for parsed in parsed_uris}) != len(uris)
    ):
        raise ValueError()
    return uris


@dataclass
class HostedAuthRuntime:
    clients: tuple[AsyncMongoClient[dict[str, object]], ...]
    authority: CanonicalSessionAuthority
    issuer: MongoSessionIssuer
    keys: dict[str, ServiceKey]
    exchange: MongoOAuthExchange
    http: httpx.AsyncClient
    passwords: MongoPasswords | None
    workspaces: ProjectWorkspace | None

    async def close(self) -> None:
        try:
            await self.http.aclose()
        finally:
            for client in self.clients:
                await client.close()


def hosted_auth_runtime(env: Mapping[str, str]) -> HostedAuthRuntime | None:
    if not env.get("SHIPSENSE_AUTH_BFF_PUBLIC_PEM"):
        return None
    try:
        uris = hosted_database_uris(env)
        database = configured_database(env)
        shared_client = len(uris) == 1
        has_tenants = shared_client or len(uris) == 4
        audit_uuid = UUID(env["SHIPSENSE_AUTH_AUDIT_UUID"])
        session_uuid = UUID(env["SHIPSENSE_AUTH_SESSION_UUID"])
        kid = env["SHIPSENSE_AUTH_BFF_KID"]
        public_pem = env["SHIPSENSE_AUTH_BFF_PUBLIC_PEM"].replace("\\n", "\n").encode("ascii")
        before = int(env["SHIPSENSE_AUTH_BFF_NOT_BEFORE"])
        after = int(env["SHIPSENSE_AUTH_BFF_NOT_AFTER"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kid) or not 0 <= before < after:
            raise ValueError()

        def client(uri: str) -> AsyncMongoClient[dict[str, object]]:
            return AsyncMongoClient(
                uri,
                connect=False,
                tz_aware=True,
                tls=True,
                tlsAllowInvalidCertificates=False,
                tlsAllowInvalidHostnames=False,
                retryReads=False,
                retryWrites=False,
                max_adaptive_retries=0,
                serverSelectionTimeoutMS=1500,
                socketTimeoutMS=1500,
            )

        clients = tuple(client(uri) for uri in uris)
        runtime_clients = clients * 4 if shared_client else clients
        resolver_client, issuer_client, identity_client = runtime_clients[:3]
        resolver_db, issuer_db, identity_db = (
            instance[database] for instance in (resolver_client, issuer_client, identity_client)
        )
        http = httpx.AsyncClient(
            follow_redirects=False,
            trust_env=False,
            timeout=4,
            headers={"Accept-Encoding": "identity", "User-Agent": "ShipSense"},
        )
        passwords = None
        if env.get("SHIPSENSE_AUTH_EMAIL_ENABLED") == "1":
            public_origin = env["NEXTAUTH_URL"]
            daily_budget = int(env.get("SHIPSENSE_AUTH_MAX_MAIL_PER_DAY", "6"))
            if public_origin not in LOCAL_AUTH_ORIGINS or not 1 <= daily_budget <= 20:
                raise ValueError()
            passwords = MongoPasswords(
                identity_db,
                audit_uuid,
                AzureEmail.from_connection_string(
                    env["AZURE_COMMUNICATION_CONNECTION_STRING"],
                    env["AZURE_COMMUNICATION_EMAIL_SENDER"],
                ),
                env["SHIPSENSE_AUTH_MAIL_KEY"].encode("ascii"),
                public_origin,
                daily_budget,
            )
        return HostedAuthRuntime(
            clients,
            CanonicalSessionAuthority(
                MongoSessionTransactions(
                    resolver_db, PinnedSessionDriverPolicy(resolver_db, audit_uuid)
                )
            ),
            MongoSessionIssuer(issuer_db, session_id=session_uuid, audit_id=audit_uuid),
            {kid: ServiceKey(public_pem, "active", before, after)},
            MongoOAuthExchange(
                identity_db,
                audit_uuid,
                http,
                OAuthClients(
                    env.get("GOOGLE_CLIENT_ID", ""),
                    env.get("GITHUB_CLIENT_ID", ""),
                    env.get("GITHUB_CLIENT_SECRET", ""),
                ),
            ),
            http,
            passwords,
            ProjectWorkspace(
                runtime_clients[3][database],
                audit_uuid,
                UUID(env["SHIPSENSE_PROJECT_AUDIT_UUID"]),
                UUID(env["SHIPSENSE_ACCOUNT_SECURITY_AUDIT_UUID"]),
            )
            if has_tenants
            else None,
        )
    except KeyError, ValueError, UnicodeError, PyMongoError:
        raise RuntimeError("Invalid authentication configuration.") from None
