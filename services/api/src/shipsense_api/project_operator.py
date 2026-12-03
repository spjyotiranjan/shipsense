"""Offline, scoped project migration, administrator recovery and enrollment grants."""

import argparse
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import Field
from pymongo import MongoClient
from pymongo.client_session import ClientSession
from pymongo.database import Database
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern
from shipsense_domain.models import Contract, HumanPrincipal, IdentityContract

from shipsense_api.mongo_database import migration_target
from shipsense_api.project_access import Binding, Grant, Member, ProjectRecord, Resource
from shipsense_api.project_runtime import CEREMONIES, EVENTS, PROJECTS, SECURITY, digest
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION

LEGACY_TENANTS = "tenant_identities"


class Mapping(Contract):
    tenant: UUID
    project: UUID
    revision: int = Field(ge=1)
    members: tuple[Member, ...]


def migrate(db: Database[dict[str, Any]], tx: ClientSession, mapping: Mapping, apply: bool) -> None:
    old = db[LEGACY_TENANTS].find_one(
        {"_id": str(mapping.tenant), "state.organization.revision": mapping.revision}, session=tx
    )
    if not old:
        raise ValueError("Legacy tenant revision changed")
    state = IdentityContract.model_validate(old["state"])
    source = next(p for p in state.projects if p.id == mapping.project and p.status == "active")
    if state.organization.status != "active":
        raise ValueError("Inactive tenant")
    services = [s for s in state.services if s.project_id == source.id and s.status == "active"]
    teams = {source.owner_team_id, *(s.owner_team_id for s in services)}
    resources = [
        Resource(id=t.id, kind="team", name=t.name)
        for t in state.teams
        if t.id in teams and t.status == "active"
    ]
    resources.extend(
        Resource(id=s.id, kind="service", name=s.name, team=s.owner_team_id) for s in services
    )
    resources.extend(
        Resource(
            id=e.id, kind="environment", name=e.name, production=e.classification == "production"
        )
        for e in state.environments
        if e.project_id == source.id and e.status == "active"
    )
    bindings = tuple(
        Binding(
            service=b.service_id, environment=b.environment_id, enabled=True, revision=b.revision
        )
        for b in state.service_environments
        if b.project_id == source.id and b.status == "active"
    )
    members = mapping.members
    if len(set(m.account for m in members)) != len(members):
        raise ValueError("Duplicate member")
    mapped = {member.account for member in members}
    principal_accounts = {
        principal.id: principal.account_id
        for principal in state.principals
        if isinstance(principal, HumanPrincipal)
        and principal.status == "active"
        and principal.account_id in mapped
    }
    team_members = {
        team: tuple(
            principal_accounts[row.principal_id]
            for row in state.team_memberships
            if row.team_id == team
            and row.status == "active"
            and row.principal_id in principal_accounts
        )
        for team in teams
    }
    project = ProjectRecord(
        id=source.id,
        tenant=mapping.tenant,
        name=source.name,
        resources=tuple(resources),
        bindings=bindings,
        members=members,
        team_members=team_members,
    )
    if not any(project.allows(m.account, "manage") for m in members):
        raise ValueError("Map an active project administrator")
    for member in members:
        project.set_member(member.account, member.grants)
        query = {"_id": str(member.account), "status": "active"}
        accounts = db[ACCOUNT_COLLECTION]
        account = (
            accounts.find_one_and_update(query, {"$inc": {"fence": 1}}, session=tx)
            if apply
            else accounts.find_one(query, session=tx)
        )
        if not member.grants or not account:
            raise ValueError("An active account and grants are required")
    if not apply:
        return
    db[PROJECTS].insert_one(
        {"_id": str(project.id), "data": project.model_dump(mode="json"), "fence": 1}, session=tx
    )
    receipt(
        db,
        tx,
        project,
        "project.migrated",
        {"sourceRevision": mapping.revision, "mapping": digest(mapping.model_dump_json())},
    )


def receipt(
    db: Database[dict[str, Any]],
    tx: ClientSession,
    project: ProjectRecord,
    action: str,
    detail: dict[str, Any],
) -> None:
    db[EVENTS].insert_one(
        {
            "_id": str(uuid4()),
            "tenant": str(project.tenant),
            "project": str(project.id),
            "action": action,
            "actor": "deployment-operator",
            "correlation": str(uuid4()),
            "at": datetime.now(UTC),
            "detail": detail,
        },
        session=tx,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("inventory")
    m = subs.add_parser("migrate")
    m.add_argument("mapping", type=Path)
    m.add_argument("--apply", action="store_true")
    g = subs.add_parser("passkey-grant")
    g.add_argument("account", type=UUID)
    r = subs.add_parser("recover-admin")
    r.add_argument("project", type=UUID)
    r.add_argument("account", type=UUID)
    r.add_argument("--revision", type=int, required=True)
    r.add_argument("--reason", type=str, required=True)
    args = parser.parse_args()
    try:
        uri, database = migration_target(os.environ)
    except ValueError:
        parser.error("Set the exact database and a valid private hosted migration connection.")
    with MongoClient[dict[str, Any]](uri, tz_aware=True, serverSelectionTimeoutMS=5000) as client:
        db = client[database]
        if args.command == "inventory":
            rows = []
            for row in db[LEGACY_TENANTS].find():
                state = IdentityContract.model_validate(row["state"])
                rows.append(
                    {
                        "tenant": str(state.organization.id),
                        "revision": state.organization.revision,
                        "projects": [str(p.id) for p in state.projects],
                        "principals": [p.model_dump(mode="json") for p in state.principals],
                        "legacyGrants": [g.model_dump(mode="json") for g in state.role_grants],
                    }
                )
            print(json.dumps(rows))
            return
        token = None
        with (
            client.start_session() as tx,
            tx.start_transaction(
                read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority")
            ),
        ):
            if args.command == "migrate":
                migrate(
                    db,
                    tx,
                    Mapping.model_validate_json(args.mapping.read_text(encoding="utf-8")),
                    args.apply,
                )
            else:
                if not db[ACCOUNT_COLLECTION].find_one_and_update(
                    {"_id": str(args.account), "status": "active"},
                    {"$inc": {"fence": 1}},
                    session=tx,
                ):
                    raise ValueError("Account unavailable")
                if args.command == "passkey-grant":
                    token = secrets.token_urlsafe(32)
                    db[CEREMONIES].insert_one(
                        {
                            "_id": digest(token),
                            "kind": "operatorGrant",
                            "account": str(args.account),
                            "expires": datetime.now(UTC) + timedelta(minutes=10),
                        },
                        session=tx,
                    )
                    db[SECURITY].insert_one(
                        {
                            "_id": str(uuid4()),
                            "account": str(args.account),
                            "at": datetime.now(UTC),
                            "action": "passkey.grant.issued",
                        },
                        session=tx,
                    )
                else:
                    current = db[PROJECTS].find_one(
                        {"_id": str(args.project), "data.revision": args.revision}, session=tx
                    )
                    if not current or not 1 <= len(args.reason.strip()) <= 200:
                        raise ValueError("Invalid project revision or recovery reason")
                    project = ProjectRecord.model_validate(current["data"])
                    existing = next(
                        (m.grants for m in project.members if m.account == args.account), ()
                    )
                    recovered = project.set_member(
                        args.account, (*existing, Grant(role="administrator"))
                    )
                    data = recovered.model_copy(
                        update={"revision": project.revision + 1}
                    ).model_dump(mode="json")
                    db[PROJECTS].update_one(
                        {"_id": str(project.id)},
                        {"$set": {"data": data}, "$inc": {"fence": 1}},
                        session=tx,
                    )
                    receipt(
                        db,
                        tx,
                        project,
                        "project.adminRecovered",
                        {"account": str(args.account), "reason": args.reason},
                    )
        print(token if token else "Project operation completed.")


if __name__ == "__main__":
    main()
