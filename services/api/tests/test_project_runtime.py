"""Project and identity transactions against an explicitly disposable loopback replica set."""

import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import cbor2
import httpx
import jwt
from bson import Int64
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import FastAPI
from pymongo import AsyncMongoClient, MongoClient
from shipsense_api import project_access as a
from shipsense_api.account_methods import (
    Begin,
    Cancel,
    PasswordProof,
    ProviderFinish,
    ProviderStart,
    methods,
)
from shipsense_api.database_schema import MigrationStateError, initialize_runtime_schema, migrate
from shipsense_api.oauth_exchange import (
    BINDINGS,
    IDENTITIES,
    MongoOAuthExchange,
    OAuthClients,
    OAuthProof,
    OAuthStart,
)
from shipsense_api.password_auth import HASH_COLLECTION, OUTBOX, MongoPasswords
from shipsense_api.project_access import WorkspaceConflict, WorkspaceHidden
from shipsense_api.project_runtime import CEREMONIES, PROJECTS, ProjectWorkspace, digest
from shipsense_api.reference_access import reference_router
from shipsense_api.session_bridge import AuthorityUnavailable
from shipsense_api.session_issuance import MongoSessionIssuer
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION, SESSION_COLLECTION
from shipsense_domain.sessions import SessionDenied, handle_digest

LOCAL = "mongodb://127.0.0.1:27182/?directConnection=true"
TEST_DATABASE = "shipsense-temp"
ORIGIN = "https://localhost:3000"


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


@unittest.skipUnless(
    os.getenv("SHIPSENSE_TEST_DISPOSABLE_PROJECTS") == "1",
    "requires disposable loopback replica set",
)
class ProjectRuntime(unittest.IsolatedAsyncioTestCase):
    async def test_empty_database_startup_and_first_google_session(self):
        target = f"{TEST_DATABASE}-{uuid4().hex}"
        with MongoClient(LOCAL) as client:
            db = client[target]
            self.assertEqual(db.list_collection_names(), [])
            ids = initialize_runtime_schema(db, lambda: migrate(db, apply=True))
            collections = set(db.list_collection_names())
            self.assertTrue(
                {
                    "tenant_identities",
                    "tenant_admin_requests",
                    "tenant_audit",
                    "auth_workspace_audit",
                }.isdisjoint(collections)
            )
            self.assertEqual(
                ids, initialize_runtime_schema(db, lambda: self.fail("Repeated setup"))
            )
        db = self.client[target]
        audit_id = UUID(ids["auth_session_audit"])
        exchange = MongoOAuthExchange(
            db, audit_id, AsyncMock(), OAuthClients("google-test-client", "", "")
        )
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = int(time.time())
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        request_id = str(uuid4())
        token = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": "google-test-client",
                "iat": now,
                "exp": now + 60,
                "nonce": nonce,
                "sub": "google-test-account",
                "email": "fixture@example.test",
                "email_verified": True,
            },
            key,
            algorithm="RS256",
            headers={"kid": "fixture"},
        )
        await exchange.start(OAuthStart(provider="google", state=state, nonce=nonce))
        with patch.object(
            exchange._google_keys, "current", AsyncMock(return_value={"fixture": key.public_key()})
        ):
            proof = await exchange.verify(
                OAuthProof(provider="google", state=state, token=token), request_id
            )
        stale = MongoSessionIssuer(db, session_id=uuid4(), audit_id=audit_id)
        with self.assertLogs("shipsense.auth", level="ERROR") as logs:
            with self.assertRaises(AuthorityUnavailable):
                await stale.issue(proof, request_id)
        logged = " ".join(logs.output)
        self.assertIn("stage=insert_session", logged)
        self.assertIn(request_id, logged)
        for private in (token, state, nonce, str(proof), "fixture@example.test"):
            self.assertNotIn(private, logged)
        issuer = MongoSessionIssuer(db, session_id=UUID(ids["auth_sessions"]), audit_id=audit_id)
        issued = await issuer.issue(proof, request_id)
        workspace = ProjectWorkspace(
            db, audit_id, UUID(ids["access_events"]), UUID(ids["account_security_events"])
        )
        dashboard = await workspace.run(issued.handle, a.Dashboard(kind="dashboard"), ORIGIN)
        self.assertEqual(dashboard["projects"], [])

    async def test_unmanaged_collection_repair_preserves_valid_records_and_identity(self):
        with MongoClient(LOCAL) as client:
            db = client[f"{TEST_DATABASE}-{uuid4().hex}"]
            identity = {
                "_id": str(uuid4()),
                "schema_version": 1,
                "email_key": "fixture@example.test",
                "full_name": "",
            }
            db[IDENTITIES].insert_one(identity)
            db[BINDINGS].insert_one({"_id": "invalid"})
            with self.assertRaisesRegex(MigrationStateError, "Incompatible options"):
                migrate(db, apply=False, require_complete=True)
            with self.assertRaisesRegex(MigrationStateError, "failed validation"):
                migrate(db, apply=True, repair_unmanaged=True)
            before = next(db.list_collections(filter={"name": IDENTITIES}))
            self.assertFalse(before["options"])
            db[BINDINGS].delete_one({"_id": "invalid"})
            migrate(db, apply=True, repair_unmanaged=True)
            after = next(db.list_collections(filter={"name": IDENTITIES}))
            self.assertEqual(before["info"]["uuid"], after["info"]["uuid"])
            self.assertEqual(db[IDENTITIES].find_one({"_id": identity["_id"]}), identity)
            self.assertIn(IDENTITIES, migrate(db, apply=False, require_complete=True))

    async def asyncSetUp(self):
        with MongoClient(LOCAL) as client:
            ids = migrate(client[TEST_DATABASE], apply=True)
        self.client = AsyncMongoClient(
            LOCAL, tz_aware=True, retryReads=False, retryWrites=False, max_adaptive_retries=0
        )
        self.addAsyncCleanup(self.client.close)
        self.db = self.client[TEST_DATABASE]
        self.audit_id = UUID(ids["auth_session_audit"])
        self.ws = ProjectWorkspace(
            self.db, self.audit_id, UUID(ids["access_events"]), UUID(ids["account_security_events"])
        )
        self.accounts = [uuid4() for _ in range(3)]
        self.handles = [secrets.token_urlsafe(32) for _ in self.accounts]
        now = int(time.time())
        for index, (account, handle) in enumerate(zip(self.accounts, self.handles)):
            await self.db[ACCOUNT_COLLECTION].insert_one(
                {
                    "_id": str(account),
                    "schema_version": 1,
                    "fence": Int64(1),
                    "authentication_epoch": Int64(1),
                    "revision": Int64(1),
                    "status": "active",
                }
            )
            await self.db[IDENTITIES].insert_one(
                {
                    "_id": str(account),
                    "schema_version": 1,
                    "email_key": f"{account}@example.test",
                    "full_name": f"Test user {index}",
                }
            )
            await self.db[SESSION_COLLECTION].insert_one(
                {
                    "_id": handle_digest(handle),
                    "account_id": str(account),
                    "schema_version": 1,
                    "fence": Int64(1),
                    "authentication_epoch": Int64(1),
                    "revision": Int64(1),
                    "created_at": Int64(now),
                    "last_activity_at": Int64(now),
                    "absolute_expires_at": Int64(now + 900),
                    "idle_expires_at": Int64(now + 600),
                    "revoked_at": None,
                }
            )

    async def run_cmd(self, index, command):
        return await self.ws.run(self.handles[index], command, ORIGIN)

    async def project(self, name):
        return UUID(
            (await self.run_cmd(0, a.Create(kind="create", name=name, request_id=uuid4())))[
                "project"
            ]
        )

    async def invite(self, project, index, role):
        request = await self.run_cmd(
            0, a.Invite(kind="invite", project=project, account=self.accounts[index], role=role)
        )
        await self.run_cmd(index, a.Review(kind="accept", request=UUID(request["request"])))

    async def test_join_admin_race_and_scoped_inventory(self):
        project = await self.project("Project A")
        sibling = await self.project("Project B")
        # Preserve the isolation case of two projects in one tenant.
        data = (await self.db[PROJECTS].find_one({"_id": str(project)}))["data"]
        await self.db[PROJECTS].update_one(
            {"_id": str(sibling)}, {"$set": {"data.tenant": data["tenant"]}}
        )
        link = await self.run_cmd(0, a.JoinLink(kind="rotateLink", project=project))
        request = await self.run_cmd(1, a.Join(kind="join", token=link["token"]))
        self.assertEqual((await self.run_cmd(1, a.Dashboard(kind="dashboard")))["projects"], [])
        with self.assertRaises(WorkspaceHidden):
            await self.run_cmd(1, a.Inventory(kind="inventory", project=project))
        await self.run_cmd(
            0,
            a.Review(kind="approveRequest", request=UUID(request["request"]), role="administrator"),
        )
        with self.assertRaises(WorkspaceHidden):
            await self.run_cmd(1, a.Inventory(kind="inventory", project=sibling))
        rev = (await self.run_cmd(1, a.Members(kind="members", project=project)))["revision"]
        changes = await asyncio.gather(
            *(
                self.run_cmd(
                    i,
                    a.ChangeMember(
                        kind="setGrants",
                        revision=rev,
                        project=project,
                        account=self.accounts[i],
                        grants=(),
                    ),
                )
                for i in range(2)
            ),
            return_exceptions=True,
        )
        self.assertEqual(sum(isinstance(c, dict) for c in changes), 1)
        actor = 0 if isinstance(changes[1], dict) else 1
        view = await self.run_cmd(actor, a.Members(kind="members", project=project))
        self.assertEqual(len(view["members"]), 1)
        with self.assertRaises(WorkspaceConflict):
            await self.run_cmd(
                actor,
                a.ChangeMember(
                    kind="setGrants",
                    revision=view["revision"],
                    project=project,
                    account=self.accounts[actor],
                    grants=(),
                ),
            )

    async def test_unavailable_project_audit_rolls_back_creation(self):
        self.ws._event_ids["access_events"] = uuid4()
        before = await self.db[PROJECTS].count_documents({})
        with self.assertRaises(Exception):
            await self.project("Rollback")
        self.assertEqual(await self.db[PROJECTS].count_documents({}), before)

    async def test_scoped_worker_and_github_receipt(self):
        project = await self.project("Integrations")
        worker = (
            await self.run_cmd(
                0,
                a.AddResource(
                    kind="addResource",
                    project=project,
                    resource="serviceAccount",
                    name="Inventory worker",
                ),
            )
        )["resource"]
        job = (
            await self.run_cmd(
                0,
                a.DelegateInventory(kind="delegateInventory", project=project, worker=UUID(worker)),
            )
        )["job"]
        key = secrets.token_urlsafe(48)
        github = secrets.token_urlsafe(48)
        config = {
            "SHIPSENSE_WORKER_ID": worker,
            "SHIPSENSE_WORKER_SIGNING_KEY": key,
            "SHIPSENSE_GITHUB_WEBHOOK_PROJECT_ID": str(project),
            "SHIPSENSE_GITHUB_WEBHOOK_REPOSITORY_ID": "42",
            "SHIPSENSE_GITHUB_WEBHOOK_SECRET": github,
        }
        app = FastAPI()
        app.include_router(reference_router(self.ws))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            with patch.dict(os.environ, config):
                now = int(time.time())
                claims = {
                    "iss": "shipsense-reference-worker",
                    "sub": worker,
                    "job": job,
                    "iat": now,
                    "exp": now + 20,
                }
                for audience, status in (
                    ("shipsense-auth", 401),
                    ("shipsense-worker", 200),
                    ("shipsense-worker", 401),
                ):
                    token = jwt.encode({**claims, "aud": audience}, key, algorithm="HS256")
                    result = await client.post(
                        "/internal/v1/worker/inventory",
                        json={"job": job},
                        headers={"Authorization": "Bearer " + token},
                    )
                    self.assertEqual(result.status_code, status)
                raw = b'{"repository":{"id":42}}'
                headers = {
                    "X-GitHub-Delivery": str(uuid4()),
                    "X-Hub-Signature-256": "sha256="
                    + hmac.new(github.encode(), raw, "sha256").hexdigest(),
                }
                self.assertEqual(
                    (
                        await client.post("/callbacks/github", content=raw, headers=headers)
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    (
                        await client.post("/callbacks/github", content=raw, headers=headers)
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    (
                        await client.post("/callbacks/github", content=raw + b" ", headers=headers)
                    ).status_code,
                    401,
                )
        timeline = await self.run_cmd(0, a.Timeline(kind="audit", project=project))
        for action in ("worker.inventory", "github.delivery.verified"):
            self.assertEqual(sum(e["action"] == action for e in timeline["events"]), 1)

    async def test_linking_keeps_account_and_revokes_prior_sessions(self):
        actor = self.accounts[0]
        project = await self.project("Linked project")
        await self.db[BINDINGS].insert_one(
            {
                "_id": f"google:{actor}",
                "account_id": str(actor),
                "schema_version": 1,
                "provider": "google",
            }
        )
        passwords = MongoPasswords(
            self.db, self.audit_id, AsyncMock(), Fernet.generate_key(), ORIGIN, 10
        )
        exchange = SimpleNamespace(_configured=lambda _: True, _provider_identity=AsyncMock())
        exchange._provider_identity.return_value = SimpleNamespace(
            subject=SimpleNamespace(provider="google", subject=str(actor))
        )
        handle = self.handles[0]

        async def command(body):
            return await methods(self.ws, handle, body, exchange, passwords)

        intent = UUID(
            (
                await command(
                    Begin(
                        kind="beginMethod", target="password", purpose="add", verify_with="google"
                    )
                )
            )["intent"]
        )
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        await command(
            ProviderStart(
                kind="providerStart", intent=intent, provider="google", state=state, nonce=nonce
            )
        )
        await command(
            ProviderFinish(
                kind="providerFinish",
                intent=intent,
                proof=OAuthProof(provider="google", state=state, token="provider fixture"),
            )
        )
        await command(Cancel(kind="sendMailbox", intent=intent))
        message = await self.db[OUTBOX].find_one({"challenge": str(intent)})
        token = passwords._encrypt.decrypt(message["proof"]).decode()
        await command(
            PasswordProof(
                kind="mailboxProof", intent=intent, password=secrets.token_urlsafe(24), token=token
            )
        )
        self.assertEqual(
            await command(Cancel(kind="confirmMethod", intent=intent)), {"state": "sign_in"}
        )
        self.assertIsNotNone(await self.db[HASH_COLLECTION].find_one({"_id": str(actor)}))
        with self.assertRaises(SessionDenied):
            await self.run_cmd(0, a.Inventory(kind="inventory", project=project))
        self.assertEqual(
            (await self.db[PROJECTS].find_one({"_id": str(project)}))["data"]["members"][0][
                "account"
            ],
            str(actor),
        )

    async def test_passkey_approval_applies_once_with_audit(self):
        project = await self.project("Approvals")
        await self.invite(project, 1, "approver")
        service = UUID(
            (
                await self.run_cmd(
                    0,
                    a.AddResource(
                        kind="addResource", project=project, resource="service", name="App"
                    ),
                )
            )["resource"]
        )
        env = UUID(
            (
                await self.run_cmd(
                    0,
                    a.AddResource(
                        kind="addResource", project=project, resource="environment", name="Test"
                    ),
                )
            )["resource"]
        )
        proposal = UUID(
            (
                await self.run_cmd(
                    0,
                    a.Propose(
                        kind="propose",
                        project=project,
                        service=service,
                        environment=env,
                        enabled=True,
                    ),
                )
            )["proposal"]
        )
        start = a.ApprovalTarget(kind="approveStart", project=project, proposal=proposal)
        with self.assertRaises(WorkspaceHidden):
            await self.run_cmd(0, start)
        grant = secrets.token_urlsafe(32)
        await self.db[CEREMONIES].insert_one(
            {
                "_id": digest(grant),
                "account": str(self.accounts[1]),
                "kind": "operatorGrant",
                "expires": datetime.now(UTC) + timedelta(minutes=1),
            }
        )
        enrollment = await self.run_cmd(1, a.Enroll(kind="enroll", token=grant))
        key = ec.generate_private_key(ec.SECP256R1())
        public = key.public_key().public_numbers()
        raw_id = secrets.token_bytes(32)
        cred_id = b64(raw_id)
        rp = hashlib.sha256(b"localhost").digest()

        def client(kind, options):
            return json.dumps(
                {"type": kind, "challenge": options["challenge"], "origin": ORIGIN}
            ).encode()

        client_data = client("webauthn.create", enrollment["options"])
        auth_data = (
            rp
            + b"\x45"
            + bytes(4)
            + bytes(16)
            + len(raw_id).to_bytes(2)
            + raw_id
            + cbor2.dumps(
                {1: 2, 3: -7, -1: 1, -2: public.x.to_bytes(32), -3: public.y.to_bytes(32)}
            )
        )
        attestation = {
            "id": cred_id,
            "rawId": cred_id,
            "type": "public-key",
            "response": {
                "clientDataJSON": b64(client_data),
                "attestationObject": b64(
                    cbor2.dumps({"fmt": "none", "authData": auth_data, "attStmt": {}})
                ),
            },
        }
        await self.run_cmd(
            1,
            a.Ceremony(
                kind="ceremony", challenge=UUID(enrollment["challenge"]), credential=attestation
            ),
        )
        assertion = await self.run_cmd(1, start)
        client_data = client("webauthn.get", assertion["options"])
        assertion_data = rp + b"\x05" + (1).to_bytes(4)
        signature = key.sign(
            assertion_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256())
        )
        proof = a.Ceremony(
            kind="ceremony",
            challenge=UUID(assertion["challenge"]),
            credential={
                "id": cred_id,
                "rawId": cred_id,
                "type": "public-key",
                "response": {
                    "clientDataJSON": b64(client_data),
                    "authenticatorData": b64(assertion_data),
                    "signature": b64(signature),
                },
            },
        )
        await self.run_cmd(1, proof)
        with self.assertRaises(WorkspaceHidden):
            await self.run_cmd(1, proof)
        apply = a.ApprovalTarget(kind="apply", project=project, proposal=proposal)
        outcomes = await asyncio.gather(
            self.run_cmd(1, apply), self.run_cmd(1, apply), return_exceptions=True
        )
        self.assertIn({"state": "applied"}, outcomes)
        self.assertEqual(await self.run_cmd(1, apply), {"state": "applied"})
        timeline = await self.run_cmd(
            0, a.Timeline(kind="audit", project=project, correlation=proposal)
        )
        self.assertEqual(
            {e["action"] for e in timeline["events"]},
            {
                "proposal.created",
                "policy.independentPasskeyRequired",
                "approval.started",
                "proposal.approved",
                "proposal.applied",
            },
        )
        self.assertEqual(sum(e["action"] == "proposal.applied" for e in timeline["events"]), 1)
