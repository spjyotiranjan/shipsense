"""Transactional project authority for the workspace and registered tools."""

import asyncio
import hashlib
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4, uuid5

from bson import Int64
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError
from shipsense_domain.sessions import SessionDenied, SessionRecord, handle_digest, resolve_session

from shipsense_api import project_access as a
from shipsense_api.oauth_exchange import IDENTITIES
from shipsense_api.project_access import WorkspaceConflict, WorkspaceHidden
from shipsense_api.session_audit_append import MongoBoundInsert
from shipsense_api.session_bridge import AuthorityUnavailable
from shipsense_api.session_driver_policy import PinnedSessionDriverPolicy
from shipsense_api.session_storage_body import MongoSessionBody
from shipsense_api.session_storage_codec import ACCOUNT_COLLECTION
from shipsense_api.session_storage_transactions import CommitOutcome

PROJECTS = "access_projects"
REQUESTS = "access_requests"
LINKS = "access_links"
EVENTS = "access_events"
PROPOSALS = "access_proposals"
PASSKEYS = "account_passkeys"
CEREMONIES = "account_ceremonies"
INTENTS = "account_method_intents"
SECURITY = "account_security_events"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class ProjectWorkspace:
    def __init__(
        self,
        db: AsyncDatabase[dict[str, object]],
        audit_uuid: UUID,
        project_audit: UUID,
        account_audit: UUID,
    ) -> None:
        self._db = db
        self._policy = PinnedSessionDriverPolicy(db, audit_uuid)
        self._event_ids = {EVENTS: project_audit, SECURITY: account_audit}

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncClientSession]:
        deadline = asyncio.get_running_loop().time() + 2
        async with (
            asyncio.timeout_at(deadline),
            self._policy.open(deadline=deadline, cleanup_limit=0.25) as tx,
        ):
            yield tx
            if (
                await self._policy.commit(tx, deadline=deadline, send_limit=0.5)
                is not CommitOutcome.CONFIRMED_COMMIT
            ):
                raise AuthorityUnavailable()
        if asyncio.get_running_loop().time() >= deadline:
            raise AuthorityUnavailable()

    async def _principal(self, tx: AsyncClientSession, handle: str) -> SessionRecord:
        body = MongoSessionBody(self._db, tx)
        record = await body.session(handle_digest(handle))
        account = await body.account(record.account_id) if record is not None else None
        return resolve_session(record, account, int(time.time()))

    async def _record(
        self, tx: AsyncClientSession, collection: str, row: dict[str, object]
    ) -> None:
        identity = self._event_ids[collection]
        if not await MongoBoundInsert(self._db, identity, collection)(tx, row):
            raise AuthorityUnavailable()

    async def event(
        self,
        tx: AsyncClientSession,
        project: a.ProjectRecord,
        actor: UUID,
        action: str,
        correlation: str,
        **detail: object,
    ) -> None:
        await self._record(
            tx,
            EVENTS,
            {
                "_id": str(uuid4()),
                "tenant": str(project.tenant),
                "project": str(project.id),
                "actor": str(actor),
                "action": action,
                "correlation": correlation,
                "at": datetime.now(UTC),
                "detail": detail,
            },
        )

    async def project(
        self, tx: AsyncClientSession, ref: UUID, actor: UUID | None = None
    ) -> a.ProjectRecord:
        query: dict[str, Any] = {"_id": str(ref)}
        if actor is not None:
            query["data.members.account"] = str(actor)
        row = await self._db[PROJECTS].find_one_and_update(
            query, {"$inc": {"fence": 1}}, session=tx
        )
        if row is None:
            raise WorkspaceHidden()
        project = a.ProjectRecord.model_validate(row["data"])
        if actor is not None and not project.visible(actor):
            raise WorkspaceHidden()
        return project

    async def save(self, tx: AsyncClientSession, project: a.ProjectRecord) -> None:
        data = project.model_copy(update={"revision": project.revision + 1}).model_dump(mode="json")
        changed = await self._db[PROJECTS].update_one(
            {"_id": str(project.id), "data.revision": project.revision},
            {"$set": {"data": data}},
            session=tx,
        )
        if changed.modified_count != 1:
            raise WorkspaceConflict()

    async def active(self, tx: AsyncClientSession, account: UUID) -> None:
        found = await self._db[ACCOUNT_COLLECTION].find_one_and_update(
            {"_id": str(account), "status": "active"}, {"$inc": {"fence": Int64(1)}}, session=tx
        )
        if found is None:
            raise WorkspaceHidden()

    async def run(self, handle: str, cmd: a.ProjectCommand, origin: str) -> dict[str, Any]:
        try:
            async with self.transaction() as tx:
                session = await self._principal(tx, handle)
                actor = session.account_id
                try:
                    result = await self.dispatch(tx, actor, handle, cmd, origin)
                except WorkspaceHidden:
                    # Denials carry no requested foreign project or resource identifiers.
                    await self.security_event(tx, actor, "permission.denied." + cmd.kind)
                    result = None
                until = min(session.idle_expires_at, session.absolute_expires_at)
                if time.time() >= until:
                    raise SessionDenied()
        except DuplicateKeyError:
            raise WorkspaceConflict() from None
        if result is None:
            raise WorkspaceHidden()
        if time.time() >= until:
            raise SessionDenied()
        return result

    async def security_event(self, tx: AsyncClientSession, actor: UUID, action: str) -> None:
        await self._record(
            tx,
            SECURITY,
            {
                "_id": str(uuid4()),
                "account": str(actor),
                "action": action,
                "at": datetime.now(UTC),
            },
        )

    async def dispatch(
        self, tx: AsyncClientSession, actor: UUID, handle: str, cmd: a.ProjectCommand, origin: str
    ) -> dict[str, Any]:
        from shipsense_api.project_approvals import ceremony, govern

        if isinstance(cmd, a.Dashboard):
            profile = await self._db[IDENTITIES].find_one({"_id": str(actor)}, session=tx)
            if profile is None:
                raise SessionDenied()
            projects = []
            async for row in (
                self._db[PROJECTS]
                .find(
                    {"data.members.account": str(actor)},
                    {"data.name": 1, "data.members": 1},
                    session=tx,
                )
                .sort("_id", 1)
            ):
                data = row["data"]
                if not isinstance(data, dict):
                    raise WorkspaceConflict()
                member = next(
                    a.Member.model_validate(item)
                    for item in data["members"]
                    if item["account"] == str(actor)
                )
                if any(grant.live() for grant in member.grants):
                    projects.append({"id": row["_id"], "name": data["name"]})
                if len(projects) > 100:
                    raise WorkspaceConflict()
            requests = (
                await self._db[REQUESTS]
                .find({"account": str(actor)}, session=tx)
                .sort("at", -1)
                .limit(100)
                .to_list()
            )
            await self.security_event(tx, actor, "workspace.open")
            return {
                "account": str(actor),
                "name": profile["full_name"],
                "projects": projects,
                "requests": [self.request_view(row) for row in requests],
            }
        if isinstance(cmd, a.Create):
            ref = uuid5(actor, str(cmd.request_id))
            existing = await self._db[PROJECTS].find_one({"_id": str(ref)}, session=tx)
            if existing:
                project = await self.project(tx, ref, actor)
                if project.name != cmd.name:
                    raise WorkspaceConflict()
            else:
                project = a.ProjectRecord(
                    id=ref,
                    tenant=uuid4(),
                    name=cmd.name,
                    members=(a.Member(account=actor, grants=(a.Grant(role="administrator"),)),),
                )
                await self._db[PROJECTS].insert_one(
                    {"_id": str(ref), "fence": 1, "data": project.model_dump(mode="json")},
                    session=tx,
                )
                await self.event(tx, project, actor, "project.create", str(cmd.request_id))
            return {"project": str(ref)}
        if isinstance(cmd, a.Join):
            link = await self._db[LINKS].find_one(
                {"digest": digest(cmd.token), "expires": {"$gt": datetime.now(UTC)}}, session=tx
            )
            if link is None:
                raise WorkspaceHidden()
            project = await self.project(tx, UUID(str(link["_id"])))
            return await self.open_request(tx, project, actor, actor, "request", "reader")
        if isinstance(cmd, a.Review):
            return await self.review(tx, actor, cmd)
        if isinstance(cmd, (a.Enroll, a.Ceremony)):
            return await ceremony(self, tx, actor, handle, cmd, origin)
        project = await self.project(tx, cmd.project, actor)
        correlation = str(uuid4())
        if isinstance(cmd, a.DelegateInventory):
            from shipsense_api.reference_access import delegate

            return await delegate(self, tx, project, actor, cmd.worker, digest(handle))
        if isinstance(cmd, a.TeamMemberChange):
            project.require(actor, "manage")
            if cmd.revision != project.revision:
                raise WorkspaceConflict()
            project.resource(cmd.team, "team")
            if not project.visible(cmd.account):
                raise WorkspaceHidden()
            await self.active(tx, cmd.account)
            previous = tuple(
                account
                for account in project.team_members.get(cmd.team, ())
                if account != cmd.account
            )
            members = (*previous, cmd.account) if cmd.active else previous
            # A team roster is organizational metadata. It grants no project or resource permissions.
            await self.save(
                tx,
                project.model_copy(
                    update={"team_members": project.team_members | {cmd.team: members}}
                ),
            )
            await self.event(
                tx,
                project,
                actor,
                "team.membership",
                correlation,
                team=str(cmd.team),
                account=str(cmd.account),
                active=cmd.active,
            )
            return {}
        if isinstance(cmd, a.Inventory):
            data = {
                "name": project.name,
                "manage": project.allows(actor, "manage"),
                "audit": project.allows(actor, "audit"),
                "project": str(project.id),
                "resources": [r.model_dump(mode="json") for r in project.inventory(actor)],
                "bindings": [
                    b.model_dump(mode="json")
                    for b in project.bindings
                    if project.allows(actor, "inventory", b.service, b.environment)
                ],
            }
        elif isinstance(cmd, a.Timeline):
            project.require(actor, "audit", cmd.service, cmd.environment)
            query: dict[str, Any] = {"tenant": str(project.tenant), "project": str(project.id)}
            for key, value in (
                ("correlation", cmd.correlation),
                ("detail.service", cmd.service),
                ("detail.environment", cmd.environment),
            ):
                if value:
                    query[key] = str(value)
            if cmd.since or cmd.until:
                query["at"] = {k: v for k, v in (("$gte", cmd.since), ("$lte", cmd.until)) if v}
            if cmd.before:
                cursor = await self._db[EVENTS].find_one(
                    {**query, "_id": str(cmd.before)}, session=tx
                )
                if not cursor:
                    raise WorkspaceHidden()
                query["$or"] = [
                    {"at": {"$lt": cursor["at"]}},
                    {"at": cursor["at"], "_id": {"$lt": cursor["_id"]}},
                ]
            events = (
                await self._db[EVENTS]
                .find(query, session=tx)
                .sort([("at", -1), ("_id", -1)])
                .limit(51)
                .to_list()
            )
            data = {
                "events": events[:50],
                "before": events[49]["_id"] if len(events) > 50 else None,
            }
        elif isinstance(cmd, (a.Propose, a.Proposals, a.ApprovalTarget)):
            return await govern(self, tx, project, actor, handle, cmd, origin)
        else:
            project.require(actor, "manage")
            if isinstance(cmd, a.Members):
                rows = (
                    await self._db[REQUESTS]
                    .find({"project": str(project.id), "state": "pending"}, session=tx)
                    .limit(200)
                    .to_list()
                )
                data = {
                    "revision": project.revision,
                    "members": [m.model_dump(mode="json") for m in project.members],
                    "teamMembers": {
                        str(k): [str(account) for account in v if project.visible(account)]
                        for k, v in project.team_members.items()
                    },
                    "requests": [self.request_view(row) for row in rows],
                }
            elif isinstance(cmd, a.Invite):
                await self.active(tx, cmd.account)
                return await self.open_request(tx, project, actor, cmd.account, "invite", cmd.role)
            elif isinstance(cmd, a.JoinLink):
                await self._db[LINKS].delete_one({"_id": str(project.id)}, session=tx)
                data = {}
                if cmd.kind == "rotateLink":
                    token = secrets.token_urlsafe(32)
                    await self._db[LINKS].insert_one(
                        {
                            "_id": str(project.id),
                            "digest": digest(token),
                            "expires": datetime.now(UTC) + timedelta(days=7),
                        },
                        session=tx,
                    )
                    data = {"token": token}
            elif isinstance(cmd, a.ChangeMember):
                if cmd.revision != project.revision:
                    raise WorkspaceConflict()
                if not any(m.account == cmd.account for m in project.members):
                    raise WorkspaceHidden()
                changed = project.set_member(cmd.account, cmd.grants)
                admins = [
                    str(m.account) for m in changed.members if changed.allows(m.account, "manage")
                ]
                if not await self._db[ACCOUNT_COLLECTION].find_one_and_update(
                    {"_id": {"$in": admins}, "status": "active"},
                    {"$inc": {"fence": Int64(1)}},
                    session=tx,
                ):
                    raise WorkspaceConflict()
                if not cmd.grants:
                    changed = changed.model_copy(
                        update={
                            "team_members": {
                                team: tuple(
                                    account for account in accounts if account != cmd.account
                                )
                                for team, accounts in changed.team_members.items()
                            }
                        }
                    )
                await self.save(tx, changed)
                await self.event(
                    tx,
                    project,
                    actor,
                    "member.grants",
                    correlation,
                    account=str(cmd.account),
                    grants=[g.model_dump(mode="json") for g in cmd.grants],
                )
                return {}
            else:
                if cmd.team:
                    project.resource(cmd.team, "team")
                if cmd.production and cmd.resource != "environment":
                    raise WorkspaceConflict()
                if any(
                    r.kind == cmd.resource and r.name.casefold() == cmd.name.casefold()
                    for r in project.resources
                ):
                    raise WorkspaceConflict()
                resource = a.Resource(
                    kind=cmd.resource, name=cmd.name, production=cmd.production, team=cmd.team
                )
                await self.save(
                    tx, project.model_copy(update={"resources": (*project.resources, resource)})
                )
                data = {"resource": str(resource.id)}
        await self.event(tx, project, actor, cmd.kind, correlation)
        return data

    @staticmethod
    def request_view(row: dict[str, Any]) -> dict[str, Any]:
        view = {
            k: row[k]
            for k in ("_id", "project", "name", "account", "kind", "role", "state", "expires")
        }
        if row["state"] == "pending" and row["expires"] <= datetime.now(UTC):
            view["state"] = "expired"
        return view

    async def open_request(
        self,
        tx: AsyncClientSession,
        project: a.ProjectRecord,
        actor: UUID,
        target: UUID,
        kind: str,
        role: a.Role,
    ) -> dict[str, Any]:
        if any(m.account == target for m in project.members):
            raise WorkspaceConflict()
        now = datetime.now(UTC)
        query = {
            "project": str(project.id),
            "account": str(target),
            "kind": kind,
            "state": "pending",
        }
        await self._db[REQUESTS].update_many(
            {**query, "expires": {"$lte": now}}, {"$set": {"state": "expired"}}, session=tx
        )
        existing = await self._db[REQUESTS].find_one(query, session=tx)
        if existing:
            if existing["role"] != role:
                raise WorkspaceConflict()
            return {"request": existing["_id"]}
        ref = str(uuid4())
        await self._db[REQUESTS].insert_one(
            {
                **query,
                "_id": ref,
                "name": project.name,
                "issuer": str(actor),
                "role": role,
                "at": now,
                "expires": now + timedelta(days=7),
            },
            session=tx,
        )
        await self.event(tx, project, actor, kind + ".opened", ref, target=str(target), role=role)
        return {"request": ref}

    async def review(self, tx: AsyncClientSession, actor: UUID, cmd: a.Review) -> dict[str, Any]:
        own = cmd.kind in ("accept", "decline", "withdraw")
        query = {"_id": str(cmd.request)}
        if own:
            query["account"] = str(actor)
        row = await self._db[REQUESTS].find_one(query, session=tx)
        if row is None:
            raise WorkspaceHidden()
        project = await self.project(tx, UUID(str(row["project"])), None if own else actor)
        if not own:
            project.require(actor, "manage")
        expected = "invite" if cmd.kind in ("accept", "decline", "revokeInvite") else "request"
        if row["kind"] != expected:
            raise WorkspaceHidden()
        if row["state"] == cmd.kind:
            return {"state": cmd.kind}
        if (
            row["state"] != "pending"
            or not isinstance(row["expires"], datetime)
            or row["expires"] <= datetime.now(UTC)
        ):
            raise WorkspaceConflict()
        target = UUID(str(row["account"]))
        if cmd.kind in ("accept", "approveRequest"):
            await self.active(tx, target)
            if cmd.kind == "accept":
                issuer = UUID(str(row["issuer"]))
                await self.active(tx, issuer)
                project.require(issuer, "manage")
            if any(m.account == target for m in project.members):
                raise WorkspaceConflict()
            grant = a.Grant.model_validate(
                {"role": row["role"] if cmd.kind == "accept" else cmd.role}
            )
            await self.save(tx, project.set_member(target, (grant,)))
            await self._db[REQUESTS].update_many(
                {
                    "project": str(project.id),
                    "account": str(target),
                    "state": "pending",
                    "_id": {"$ne": row["_id"]},
                },
                {"$set": {"state": "superseded"}},
                session=tx,
            )
        await self._db[REQUESTS].update_one(query, {"$set": {"state": cmd.kind}}, session=tx)
        await self.event(
            tx,
            project,
            actor,
            cmd.kind,
            str(cmd.request),
            target=str(target),
            role=row["role"] if expected == "invite" else cmd.role,
        )
        return {"state": cmd.kind}
