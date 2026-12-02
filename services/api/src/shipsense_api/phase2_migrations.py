"""Explicit Phase 2 setup command for the dedicated hosted database."""

import argparse
import json
import os
import sys
from collections.abc import Callable, Mapping
from uuid import UUID

from bson.binary import Binary, UuidRepresentation
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError
from pymongo.write_concern import WriteConcern

from shipsense_api.mongo_database import migration_target, validate_database_name
from shipsense_api.oauth_exchange import BINDINGS, IDENTITIES, JOURNEY_AUDIT, OAUTH_ATTEMPTS
from shipsense_api.password_auth import CHALLENGES, HASH_COLLECTION, LIMITS, OUTBOX, RECEIPTS
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION, ISSUANCE_PROOF_COLLECTION
from shipsense_api.session_storage_validators import _strict, collection_validation_options
from shipsense_api.telemetry import logger


class MigrationStateError(ValueError):
    """Safe diagnostics composed from repository-owned collection and index names."""


class MigrationIncomplete(MigrationStateError):
    """The selected database lacks a required schema object."""


def verify_transaction_server(client: MongoClient[dict[str, object]]) -> None:
    hello = client.admin.command("hello")
    if not (
        hello.get("logicalSessionTimeoutMinutes") is not None
        and (hello.get("setName") or hello.get("msg") == "isdbgrid")
        and hello.get("maxWireVersion", 0) >= 25
    ):
        raise MigrationStateError("MongoDB 8 with session and transaction support is required.")


def initialize_runtime_schema(
    database: Database[dict[str, object]], provision: Callable[[], None]
) -> dict[str, str]:
    """Check first, provision only missing schema, then verify through the runtime connection."""
    try:
        return migrate(database, apply=False, require_complete=True)
    except MigrationIncomplete:
        provision()
        return migrate(database, apply=False, require_complete=True)


def migrate(
    database: Database[dict[str, object]],
    *,
    apply: bool,
    repair_unmanaged: bool = False,
    require_complete: bool = False,
) -> dict[str, str]:
    """Create additive definitions and verify existing definitions before use."""
    validate_database_name(database.name)
    version = {"bsonType": "int", "enum": [1]}
    string = {"bsonType": "string"}
    provider = {"bsonType": "string", "enum": ["google", "github"]}
    expected = collection_validation_options()
    expected.update(
        {
            IDENTITIES: _strict(
                {"_id": string, "schema_version": version, "email_key": string, "full_name": string}
            ),
            BINDINGS: _strict(
                {
                    "_id": string,
                    "schema_version": version,
                    "account_id": string,
                    "provider": provider,
                }
            ),
            OAUTH_ATTEMPTS: _strict(
                {
                    "_id": string,
                    "schema_version": version,
                    "provider": provider,
                    "nonce": {"bsonType": ["null", "string"]},
                    "expires_at": {"bsonType": "date"},
                    "consumed": {"bsonType": "bool"},
                }
            ),
            JOURNEY_AUDIT: _strict(
                {
                    "_id": string,
                    "schema_version": version,
                    "action": {"bsonType": "string", "enum": ["oauth.verify"]},
                    "provider": provider,
                    "occurred_at": {"bsonType": "date"},
                    "correlation_id": string,
                }
            ),
        }
    )
    date = {"bsonType": "date"}
    long = {"bsonType": "long"}
    expected.update(
        {
            HASH_COLLECTION: _strict({"_id": string, "password": string, "version": long}),
            CHALLENGES: _strict(
                {
                    "_id": string,
                    "purpose": string,
                    "token_hash": string,
                    "browser_hash": string,
                    "email_key": string,
                    "full_name": string,
                    "pending_password": string,
                    "account_id": {"bsonType": ["string", "null"]},
                    "issued_at": date,
                    "expires_at": date,
                    "consumed": {"bsonType": "bool"},
                    "credential_version": {"bsonType": ["int", "long"]},
                }
            ),
            LIMITS: _strict(
                {"_id": string, "count": {"bsonType": ["int", "long"]}, "expires_at": date}
            ),
            RECEIPTS: _strict(
                {"_id": string, "action": string, "at": date, "correlation_id": string}
            ),
            OUTBOX: _strict(
                {
                    "_id": string,
                    "challenge": string,
                    "token_hash": string,
                    "delivery": {"bsonType": ["string", "null"]},
                    "proof": {"bsonType": ["string", "null"]},
                    "purpose": string,
                    "state": string,
                    "queued_at": date,
                    "due_at": date,
                    "expires_at": date,
                }
            ),
        }
    )
    from shipsense_api.project_runtime import (
        CEREMONIES,
        EVENTS,
        INTENTS,
        LINKS,
        PASSKEYS,
        PROJECTS,
        PROPOSALS,
        REQUESTS,
        SECURITY,
    )
    from shipsense_api.reference_access import DELIVERIES, JOBS

    for collection in (
        DELIVERIES,
        JOBS,
        PROJECTS,
        REQUESTS,
        LINKS,
        EVENTS,
        PROPOSALS,
        PASSKEYS,
        CEREMONIES,
        INTENTS,
        SECURITY,
    ):
        expected[collection] = {
            "validator": {
                "$jsonSchema": {
                    "bsonType": "object",
                    "required": ["_id"],
                    "properties": {"_id": string},
                }
            },
            "validationLevel": "strict",
            "validationAction": "error",
        }
    existing = {row["name"]: row for row in database.list_collections()}
    # Only repair collections that sign-in could have created implicitly.
    recoverable = {
        IDENTITIES,
        BINDINGS,
        OAUTH_ATTEMPTS,
        JOURNEY_AUDIT,
        ACCOUNT_COLLECTION,
        ISSUANCE_PROOF_COLLECTION,
    }
    repair = set()
    missing_collection = None
    for name, options in expected.items():
        row = existing.get(name)
        if row is None:
            missing_collection = missing_collection or name
            continue
        installed = row["options"]
        if row["type"] == "collection" and all(
            installed.get(field) == value for field, value in options.items()
        ):
            continue
        if not (
            repair_unmanaged
            and name in recoverable
            and row["type"] == "collection"
            and not installed
        ):
            raise MigrationStateError(f"Incompatible options on collection {name}.")
        if database[name].find_one({"$nor": [options["validator"]]}, {"_id": 1}) is not None:
            raise MigrationStateError(f"Existing records in {name} failed validation.")
        repair.add(name)
    if require_complete and missing_collection is not None:
        raise MigrationIncomplete(f"Missing required collection {missing_collection}.")
    for name in sorted(repair):
        logger.getChild("database").info(
            "event=database.repair database=%s collection=%s mode=%s records=validated",
            database.name,
            name,
            "apply" if apply else "dry_run",
        )
    identities: dict[str, str] = {}
    for name, options in expected.items():
        if name not in existing and not apply:
            continue
        if name not in existing:
            database.create_collection(
                name,
                validator=options["validator"],
                validationLevel="strict",
                validationAction="error",
            )
        if name in repair and not apply:
            continue
        if name in repair:
            database.command({"collMod": name, **options})
        metadata = next(database.list_collections(filter={"name": name}))
        identity = metadata["info"]["uuid"]
        if isinstance(identity, Binary):
            identity = identity.as_uuid(UuidRepresentation.STANDARD)
        if not isinstance(identity, UUID) or any(
            metadata["options"].get(field) != value for field, value in options.items()
        ):
            raise MigrationStateError(f"Could not verify collection {name}.")
        identities[name] = str(identity)
    indexes: tuple[tuple[str, str, list[tuple[str, int]], dict[str, object]], ...] = (
        (PROJECTS, "member_projects", [("data.members.account", 1)], {}),
        (REQUESTS, "project_pending", [("project", 1), ("state", 1)], {}),
        (REQUESTS, "my_requests", [("account", 1), ("at", -1)], {}),
        (LINKS, "private_link", [("digest", 1)], {"unique": True}),
        (JOBS, "expiry", [("expires", 1)], {"expireAfterSeconds": 0}),
        (DELIVERIES, "unique_body", [("project", 1), ("digest", 1)], {"unique": True}),
        (EVENTS, "project_timeline", [("project", 1), ("at", -1), ("_id", -1)], {}),
        (PASSKEYS, "account_keys", [("account", 1)], {}),
        (CEREMONIES, "expiry", [("expires", 1)], {"expireAfterSeconds": 0}),
        (INTENTS, "session_intent", [("session", 1)], {"unique": True}),
        (INTENTS, "expiry", [("expires", 1)], {"expireAfterSeconds": 0}),
        (IDENTITIES, "unique_email", [("email_key", 1)], {"unique": True}),
        (
            BINDINGS,
            "unique_account_provider",
            [("account_id", 1), ("provider", 1)],
            {"unique": True},
        ),
        (OAUTH_ATTEMPTS, "expired_oauth_attempt", [("expires_at", 1)], {"expireAfterSeconds": 0}),
        (CHALLENGES, "expiry", [("expires_at", 1)], {"expireAfterSeconds": 0}),
        (CHALLENGES, "proof", [("token_hash", 1)], {"unique": True}),
        (LIMITS, "expiry", [("expires_at", 1)], {"expireAfterSeconds": 0}),
        (OUTBOX, "expiry", [("expires_at", 1)], {"expireAfterSeconds": 0}),
    )
    for collection, name, fields, index_options in indexes:
        if collection not in identities:
            continue
        index = database[collection].index_information().get(name)
        if index is None:
            if require_complete:
                raise MigrationIncomplete(f"Missing required index {collection}.{name}.")
            if not apply:
                continue
            if "unique" in index_options:
                database[collection].create_index(fields, name=name, unique=True)
            elif "expireAfterSeconds" in index_options:
                database[collection].create_index(fields, name=name, expireAfterSeconds=0)
            else:
                database[collection].create_index(fields, name=name)
            index = database[collection].index_information()[name]
        if index["key"] != fields or any(
            index.get(field) != value for field, value in index_options.items()
        ):
            raise MigrationStateError(f"Incompatible options on index {collection}.{name}.")
    return identities


def main(argv: list[str] | None = None, env: Mapping[str, str] = os.environ) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Create verified additive collections."
    )
    parser.add_argument(
        "--repair-unmanaged",
        action="store_true",
        help="Validate existing OAuth collections that lack options and repair them in place with --apply.",
    )
    args = parser.parse_args(argv)
    try:
        uri, target = migration_target(env)
    except ValueError:
        print(
            "Set the exact database and a valid private hosted migration connection.",
            file=sys.stderr,
        )
        return 2
    try:
        with MongoClient[dict[str, object]](
            uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000, socketTimeoutMS=5000
        ) as client:
            verify_transaction_server(client)
            database = client.get_database(target, write_concern=WriteConcern("majority"))
            identities = migrate(database, apply=args.apply, repair_unmanaged=args.repair_unmanaged)
    except MigrationStateError as exc:
        print(f"database={target} event=migration.failed reason={exc}", file=sys.stderr)
        return 1
    except (PyMongoError, ValueError, KeyError, StopIteration) as exc:
        print(
            f"Phase 2 migration did not finish ({type(exc).__name__}, "
            f"code={getattr(exc, 'code', None)}).",
            file=sys.stderr,
        )
        return 1
    print(json.dumps({"database": target, "collections": identities}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
