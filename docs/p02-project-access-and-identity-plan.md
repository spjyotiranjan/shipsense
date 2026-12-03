# Phase 2 completion plan

**Date:** 2 December 2026

**Status:** Approved for implementation. See [verification and open acceptance items](../PROJECT_STATUS.md#p02-project-access-runtime) and [local setup](developer-setup.md#project-access-and-passkey-testing).

The workspace uses project-scoped administration, invitations, join requests, linked sign-in methods, passkey approval and project audit. The offline operator tool reads legacy tenant records for a reviewed migration mapping. Use the [project status](../PROJECT_STATUS.md) for recorded verification and the [phase file](../Phases/P02-identity-tenancy-permissions-and-audit.md) for checkpoint acceptance.

## P02.1 Project administration and membership

Use the tenant as a data isolation boundary. The project owns its memberships, teams, resources, and grants. A person can administer Project A, be a member of Project B, and have no access to Project C. Record who invited or approved a member in audit. Changing an administrator leaves the project's other memberships attached to the project.

| Actor                 | Actions within their authority                                                                                                                                                                                   |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Signed-in user        | Create a project under the proposed self-service rule, accept or decline an invitation for their account, request access from a private join link, and withdraw their own pending requests.                      |
| Project member        | Open joined projects and perform the actions allowed by their project, service, or environment grants.                                                                                                           |
| Project administrator | Manage that project's members, teams, and resource grants. Invite existing accounts, review join requests, and delegate project administration to another active human member.                                   |
| Project approver      | Review and approve someone else's eligible proposal for an exact authorized scope after passkey confirmation. A person can have both administrator and approver grants, with the same separation-of-duties rule. |

- **Creation.** Propose a self-service Create project flow for verified active users. Create the isolation container, first project, first membership, exact project administrator grant, and audit entry together. Existing tenants with multiple projects retain their structure. Creating a project grants authority over that new project only. Project administrators can delegate administration within their project. Each active project must retain at least one eligible human administrator, including during concurrent removal, suspension, or revocation.
- **Invitation.** An administrator enters an existing user's exact account reference and selects a delegable role. The recipient sees an in-app invitation. Only that active account can accept it. An administrator can withdraw it. Reject expired or revoked invitations and duplicate memberships. The invite is a route to membership with explicit recipient acceptance.
- **Join request.** An administrator can share a private, revocable join link. It opens a minimal join page for signed-in users and grants no project data access. A user submits a request, follows its status, or withdraws it. A current administrator of that project can approve with an allowed role or decline. Use one pending request per account/project and handle double approvals and invite/request races atomically. Rotating a link prevents new requests with that link. Existing requests still require an administrator's decision.
- **Service accounts.** Keep project-scoped nonhuman identities in the domain model. They can receive explicitly allowed nonhuman grants. Human administration, membership invitations, and approval require active human accounts.
- **Migration.** Inventory legacy tenant-wide grants before changing them. Dry-run an owner-reviewed mapping from each relevant account and grant to exact project memberships and roles. Preserve account, tenant, and project IDs and historical audit records. Hold ambiguous grants for explicit review and fail closed on affected administration paths. Verify every active project retains an eligible administrator before cutover. Keep a documented project-scoped operator recovery path for an unavailable last administrator.

**Acceptance.** An administrator can invite, approve, decline, and delegate within Project A. A second administrator can manage it independently. A pending requester sees their own status without seeing protected project data. A person can hold different roles in two projects, including projects sharing a tenant. Direct URLs, APIs and stale sessions cannot expand access. Confirm the two-administrator removal race and the migration dry run in addition to the browser flow.

## P02.2 Connected sign-in methods

Add **Account → Sign-in methods** after login. Display which of Google, GitHub, and email/password are connected to the signed-in account. Give users states for starting, cancelling, confirming, and retrying the connection. Passwords use the account's canonical verified email.

1. Require recent reauthentication through an existing sign-in method. Start a short-lived, one-use intent bound to the canonical account, current session, requested method, and purpose. Use the existing provider validation for Google and GitHub, including state and PKCE and Google's nonce. Use Azure mailbox verification for adding a password, with confirmation in the originating browser. Make the user confirm the proof against the account they are currently using.
2. Commit the binding or credential, authentication epoch change, and redacted audit record in one transaction. Reject expired or replayed intents, session or account substitution, wrong method, and provider identities already bound to another account. Keep the account ID, canonical email, project memberships, and roles stable. An ordinary signed-out login with an unlinked method still rejects a matching-email collision.
3. Let users remove a connected method after fresh proof of a remaining usable method. Enforce the last-method rule under concurrent removals. The proposed session behavior is to invalidate pre-change sessions after add/remove and require a fresh login. Keep the existing sign-in, verification, reset, and sign-out paths available through the usual browser entry points.

**Acceptance.** One account signs in with Google, links GitHub, adds a verified password, and returns to the same projects and roles through each method. Check session invalidation, cancellation, duplicate binding, password email delivery, and two unlink attempts racing against the last-method rule. Record full browser sign-out and reset acceptance where still outstanding. Confirm identity and membership continuity after a service restart.

## P02.3 Authorize every API and tool invocation

FastAPI owns authorization. For each protected action, resolve the current account and session, exact tenant/project and resource ancestry, required action, and current role or grant before retrieval. The Next.js layer uses the existing signed, audience-scoped server credentials. Browser input, tool arguments, and model output supply requests for validation. The server resolves trusted action, scope, and grant facts.

- Register each tool with a typed input and a known capability. Validate the request against its registered action and authenticated project scope on every invocation. Check current provider authority and evidence freshness where relevant. Repeat the relevant checks immediately before effects. Return only authorized fields and results, including for lists, counts, suggestions, pagination, and errors. Fail closed when current authority or the required audit append is unavailable.
- Wire one real read-only project inventory tool into the product path to prove the guard is exercised. Route governed tool actions through the same approval and apply policy as browser actions. Use a shared check with enforced entry points for browser, API, and tools. A passkey is required where the action policy calls for step-up.
- Keep the existing narrow worker delegation and signed GitHub webhook reference requirements under review. The webhook is separate from GitHub login. The plan does not extend them to a general-purpose API, worker SDK, or credential program.

**Acceptance.** The same protected resource is consistently allowed or hidden across the workspace, API and tool dispatcher. Test a sibling project in the same tenant, a second tenant, wrong environment, revoked grants, forged tool inputs, stale provider authority, and expiry between decision and effect. Verify denied results and actions cannot be inferred from response bodies, counts, or error details.

## P02.4 Secure approvals and passkeys

Ship one real governed change to a ShipSense-owned non-production service/environment binding. Use the existing deterministic policy logic and add an approvals inbox, detail view, responsible actor, and exact change preview. Show pending, applied, declined, expired, and superseded outcomes with an audit link. Require an independently authorized human approver.

- Verify WebAuthn against a configured trusted HTTPS origin and relying-party ID. Require authenticator user verification. Start with the existing one-use operator grant for the first enrollment. Store credential public material and safe references. Keep browser and BFF authority separate, and protect service connections and secrets in deployed environments. Record a working local HTTPS passkey setup for owner acceptance. [WebAuthn specification](https://www.w3.org/TR/webauthn-3/)
- Use an expiring, one-use challenge bound to the account, active session, project, action, and proposal digest. Bind approval to the proposer, independent approver, exact target/resource revision, policy version, and expiry. An alternate sign-in method for the same account still identifies the same actor.
- Before applying, recheck authorization, passkey assurance, expiry, policy, and target state. Persist the effect, approval consumption, and related audit record together. Handling duplicate or concurrent requests must produce at most one effect.

**Acceptance.** One account proposes and a second one approves with a passkey, then the change applies once. Exercise self-approval, wrong scope, wrong origin, absent user verification, expired or replayed challenges, revocation before apply, changed proposal material, and concurrent apply.

## P02.5 Audit and phase exit

Extend the current project audit view to cover invitations, access reviews, role changes, sign-in method changes, permission decisions, approval attempts, and the governed change. Keep account security events private to their authorized audience. Project records include redacted actor/action/scope and a correlation reference. Order project timelines consistently and support scope/time filters and bounded pagination. Keep audit writes atomic with protected changes. Document the tamper-evidence and private export design for this phase. Export implementation belongs to the later lifecycle phase.

**Acceptance.** Reconstruct one governed change from proposal through policy, approval, application, and outcome. See project membership decisions in the same project and fail closed on unauthorized audit reads and audit write failure. Use two separately authorized accounts in the normal website and verify persistence and denied access in the API, workspace, and tool surface. Record each checkpoint's direct evidence, required CI, independent final-revision review, and owner browser acceptance before closing P02.

## Review decisions and delivery order

| Review item                | Proposed default                                                                                                                            |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| Who creates projects       | Active users create new isolated projects. Existing shared tenants keep their project structure and need explicit mapping during migration. |
| How people join            | Admin invites require recipient acceptance. Private project links allow a join request, with access granted by a project admin's approval.  |
| Account credential changes | Require recent proof, preserve the account ID and project grants, and ask for a fresh login after a change.                                 |
| Passkey enrollment         | Keep the one-use first-enrollment operator grant and use trusted HTTPS for WebAuthn acceptance.                                             |
| Worker and webhook scope   | Retain the current bounded reference tests pending review of whether either should move to a later phase.                                   |

Implement project creation, membership, and migration first. Then deliver linked sign-in methods and consistent API/tool authorization. Build passkey-backed approvals on those permissions. Add audit evidence as each flow lands and close with the complete two-account browser review. Use the [backend plan](backend-implementation/p02-identity-tenancy-permissions-and-audit.md) and [web plan](web-implementation/p02-identity-tenancy-permissions-and-audit.md) for the technical work.
