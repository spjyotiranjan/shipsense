"""Project membership, resource grants and bounded capability dispatch."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field
from shipsense_domain.models import Contract, Name, Timestamp


class WorkspaceHidden(Exception):
    """Requested project or action is inaccessible."""


class WorkspaceConflict(Exception):
    """The requested command conflicts with current project state."""


Role = Literal["administrator", "reader", "developer", "approver", "auditor"]
ResourceKind = Literal["team", "service", "environment", "serviceAccount"]
Capability = Literal["inventory", "manage", "propose", "approve", "audit"]
CAPABILITIES: dict[str, frozenset[str]] = {
    "administrator": frozenset({"inventory", "manage", "propose", "audit"}),
    "reader": frozenset({"inventory"}),
    "developer": frozenset({"inventory", "propose"}),
    "approver": frozenset({"inventory", "approve"}),
    "auditor": frozenset({"audit"}),
}


class Grant(Contract):
    role: Role
    expires: Timestamp | None = None

    def live(self) -> bool:
        return self.expires is None or self.expires > datetime.now(UTC)

    service: UUID | None = None
    environment: UUID | None = None


class Member(Contract):
    account: UUID
    grants: tuple[Grant, ...]


class Resource(Contract):
    id: UUID = Field(default_factory=uuid4)
    kind: ResourceKind
    name: Name
    production: bool = False
    team: UUID | None = None


class Binding(Contract):
    service: UUID
    environment: UUID
    enabled: bool
    revision: int


class ProjectRecord(Contract):
    id: UUID
    tenant: UUID
    name: Name
    members: tuple[Member, ...]
    resources: tuple[Resource, ...] = ()
    bindings: tuple[Binding, ...] = ()
    team_members: dict[UUID, tuple[UUID, ...]] = Field(default_factory=dict)
    revision: int = 1

    def resource(self, ref: UUID, kind: ResourceKind) -> Resource:
        for item in self.resources:
            if item.id == ref and item.kind == kind:
                return item
        raise WorkspaceHidden()

    def allows(
        self,
        actor: UUID,
        action: Capability,
        service: UUID | None = None,
        environment: UUID | None = None,
    ) -> bool:
        return any(
            grant.live()
            and action in CAPABILITIES[grant.role]
            and (grant.service is None or grant.service == service)
            and (grant.environment is None or grant.environment == environment)
            for member in self.members
            if member.account == actor
            for grant in member.grants
        )

    def require(
        self,
        actor: UUID,
        action: Capability,
        service: UUID | None = None,
        environment: UUID | None = None,
    ) -> None:
        if not self.allows(actor, action, service, environment):
            raise WorkspaceHidden()

    def set_member(self, account: UUID, grants: tuple[Grant, ...]) -> ProjectRecord:
        if len(set(grants)) != len(grants):
            raise WorkspaceConflict()
        for grant in grants:
            if grant.service:
                self.resource(grant.service, "service")
            if grant.environment:
                self.resource(grant.environment, "environment")
            if grant.role == "administrator" and (grant.service or grant.environment):
                raise WorkspaceConflict()
        members = tuple(m for m in self.members if m.account != account)
        if grants:
            members += (Member(account=account, grants=grants),)
        updated = self.model_copy(update={"members": members})
        if not any(updated.allows(m.account, "manage") for m in members):
            raise WorkspaceConflict()
        return updated

    def visible(self, actor: UUID) -> bool:
        return any(g.live() for m in self.members if m.account == actor for g in m.grants)

    def inventory(self, actor: UUID) -> tuple[Resource, ...]:
        if not self.visible(actor):
            raise WorkspaceHidden()
        return tuple(
            r
            for r in self.resources
            if self.allows(
                actor,
                "inventory",
                r.id if r.kind == "service" else None,
                r.id if r.kind == "environment" else None,
            )
            or any(
                g.live() and (g.service == r.id or g.environment == r.id)
                for m in self.members
                if m.account == actor
                for g in m.grants
            )
        )


class ProjectTarget(Contract):
    project: UUID


class Dashboard(Contract):
    kind: Literal["dashboard"]


class Create(Contract):
    kind: Literal["create"]
    name: Name
    request_id: UUID


class Inventory(ProjectTarget):
    kind: Literal["inventory"]


class Members(ProjectTarget):
    kind: Literal["members"]


class Invite(ProjectTarget):
    kind: Literal["invite"]
    account: UUID
    role: Role


class JoinLink(ProjectTarget):
    kind: Literal["rotateLink", "revokeLink"]


class Join(Contract):
    kind: Literal["join"]
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)


class Review(Contract):
    kind: Literal[
        "accept", "decline", "withdraw", "approveRequest", "rejectRequest", "revokeInvite"
    ]
    request: UUID
    role: Role = "reader"


class ChangeMember(ProjectTarget):
    kind: Literal["setGrants"]
    revision: int = Field(ge=1)
    account: UUID
    grants: tuple[Grant, ...] = Field(max_length=32)


class TeamMemberChange(ProjectTarget):
    kind: Literal["setTeamMember"]
    team: UUID
    account: UUID
    active: bool
    revision: int = Field(ge=1)


class AddResource(ProjectTarget):
    kind: Literal["addResource"]
    resource: ResourceKind
    name: Name
    production: bool = False
    team: UUID | None = None


class Timeline(ProjectTarget):
    kind: Literal["audit"]
    correlation: UUID | None = None
    since: Timestamp | None = None
    until: Timestamp | None = None
    before: UUID | None = None
    service: UUID | None = None
    environment: UUID | None = None


class Propose(ProjectTarget):
    kind: Literal["propose"]
    service: UUID
    environment: UUID
    enabled: bool


class DelegateInventory(ProjectTarget):
    kind: Literal["delegateInventory"]
    worker: UUID


class Proposals(ProjectTarget):
    kind: Literal["proposals"]


class ApprovalTarget(ProjectTarget):
    kind: Literal["approveStart", "apply", "declineProposal"]
    proposal: UUID


class Enroll(Contract):
    kind: Literal["enroll"]
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)


class Ceremony(Contract):
    kind: Literal["ceremony"]
    challenge: UUID
    credential: dict[str, object]


ProjectCommand = Annotated[
    Dashboard
    | Create
    | Inventory
    | Members
    | Invite
    | JoinLink
    | Join
    | Review
    | ChangeMember
    | TeamMemberChange
    | AddResource
    | Timeline
    | Propose
    | DelegateInventory
    | Proposals
    | ApprovalTarget
    | Enroll
    | Ceremony,
    Field(discriminator="kind"),
]
