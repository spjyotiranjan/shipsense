import unittest
from unittest.mock import AsyncMock, Mock
from uuid import UUID

from bson import Int64
from shipsense_api.session_bridge import AuthorityUnavailable
from shipsense_api.session_issuance import MongoSessionIssuer
from shipsense_api.session_storage_codec import (
    ACCOUNT_COLLECTION,
    AUDIT_COLLECTION,
    ISSUANCE_PROOF_COLLECTION,
    SESSION_COLLECTION,
)
from shipsense_domain.sessions import SessionDenied, handle_digest

PROOF = UUID(int=1)
ACCOUNT = UUID(int=2)
NOW = 1200


class SessionIssuanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = Mock()
        self.client.options = Mock(
            timeout=None, retry_writes=False, retry_reads=False, max_adaptive_retries=0
        )
        self.tx = Mock(
            client=self.client,
            in_transaction=True,
            start_transaction=AsyncMock(),
            commit_transaction=AsyncMock(),
            end_session=AsyncMock(),
        )
        self.client.start_session.return_value = self.tx
        self.client.admin.command = AsyncMock(
            return_value={
                "ok": 1,
                "nErrors": 0,
                "nInserted": 1,
                "cursor": {"id": 0, "firstBatch": [{"ok": 1, "idx": 0, "n": 1}]},
            },
        )
        self.proofs = Mock(
            find_one_and_update=AsyncMock(
                return_value={
                    "_id": str(PROOF),
                    "schema_version": 1,
                    "account_id": str(ACCOUNT),
                    "authentication_epoch": Int64(7),
                    "created_at": Int64(NOW - 60),
                    "expires_at": Int64(NOW + 60),
                    "consumed_at": None,
                },
            ),
        )
        self.accounts = Mock(
            find_one_and_update=AsyncMock(
                return_value={
                    "_id": str(ACCOUNT),
                    "schema_version": 1,
                    "fence": Int64(1),
                    "authentication_epoch": Int64(7),
                    "revision": Int64(1),
                    "status": "active",
                },
            ),
        )
        db = _Database(self.client, self.proofs, self.accounts)
        self.clock = Mock(return_value=NOW)
        self.issuer = MongoSessionIssuer(
            db, session_id=UUID(int=3), audit_id=UUID(int=4), clock=self.clock
        )

    async def test_proof_session_and_receipt_share_transaction(self):
        issued = await self.issuer.issue(PROOF, "invalid-correlation")
        match, update = self.proofs.find_one_and_update.await_args.args
        self.assertEqual(match["_id"], str(PROOF))
        self.assertEqual(match["consumed_at"], {"$type": "null"})
        self.assertEqual(update, {"$set": {"consumed_at": Int64(NOW)}})
        self.assertIs(self.proofs.find_one_and_update.await_args.kwargs["session"], self.tx)
        self.assertIs(self.accounts.find_one_and_update.await_args.kwargs["session"], self.tx)
        session_call, audit_call = self.client.admin.command.await_args_list
        for call, collection in (
            (session_call, SESSION_COLLECTION),
            (audit_call, AUDIT_COLLECTION),
        ):
            self.assertEqual(call.args[0]["nsInfo"][0]["ns"], "test_auth." + collection)
            self.assertIs(call.kwargs["session"], self.tx)
        stored = session_call.args[0]["ops"][0]["document"]
        receipt = audit_call.args[0]["ops"][0]["document"]
        self.assertEqual(stored["_id"], handle_digest(issued.handle))
        self.assertEqual(stored["authentication_epoch"], 7)
        self.assertNotIn(issued.handle, repr(issued))
        self.assertEqual(receipt["action"], "session.issue")
        self.assertNotIn("account_id", receipt)
        self.assertNotIn("handle_digest", receipt)
        self.tx.commit_transaction.assert_awaited_once()
        self.tx.end_session.assert_awaited_once()

    async def test_absent_or_consumed_proof_returns_no_session(self):
        self.proofs.find_one_and_update.return_value = None
        with self.assertRaises(SessionDenied):
            await self.issuer.issue(PROOF, "request")
        self.accounts.find_one_and_update.assert_not_awaited()
        self.client.admin.command.assert_not_awaited()
        self.tx.commit_transaction.assert_not_awaited()

    async def test_changed_account_epoch_denies(self):
        self.accounts.find_one_and_update.return_value["authentication_epoch"] = Int64(8)
        with self.assertRaises(SessionDenied):
            await self.issuer.issue(PROOF, "request")
        self.client.admin.command.assert_not_awaited()
        self.tx.commit_transaction.assert_not_awaited()

    async def test_uncertain_commit_does_not_return_handle(self):
        self.tx.commit_transaction.side_effect = TimeoutError("simulated uncertainty")
        with self.assertRaises(AuthorityUnavailable):
            await self.issuer.issue(PROOF, "request")
        self.tx.commit_transaction.assert_awaited_once()
        self.tx.end_session.assert_awaited_once()

    async def test_expiry_at_release_withholds_handle(self):
        self.clock.side_effect = [NOW, NOW, NOW, NOW + 60]
        with self.assertRaises(SessionDenied):
            await self.issuer.issue(PROOF, "request")
        self.tx.commit_transaction.assert_awaited_once()


class _Database:
    name = "test_auth"

    def __init__(self, client, proofs, accounts):
        self.client = client
        self.collections = {ISSUANCE_PROOF_COLLECTION: proofs, ACCOUNT_COLLECTION: accounts}

    def __getitem__(self, name):
        return self.collections[name]
