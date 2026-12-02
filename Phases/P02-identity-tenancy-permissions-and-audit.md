# P02 — Identity, tenancy, permissions, and audit

**Current status:** In progress. Update `../PROJECT_STATUS.md` with evidence when it changes.
**Prerequisites:** P01.
**Phase outcome:** denied access never exposes another tenant; all material decisions have correlated audit records.

**2 December 2026 plan review:** [Project administration, connected sign-in and action authorization](../docs/p02-project-access-and-identity-plan.md) proposes project-scoped administration, project invitations and join requests, linked login methods, and stronger runtime acceptance for tool permissions and passkey approvals. See [Decision 0022](../docs/decisions/0022-p02-project-administration-and-account-linking.md) for the accepted design. Implementation and acceptance evidence are tracked in the [project access runtime record](../PROJECT_STATUS.md#p02-project-access-runtime). The checkpoint gates below remain active.

## Purpose and scope

Enforce identity and authorization consistently across the web, API, workers, connectors, and AI tools.

**Included:** Tenant model, sessions, resource permissions, approvals, and audit.
**Critical failure boundary:** No denied tenant or protected object may be exposed through a side channel.

## Overall phase acceptance

- The phase outcome is demonstrated: Denied access never exposes another tenant; all material decisions have correlated audit records.
- Every subphase below satisfies its acceptance criteria and has a linked proof artifact, such as a passing test, screenshot, API contract, decision record, provider receipt, or GitHub/source evidence.
- Permissions, tenant and environment scope, source provenance, freshness, accessible states, audit, and meaningful failure paths are checked wherever the phase touches them.
- The parent phase is marked Complete only after the exit review records reviewer, date, evidence links, unresolved gaps, and any follow-on work.

## Subphases

### P02.1 — Define organizations, projects, teams, services, environments, users, roles, and service accounts

**Status:** In progress. Schema/role foundation is implemented in [`packages/domain`](../packages/domain/README.md), with canonical OpenAPI/TypeScript schemas and [targeted negatives](../packages/domain/tests/test_identity.py). The [bootstrap builder](../packages/domain/src/shipsense_domain/bootstrap.py) prepares the initial tenant state for an explicitly selected active account. Persistent setup, administration routes and authenticated UI are pending. The bounded foundation was accepted through [PR #10](https://github.com/spjyotiranjan/shipsense/pull/10), while full checkpoint exit proof remains pending. See the checkpoint record in `../PROJECT_STATUS.md`.
**Expected result:** Define organizations, projects, teams, services, environments, users, roles, and service accounts.

**Acceptance criteria**

- Entity schemas and role matrix define organization, project, service, environment, team, user, and service-account boundaries with ownership and lifecycle.
- The result can be inspected by another contributor without relying on an unstated local setup or private explanation.
- A representative failure, denial, missing-data, or recovery case is recorded when this subphase handles external data or effects.

**Proof to attach:** Link the implementation or decision, its targeted verification result, and any UI/provider/audit evidence under the checkpoint in `../PROJECT_STATUS.md` and the relevant pull request.

### P02.2 — Implement login/session and token validation across web, API, workers, and provider callbacks

**Status:** In progress. The disabled-by-default [session bridge](../docs/session-bridge.md) implements cookie-only NextAuth handling, bounded expiry, BFF service credentials and canonical authority ports under [Decision 0010](../docs/decisions/0010-p02-session-bridge.md). [Web](../apps/web/tests/session-bridge.test.ts) and [API](../services/api/tests/test_session_bridge.py) tests cover synthetic authority, actual credential interoperability and failure boundaries. The canonical lifecycle/atomic audit contract slice was also accepted and merged in [PR #12](https://github.com/spjyotiranjan/shipsense/pull/12), with [exact-head clearance](https://github.com/spjyotiranjan/shipsense/pull/12#issuecomment-6820359498). An isolated local runtime now connects session issuance, resolution and revoke through FastAPI and Next.js with synthetic sign-in proofs. Default authority is disabled. Real provider/password proof creation, worker/callback isolation and external revocation proof remain pending.
The [local HTTPS runtime](../docs/decisions/0021-p02-existing-hosted-development-connection.md) now starts the real sign-in flows on the configured hosted test database. [Live verification](../PROJECT_STATUS.md#p022-local-hosted-sign-in-restored---30-november-2026) covers provider initiation and signed-out logout. Live account consent, email delivery and checkpoint acceptance are pending.

**Expected result:** Implement login/session and token validation across web, API, workers, and provider callbacks.

**Acceptance criteria**

- Expired, forged, revoked, and wrong-audience credentials fail in web/API/worker callback paths; logout and deprovisioning take effect.
- The result can be inspected by another contributor without relying on an unstated local setup or private explanation.
- A representative failure, denial, missing-data, or recovery case is recorded when this subphase handles external data or effects.

**Proof to attach:** Link the implementation or decision, its targeted verification result, and any UI/provider/audit evidence under the checkpoint in `../PROJECT_STATUS.md` and the relevant pull request.

### P02.3 — Enforce tenant/resource/environment permissions at every API and tool call; test negative cases

**Status:** In progress. The [credential-free scoped gateway](../packages/domain/src/shipsense_domain/scoped_queries.py) exercises deny-before-query for counts/suggestions and rejects untrusted scope and action arguments. Full runtime integration and acceptance remain pending; see the [checkpoint evidence](../PROJECT_STATUS.md#p021p025-credential-free-continuation--28-november-2026).
**Expected result:** Enforce tenant/resource/environment permissions at every API and tool call; test negative cases.

**Acceptance criteria**

- Negative tests deny cross-tenant and cross-environment reads and effects, including AI tool calls, counts, suggestions, and errors.
- The result can be inspected by another contributor without relying on an unstated local setup or private explanation.
- A representative failure, denial, missing-data, or recovery case is recorded when this subphase handles external data or effects.

**Proof to attach:** Link the implementation or decision, its targeted verification result, and any UI/provider/audit evidence under the checkpoint in `../PROJECT_STATUS.md` and the relevant pull request.

### P02.4 — Add policy decisions, separation of duties, expiring approvals, and step-up for sensitive actions

**Status:** In progress. A [deterministic non-production assessment](../packages/domain/src/shipsense_domain/approval_policy.py) binds exact candidate material and trusted assurance inputs, with [synthetic denial tests](../packages/domain/tests/test_approval_policy.py). A supported step-up verifier, durable approval/consumption and runtime/UI proof remain pending.
**Expected result:** Add policy decisions, separation of duties, expiring approvals, and step-up for sensitive actions.

**Acceptance criteria**

- Approval binds to exact version, role, and expiry; proposer self-approval and material-change reuse are rejected with audit reasons.
- The result can be inspected by another contributor without relying on an unstated local setup or private explanation.
- A representative failure, denial, missing-data, or recovery case is recorded when this subphase handles external data or effects.

**Proof to attach:** Link the implementation or decision, its targeted verification result, and any UI/provider/audit evidence under the checkpoint in `../PROJECT_STATUS.md` and the relevant pull request.

### P02.5 — Record immutable-at-application-level audit events; plan tamper evidence and export

**Status:** In progress. The [canonical session transaction contract](../docs/session-bridge.md#verification-and-remaining-gates) requires redacted correlated audit before releasing resolve/revoke success, with [synthetic rollback/race tests](../services/api/tests/test_canonical_sessions.py). This bounded contract slice was accepted and merged through [PR #12](https://github.com/spjyotiranjan/shipsense/pull/12); its merge does not complete P02.5. A disposable MongoDB replica set verified raw transaction rollback and restart persistence for authentication receipts. The application adapter, concurrency proof, tenant reconstruction and archive remain pending. See the [database verification record](../PROJECT_STATUS.md#p022--p025-disposable-mongodb-server-proof--28-november-2026).
**Expected result:** Record immutable-at-application-level audit events; plan tamper evidence and export.

**Acceptance criteria**

- Sensitive reads, policy decisions, approvals, effects, and provider receipts share correlation IDs and can be reconstructed chronologically.
- The result can be inspected by another contributor without relying on an unstated local setup or private explanation.
- A representative failure, denial, missing-data, or recovery case is recorded when this subphase handles external data or effects.

**Proof to attach:** Link the implementation or decision, its targeted verification result, and any UI/provider/audit evidence under the checkpoint in `../PROJECT_STATUS.md` and the relevant pull request.

## Phase review record

- Reviewer and date: _pending_
- Evidence links: _pending_
- Open risks and owner: _pending_
- Decision: _pending_
