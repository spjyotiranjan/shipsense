# ShipSense project status

## P02 project access runtime

**2 December 2026 — In review.** Decision 0022 was approved for implementation. The normal workspace now creates projects, manages project administrators and scoped grants, supports invitations and private join requests, and exposes the guarded inventory, passkey approvals and project audit. The account page connects and removes sign-in methods on the canonical account. Both API references publish the new operations.

The additive storage migration ran against the authorized `shipsense-p02-test` database. The read-only inventory found two legacy tenants, one with an existing project. The proposed project mapping passed validation with the original IDs, exact environment scope and grant expirations. Its data cutover awaits owner review.

[Decision 0023](docs/decisions/0023-mongodb-database-selection.md) uses the exact `SHIPSENSE_MONGODB_DATABASE` value for readiness, Phase 2, and setup tools. The additive migration, live hosted adapter reads, and all five disposable integration tests passed using `shipsense-temp`.

[Decision 0024](docs/decisions/0024-console-logging-and-database-preflight.md) adds safe console diagnostics and shared local database initialization at API startup. The existing OAuth records in `shipsense-local` passed schema validation and the migration applied the expected validators and indexes in place. The restarted API passed preflight and the running web app initiated Google sign-in against that database.

The [disposable replica-set tests](services/api/tests/test_project_runtime.py) cover project isolation, concurrent administrator changes, mailbox-proof linking and session invalidation, WebAuthn approval and correlated apply, and reference integration boundaries. All five transactional checks passed on MongoDB 8.0.34. Chrome reached the real Google and GitHub sign-in pages from the normal ShipSense browser entry point. The Next.js and FastAPI Swagger pages both responded with HTTP 200. The owner browser journey with the real OAuth accounts, Azure delivery, and an HTTPS authenticator remains an acceptance gate, along with current-revision remote CI and independent review.

The project workspace supersedes the original tenant administration UI, API routes, and bootstrap command. New database setup provisions the project schema. The offline operator tool still reads legacy tenant records for the owner-reviewed migration.



**As of:** 13 November 2026 (Asia/Kolkata). **P01: Complete; P02: In review.** All five repository-foundation checkpoints are accepted. The P01 completion record was included in [PR #9](https://github.com/spjyotiranjan/shipsense/pull/9) before merging #7 → #8 → #9, as requested by the project owner. Implementation acceptance and merged-result verification are separate facts.

P01.1/P01.2 and credential-free diagnostics landed through PRs #4–#6. Historical local-core head `c441de1` and readiness head `9427964` received independent exact-SHA clearance in [#7](https://github.com/spjyotiranjan/shipsense/pull/7#issuecomment-6742197893) and [#8](https://github.com/spjyotiranjan/shipsense/pull/8#issuecomment-6744104125). [Grace cleared the integrated implementation at `a9c4cd6`](https://github.com/spjyotiranjan/shipsense/pull/9#issuecomment-6783173462). The subsequent workflow/documentation revision `b8d4ff3` passed local quality/contracts, 30 API + 8 shared-core + 5 lifecycle + 7 web tests, no-effect queue checks, actual API/built-web/browser stop/retry/recovery and deliberate drift/upstream failure/recovery. All four exact-head [Quality](https://github.com/spjyotiranjan/shipsense/actions/runs/42932721389) / [Integration](https://github.com/spjyotiranjan/shipsense/actions/runs/42932721309) PR/push runs passed. Application/build inputs are unchanged from the reviewed implementation. The owner explicitly waived a further Grace pass for that bounded revision; the present owner-requested solo closeout changes documentation only. Patrick accepted the evidence on 11 November; no new Grace verdict is claimed.

[Decision 0007](docs/decisions/0007-local-foundation-dependencies.md#integration-tests-without-a-hosted-verification-gate--11-november-2026) removes separate hosted-verification results and environment approval from acceptance. Existing opt-in integration tests retain private hosted connection support. Actual local hosted proof at `a9c4cd6` covered scoped MongoDB reads, authenticated R2 metadata, anonymous/wrong-key rejection, readiness and API/web/browser recovery. It does not establish a full bucket-policy audit or production parity. [Decision 0008](docs/decisions/0008-checkpoint-development-workflow.md) governs checkpoint tracking; no development Jira administration is required.

**Remaining constraints:** The development minimatch advisory and Starlette/httpx deprecation remain disclosed. The queue is bounded, same-process and has no provider effects. Production profiles remain refused. P02 must validate the accepted NextAuth sign-in/session design and implement live identity/tenancy/permissions; reference-runtime validation remains required before provider integration demonstrations. Central India/Atlas tier, residency, latency, itemized forecast, budgets/quotas and owner spending approval remain mandatory before paid provisioning. R2 retention is resolved before live evidence ingestion; model selection remains P12. These are unverified follow-on requirements, not proof supplied by P01 completion. No new infrastructure, provider writes, production deployment or spend is authorized.

| Phase | Status | Completion evidence / current gap |
| --- | --- | --- |
| P00 Scope and technical decisions | Complete | P00.1–P00.6 acceptance recorded in `Phases/P00-scope-and-technical-decisions.md`; accepted baseline in `docs/decisions/0001-release-1-scope.md` and `0002-architecture-baseline.md`. Historical P00 planning acceptance is preserved; development now uses checkpoints under Decision 0008. P01 validates region and forecast before paid provisioning. |
| P01 Repository foundation | Complete | P01.1–P01.5 accepted on 11 November 2026. [Foundation #4](https://github.com/spjyotiranjan/shipsense/pull/4), [quality #5](https://github.com/spjyotiranjan/shipsense/pull/5), [diagnostics #6](https://github.com/spjyotiranjan/shipsense/pull/6), [historical core #7](https://github.com/spjyotiranjan/shipsense/pull/7), [historical readiness #8](https://github.com/spjyotiranjan/shipsense/pull/8), and [hosted configuration/integration #9](https://github.com/spjyotiranjan/shipsense/pull/9). Completion documentation is on #9 before stack merge; landing verification remains separate. [Exit review and follow-on gates](Phases/P01-repository-and-developer-foundation.md#phase-review-record). |
| P02 Identity, tenancy, permissions, audit | In review | [Runtime implementation and evidence](#p02-project-access-runtime). Owner browser acceptance, current-revision CI and independent review remain open. |
| P03 Data, events, evidence | Not started | P02 required |
| P04 Catalog and web experience | Not started | P03 required |
| P05 GitHub, Actions, Jira | Not started | P03–P04 required |
| P06 Azure/Vercel deployments, observability | Not started | P03–P05 required |
| P07 Connector continuity | Not started | P05–P06 required |
| P08 Incidents | Not started | P05–P07 required |
| P09 AI copilot | Not started | P02–P08 required |
| P10 AI investigator | Not started | P09 required |
| P11 Governed remediation | Not started | P02, P05, P10 required |
| P12 Replay and evaluation | Not started | P09–P11 required |
| P13 Release 1 readiness | Not started | P01–P12 required |
| P14 Jenkins and Kubernetes/Argo | Not started | P13 required |
| P15 Remaining managed deployments | Not started | P13 and shared contracts required |
| P16 Security and advanced delivery | Not started | P11, P15 required |
| P17 Engineering intelligence | Not started | P13–P16 required |
| P18 Enterprise governance and resilience | Not started | P02, P07, P13 required |
| P19 Full-product validation | Not started | P14–P18 required |


Update this table only with dated concrete evidence. See the [P01 phase record](Phases/P01-repository-and-developer-foundation.md#phase-review-record) for checkpoint acceptance.

## P02 checkpoint record — 13 November 2026

P02.1 starts with strict organization/project/team/service/environment/principal/grant schemas, ownership and lifecycle validation, a conservative exact-scope role matrix, canonical generated contracts and fail-closed authorization/audit ports. [Implementation boundaries and role matrix](packages/domain/README.md), [domain tests](packages/domain/tests/test_identity.py) and [public route inventory test](services/api/tests/test_identity_contract.py) make the slice inspectable. Domain schemas are public documentation only; no domain endpoint is exposed. The [backend](docs/backend-implementation/p02-identity-tenancy-permissions-and-audit.md) and [web](docs/web-implementation/p02-identity-tenancy-permissions-and-audit.md) plans and [Decision 0009](docs/decisions/0009-p02-sign-in-methods.md) accompany the first implementation change.

Local proof for this slice: frozen bootstrap, `npm run quality`, `npm run test:unit` (63 Python and 7 web tests, including 19 new domain tests and the new API contract/inventory test), `npm run build` (web plus all four Python distributions), and `npm run test:smoke` (actual API/built-web/browser success, outage and recovery). Both maintained quality/integration rejection-and-recovery scripts passed. Maintained tests are linked above; disposable logs remain outside the repository. The existing development-tool minimatch advisory remains disclosed (`npm audit` reports seven moderate affected package entries with the unchanged JavaScript lockfile); no runtime dependency upgrade is included.

The P02.1 foundation slice was accepted in [PR #10](https://github.com/spjyotiranjan/shipsense/pull/10); the full checkpoint remains In progress: no persistent bootstrap/migration, real transaction/concurrency proof or administration UI is claimed. P02.2–P02.5 remain incomplete. Pure synthetic authority/audit tests establish contract behavior only; they do not establish authentication, persistent revocation, durable audit or actual provider/tool/worker isolation. Provider/session/library validation, supported step-up and authorized non-production writes remain explicit gates. No remote persistence writes, provider effects, infrastructure or spending are authorized by this change.

P02.2 now includes a disabled-by-default [session bridge](docs/session-bridge.md), governed by accepted [Decision 0010](docs/decisions/0010-p02-session-bridge.md). Cookie-only NextAuth handling bounds encrypted/public/cookie expiry; separate RS256 BFF credentials authenticate canonical resolve/revoke ports. Runtime authority remains unavailable, and the accessible sign-in page discloses this state and unconfirmed server sign-out. [Web security tests](apps/web/tests/session-bridge.test.ts) and [API security tests](services/api/tests/test_session_bridge.py) cover real encryption/signatures, Node/Python interoperability, key rotation, strict negative cases, outage, correlation and synthetic revocation. This bridge slice was accepted and merged in [PR #11](https://github.com/spjyotiranjan/shipsense/pull/11); its merge does not complete P02.2. No real login, durable session storage/audit, account matching, worker/provider callback delivery or P02.2 completion is claimed.


The bounded P02.2/P02.5 slice accepted and merged in [PR #12](https://github.com/spjyotiranjan/shipsense/pull/12) adds [canonical session lifecycle and atomic audit contracts](docs/session-bridge.md#verification-and-remaining-gates), under [Decision 0011](docs/decisions/0011-p02-canonical-session-lifecycle.md). [Maintained tests](services/api/tests/test_canonical_sessions.py) verify strict records, fixed deadlines, account state/epoch, idempotent revocation, equal denials, redaction, audit/commit rollback and synthetic fenced races. Runtime authority stays unavailable. This is synthetic contract proof only; authorized durable storage, actual database transaction/concurrency/restart proof and tenant audit reconstruction remain unmet. [Grace cleared exact head `08c16a0`](https://github.com/spjyotiranjan/shipsense/pull/12#issuecomment-6820359498), and the bounded slice was accepted on 12 November. PR #12 merged on 12 November as `a13d06b`; its merged tree matches the accepted head exactly. P02.2 and P02.5 remain incomplete.

Local proof for the canonical contract slice: `npm run quality` (including canonical OpenAPI/TypeScript drift), `npm run test:unit` (81 Python and 15 web tests, including 11 new lifecycle tests), `npm run build` (web and four Python distributions), and actual credential-free API/built-web/browser `npm run test:smoke` passed. Queue diagnostics reported zero effects. Dependencies and public contracts are unchanged. The existing development minimatch advisory and Starlette/httpx deprecation remain disclosed.

Maintained `scripts/verify-quality-gates.py` and `scripts/verify-integration-gates.py` also passed: independent quality/contract rejection and restoration, stopped-upstream rejection, and fresh built-browser recovery. These credential-free results do not prove hosted authentication or persistence.

### P02.2 / P02.5 bounded follow-on — 27 November 2026

The [canonical authority](services/api/src/shipsense_api/session_authority.py) rechecks expiry after confirmed commit, including for direct callers. The [synthetic transaction cases](services/api/tests/test_canonical_sessions.py) cover idle and absolute expiry at release, lost commit acknowledgement and cancellation with a receipt already present. They do not establish database atomicity, process isolation, restart durability or cancellation deadlines. Runtime authority remains disabled. The [adapter and activation sequence](docs/session-bridge.md#durable-adapter-and-activation-sequence) records the pinned driver's implicit retry gate and remaining provider/account-matching and operator approvals. Both checkpoints are still in progress; independent review and acceptance of this slice are pending.

Local proof: `npm run quality` (including OpenAPI/TypeScript drift), `npm run test:unit` (84 Python and 15 web tests; queue reported zero effects), `npm run build`, and credential-free `npm run test:smoke` passed.

### P02.1–P02.5 credential-free continuation — 28 November 2026

The checkpoints below are implementation evidence in the same regular [PR #14](https://github.com/spjyotiranjan/shipsense/pull/14), not acceptance or merge records. Prior exact-head clearance does not carry forward to a changed head.

| Checkpoint | Added behavior and maintained proof | Still required |
| --- | --- | --- |
| P02.1 | [Subject-first matching](packages/domain/src/shipsense_domain/account_matching.py) preserves the separation of provider subjects and email collision keys. [Tests](packages/domain/tests/test_account_matching.py) deny matching-email auto-link and changed/suspended bindings. | Fenced persistent identity and bootstrap, migrations/admin UI, race and denial proof on that backend. |
| P02.2 | [Decision 0012](docs/decisions/0012-p02-durable-session-storage.md), [strict BSON tests](services/api/tests/test_session_storage_codec.py), [session/account fence-order tests](services/api/tests/test_canonical_sessions.py), and a [loopback driver observation](services/api/tests/test_pymongo_commit_wire.py): one body insert and two commit messages on the same logical transaction, even with `retryWrites=False`. | Approved wire-send/deadline strategy, durable adapter and transaction-capable test target. Real Google/GitHub/verified-password sign-in, revocation lag, worker and callback credentials remain unverified. |
| P02.3 | [Exact-scope gateway](packages/domain/src/shipsense_domain/scoped_queries.py) and [negative cases](packages/domain/tests/test_identity.py) gate count/suggestion queries and reject caller-selected scope/action in the no-effect tool boundary. Denial receipts omit requested scope. | Persisted scope filters and HTTP/UI/worker/callback integration, provider permission and freshness, equal hidden/missing behavior at those boundaries. |
| P02.4 | [Pure deterministic assessment](packages/domain/src/shipsense_domain/approval_policy.py) binds complete synthetic candidate material, role/policy versions and time, and records the trusted caller's authority revisions. [Tests](packages/domain/tests/test_approval_policy.py) deny alternate-principal self-approval, service accounts, invalid/expired step-up and changed material. | Canonical assurance and trusted fact resolution, concurrency/one-time consumption, durable ledger, and review UI. Assessment is not an execution permit. |
| P02.5 | [Scoped audit reconstruction](packages/domain/tests/test_audit_timeline.py) orders a synthetic correlation stream by sequence, withholds results if audit append fails, and rejects duplicate or mismatched adapter rows. [Tamper/export design](docs/backend-implementation/p02-identity-tenancy-permissions-and-audit.md#p025-audit-durability-and-tamper-evidence-design) remains unactivated. | Immutable durable append, real transaction/restart/uncertain-outcome proof, tenant audit UI, and stitched records from actual material operations. |

Local checks: frozen install and lock validation, `npm run quality` (including canonical OpenAPI/TypeScript drift), `npm run test:unit` (104 Python, 15 web, zero queue effects), `npm run build`, built API/web/browser `npm run test:smoke`, and maintained quality/integration rejection-and-recovery probes passed.

The loopback fixture sends no traffic to hosted services and does not execute MongoDB semantics. BSON codec tests are local bytes only. No separate-process race, atomically persisted receipts, actual cancellation cleanup deadlines, or restart proof are claimed. Runtime authority and real sign-in remain unavailable. See [adapter and activation sequence](docs/session-bridge.md#durable-adapter-and-activation-sequence).

The same PR adds [P02.2 pinned provider observations](apps/web/tests/provider-compatibility.test.ts): NextAuth 4.24.15's Google factory requests state and PKCE but not nonce by default; the GitHub factory does not set PKCE checks. GitHub's [OAuth App documentation](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps) documents S256 PKCE; a live authorized exchange is still needed. The default GitHub profile transformation does not establish a verified primary mailbox. Canonical identity must apply Google's [authoritative-mailbox rules](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token) and inspect GitHub's [separate email evidence](https://docs.github.com/en/rest/users/emails); the package tests do not exercise those providers or register accounts.

[P02.2/P02.3 no-effect worker proof](packages/domain/tests/test_worker_delegation.py) exercises [Decision 0014](docs/decisions/0014-p02-offline-worker-delegation.md): wrong audience, expiry, cross-tenant requests, substituted delegation/scope, and revocation deny before retrieval. Expiry during the authorization/audit call prevents retrieval; expiry during retrieval withholds the count even though admission was audited. The [P02.4 elapsed-time regression](packages/domain/tests/test_approval_policy.py) verifies that a repeated wall-clock hour cannot make stale step-up evidence fresh. No workload issuer, queue activation, real signature verification, callback or provider effects are included.

### P02.2 / P02.5 unwired storage protocol — 28 November 2026

[PR #14](https://github.com/spjyotiranjan/shipsense/pull/14) now includes the [fenced Mongo command body](services/api/src/shipsense_api/session_storage_body.py), [inert strict collection definitions](services/api/src/shipsense_api/session_storage_validators.py), and [transaction coordinator](services/api/src/shipsense_api/session_storage_transactions.py). Focused [body](services/api/tests/test_session_storage_body.py), [definition](services/api/tests/test_session_storage_validators.py), and [coordinator](services/api/tests/test_session_storage_transactions.py) tests exercise typed BSON, session-before-account fencing, revision-checked revocation, no raw audit insert, and no authority on audit failure, unknown commit, timeout or cancellation. They use scripted ports, not a MongoDB server. No schema change or login activation occurred. The [activation sequence](docs/session-bridge.md#durable-adapter-and-activation-sequence) identifies the real write-scope, collection identity, commit-policy and measured durability prerequisites. No checkpoint is accepted by this slice.

### P02.1 inert tenant project view — 28 November 2026

[PR #14](https://github.com/spjyotiranjan/shipsense/pull/14) added a prototype project ownership and lifecycle view, following the accepted [web plan](docs/web-implementation/p02-identity-tenancy-permissions-and-audit.md). Synthetic rendering tests distinguished unavailable access from an authorized empty list and verify labeled markup, escaped display names, and no internal project IDs or mutation controls in rendered output. The component was superseded by the authenticated project workspace.

### P02.1 explicit initial tenant state — 28 November 2026

The [bootstrap builder](packages/domain/src/shipsense_domain/bootstrap.py) resolves the operator-selected provider subject to the expected active canonical account and creates a revision-one tenant with one exact organization administrator grant. [Domain tests](packages/domain/tests/test_bootstrap.py) cover valid setup and reject missing, inactive, reassigned and wrong-provider bindings, duplicate IDs, and expired grants. Persistence still must check tenant absence and fence the account binding in the same transaction that commits tenant state and its audit receipt.

### P02.2 / P02.5 disposable MongoDB server proof — 28 November 2026

An operator-authorized, network-isolated MongoDB 8.0.34 replica set accepted the repository's [collection validators](services/api/src/shipsense_api/session_storage_validators.py). A separate application principal had session/account read and update privileges and audit insert privilege. The server denied audit reads and deletes, session inserts, and writes from the read-only verifier. A malformed audit receipt rolled back both fences and the session change. A valid receipt committed with the revocation under majority write concern, and a new verifier connection found both after container restart.

This probe drove MongoDB through its shell. Application-driver integration, contention and cancellation timing, unknown-commit reconciliation, and safe audit collection identity across DDL remain open. Runtime authority and all checkpoint acceptance states are unchanged.

A second isolated probe used MongoDB's UUID-bound `bulkWrite` with an insert-only audit role. A valid append committed, and a missing or replaced audit collection returned `CollectionUUIDMismatch` with zero writes. The [pinned-driver loopback regression](services/api/tests/test_pymongo_commit_wire.py) also observed three commit sends after two dropped acknowledgements when client-side timeout was enabled. [Proposed Decision 0015](docs/decisions/0015-p02-audit-collection-and-commit-budget.md) records the viable audit-command candidate and the remaining retry and deadline investigation.

### P02.2 provider configuration and mailbox evidence — 28 November 2026

The [.env.example](.env.example) contains blank server-only NextAuth, Google, GitHub, and Twilio SendGrid settings. The [mailbox evidence checks](packages/domain/src/shipsense_domain/provider_mailbox.py) preserve the provider subject and delivery address. [Domain cases](packages/domain/tests/test_provider_mailbox.py) cover authoritative Google mail, private verified GitHub primary mail, and rejected third-party, malformed, ambiguous, and GitHub noreply evidence. The live exchange, full GitHub pagination, canonical account linking, mail challenge, session issuance, and provider verification remain pending.

The [Google ID-token verifier](services/api/src/shipsense_api/google_identity.py) passes signature, audience, issuer, nonce and mailbox checks with locally signed fixtures. The [GitHub evidence adapter](services/api/src/shipsense_api/github_identity.py) uses fixed endpoints, bounded pagination and strict failure handling. [Google](services/api/tests/test_google_identity.py) and [GitHub](services/api/tests/test_github_identity.py) tests cover wrong authority, incomplete evidence, redirects and expired or malformed data. [Proposed Decision 0016](docs/decisions/0016-p02-provider-evidence.md) records the remaining live exchange and key-resolution gates.

### P02.3 tenant ancestry verification — 28 November 2026

The [scope evaluator](packages/domain/src/shipsense_domain/authorization.py) requires each matching project, service, environment, and service-environment binding to belong to the requested tenant, including when an adapter returns a malformed snapshot. The [negative test](packages/domain/tests/test_identity.py) confirms equal, redacted denial before protected retrieval. Persistent scope filters and live API, worker, callback and tool wiring remain pending.

### P02.4 approval authority deadline — 28 November 2026

The [approval evaluator](packages/domain/src/shipsense_domain/approval_policy.py) requires a live authorization decision and caps eligibility by its deadline as well as the candidate and step-up deadlines. [The regression](packages/domain/tests/test_approval_policy.py) verifies that missing or expired authorization discloses neither candidate digest nor scope. This change precedes persistent approval consumption and real step-up.

Local verification for these updates passed: `npm run verify` (150 Python and 19 web tests, canonical contract drift, builds, no-effect queue and browser smoke), plus the maintained independent quality and integration rejection-and-recovery probes.

### P02.2 Azure email provider - 28 November 2026

[Decision 0017](docs/decisions/0017-p02-azure-email.md) selects Azure Communication Services Email. The environment example contains blank Azure settings. Adapter implementation and live delivery verification remain pending.

### P02.2 / P02.5 Azure mail and application-level session storage proof — 28 November 2026

The [Azure Email adapter](services/api/src/shipsense_api/azure_email.py) submits one signed plain-text request per attempt with tracking disabled. [Mock-transport tests](services/api/tests/test_azure_email.py) exercise acceptance, 429 throttling, provider rejection, redirection and an uncertain timeout. No real mail was sent. The durable mail outbox and browser-bound registration and recovery remain pending.

The [driver candidate](services/api/src/shipsense_api/session_driver_policy.py) and [UUID-bound append](services/api/src/shipsense_api/session_audit_append.py) passed focused tests. A disposable MongoDB 8.0.34 replica set with synthetic fixtures and separate setup, application and verification identities also passed application-level checks through the signed FastAPI session endpoints. Wrong scope returned 401, a mismatched audit collection UUID rolled back both fences and session state, valid resolve and revoke returned 200, and the revoked session returned 401. A read-only verifier found exactly three expected redacted authentication receipts and one revocation.

The proof used injected application composition. Default runtime authority and provider sign-in remain disabled. A separate process denied the revoked session after a MongoDB restart and a read-only verifier found the original receipt. The [pinned-driver wire regression](services/api/tests/test_pymongo_commit_wire.py) withheld authority after a stalled acknowledgement without an outer retry. Cleanup under real faults, reconciliation of an uncertain database commit, session issuance and tenant administration remain open.

Local verification passed with 161 Python and 19 web tests, canonical contract drift checks, builds and credential-free API/web/browser smoke. The new Azure adapter accepted the format of the configured local settings without making a provider request.

### P02.2 / P02.3 / P02.5 session issuance and browser integration — 29 November 2026

The [issuer](services/api/src/shipsense_api/session_issuance.py) consumes one verified proof, fences the account epoch, and writes a session plus a redacted receipt in one majority transaction. The [signed issuance route](services/api/src/shipsense_api/session_bridge.py) accepts only the issuance scope and marks its response private with no-store. [Decision 0018](docs/decisions/0018-p02-session-issuance.md) records the proposed boundary.

A disposable MongoDB replica set proved rollback on a mismatched audit UUID, a single successful issuer in a two-request race, replay denial, and successful resolve of the new session. The former isolated runtime connected the standard FastAPI factory and [Next.js auth route](apps/web/src/app/api/auth/[...nextauth]/route.ts). Chromium exercised the [session controls](apps/web/src/components/session-controls.tsx) over HTTPS with a verified-proof fixture and a canonical cookie. The active state, confirmed logout, signed-out state, keyboard focus, 375-pixel layout and replay denial passed. Browser-facing JSON withheld the session handle. No hosted writes or provider calls were used.

Real OAuth/password proof creation, email-backed account verification and recovery, protected tenant operations, workload and callback credentials, and step-up approval consumption remain pending.

Local quality checks and the unit suites passed with 168 Python tests and 20 web tests. OpenAPI and generated TypeScript match.

### P02.2 localhost sign-out correction — 29 November 2026

Signed-out browsers now receive a successful idempotent result without a cookie or session secret. The local HTTP fallback checks the exact development host. Configured origins retain exact matching, and existing sessions still require confirmed canonical revocation. The [web regressions](apps/web/tests/session-bridge.test.ts) passed. A Next.js development server and Chromium confirmed the localhost button feedback and rejection of a different origin.


### P02 product runtime and hosted test database ? 29 November 2026

The owner chose provider-verified email for Google and GitHub, with ShipSense mailbox verification limited to password access. [Decision 0019](docs/decisions/0019-p02-product-runtime.md) and the existing web and backend plans record this direction. The current environment created and verified the additive session, identity, password, outbox, tenant and audit definitions in the existing cluster's **shipsense-p02-test** database. See the [setup runbook](docs/developer-setup.md#hosted-database-and-sign-in).

The web now contains OAuth and password forms, a protected workspace, tenant administration and an audit view backed by the FastAPI routes. Direct authorized hosted checks passed password verification with synthetic delivery, canonical session issuance, reset invalidation and revocation. Separate durable workspace checks passed two-tenant denial, exact environment filtering, idempotency, last-admin protection and correlation-based audit. These checks used the migration credential only in test tooling. A separate HTTPS Next.js and FastAPI process exercised the real sign-in page, both S256 provider initiation redirects, password registration and confirmation, the Credentials-issued secure cookie, empty signed-in workspace and confirmed logout. Mail delivery was synthetic and provider callbacks were not completed. Full browser and provider acceptance with dedicated runtime identities is still pending. The configured database URI cannot provision Atlas role identities. The Atlas connector authorization returned an error. Runtime startup requires the separate scoped database users. The existing local web process was preserved.

P02 remains in progress. Explicit account linking, service account and delegated worker credentials, provider callback and tool integration, passkey-backed approval/apply, and full scope/audit acceptance remain open. No production or standard hosted runtime activation, external mail send or owner sign-off is claimed.

### P01.4 / P02 API references - 30 November 2026

The [Next.js reference](apps/web/src/lib/web-openapi.ts) documents the browser-facing HTTP routes and reuses the canonical administration and version schemas. [FastAPI](services/api/src/shipsense_api/main.py) groups diagnostics, sessions, authentication and workspace operations. Workspace OpenAPI requires the signed service credential and a session handle together. Both Swagger pages link to their own OpenAPI document. [Development URLs and setup](docs/developer-setup.md#api-references)

Quality and unit checks passed. Chrome executed the web connectivity check and FastAPI liveness check from their respective Swagger pages on ports 3000 and 8000. Both returned 200. [Web spec regression](apps/web/tests/web-openapi.test.ts) and [FastAPI spec regression](services/api/tests/test_swagger_reference.py) cover the operation and authorization contracts.

### P02.2 local hosted sign-in restored - 30 November 2026

[Decision 0021](docs/decisions/0021-p02-existing-hosted-development-connection.md) authorizes using the existing hosted connection in the ignored local environment file. That setup initially fixed the database name to `shipsense-p02-test`. [Decision 0023](docs/decisions/0023-mongodb-database-selection.md) makes the target configurable. This development configuration shares a database identity. The deployment and least-privilege gates remain open.

The normal development launcher served the real HTTPS sign-in page with Google, GitHub and email/password enabled. Provider discovery returned 200, both authorization starts produced the correct S256 PKCE redirects and callback URLs, and same-origin sign-out with no session returned 200. The hosted collection IDs were verified before startup. No provider account consent or external mail was exercised in this run. [Runtime configuration tests](services/api/tests/test_hosted_auth_settings.py) and [setup guide](docs/developer-setup.md#hosted-database-and-sign-in)

### P02.2 standard development startup - 30 November 2026

The plain HTTP runner reproduced the unavailable sign-in page after the earlier HTTPS process exited. With the hosted connection opt-in enabled, the original development launcher started both services together. The separate-shell commands below replace that launcher. The former foundation command was later removed.

Verified npm run dev against the saved local configuration. The HTTPS sign-in page showed Google, GitHub and email/password, provider discovery returned 200, both provider starts redirected successfully, and the FastAPI liveness and readiness checks returned 200. Live account consent is still pending. [Development setup](docs/developer-setup.md#hosted-database-and-sign-in)

### P02.2 independent API and web development shells - 30 November 2026

Use `npm run dev:api` and `npm run dev:web` in separate terminals. The [development launcher](scripts/dev.mjs) routes each command to one service. In the hosted profile, both commands use the same checkout signing material, and the web prints the HTTPS localhost address required for OAuth. The sign-in page presents Google, GitHub and email/password. Browser session controls are in the workspace. The home page's Developer tools disclosure links to both Swagger UIs.

On Windows, a Python edit replaced the Uvicorn worker and liveness recovered while Next.js stayed online. A separate web edit recompiled and appeared at the same HTTPS URL without replacing the web process. The auth providers route listed all three methods. Hosted dependency readiness recovered to HTTP 200 after the API worker warmed up.

### P02.2 localhost browser access - 1 December 2026

A default Chrome profile rejected the running Phase 2 server's self-signed certificate. Next.js had also bound only to IPv6 on Windows. The [development launcher](scripts/dev.py) now prefers IPv4 loopback for localhost and provides `npm run dev:open` for a dedicated browser profile with a certificate key pin. The [setup guide](docs/developer-setup.md#hosted-database-and-sign-in) includes the browser command and HTTPS check.

After restarting Next.js, HTTPS sign-in returned 200 with the checkout certificate on both localhost and 127.0.0.1. Chrome reproduced the trust error in a default test profile and rendered all three sign-in methods with the checkout key pin. The dedicated Chrome window launched and the repository quality gate passed.

### P02.2 HTTP localhost development - 1 December 2026

With the owner's HTTP preference, the normal Phase 2 startup now selects `http://localhost:3000` from the checkout settings. HTTPS remains selectable through `NEXTAUTH_URL`. The [setup guide](docs/developer-setup.md#hosted-database-and-sign-in) lists the two HTTP callback URLs and the separate API and web start commands.

A fresh Chrome profile loaded HTTP sign-in without a certificate exception and accepted the Secure, HttpOnly CSRF cookie on localhost. Google and GitHub initiation returned HTTP callbacks with S256 PKCE and signed-out logout returned 200. Both service listeners and the web Swagger page returned 200. The OAuth app dashboard callback settings and full provider account consent remain owner acceptance items. The [web origin regression](apps/web/tests/session-bridge.test.ts), [API origin regressions](services/api/tests/test_hosted_auth_settings.py) and repository quality checks passed.

### P02.2 return home after sign-out - 1 December 2026

The [workspace sign-out control](apps/web/src/components/session-controls.tsx) replaces the current page with home after the API confirms revocation or reports that the browser is already signed out. The component check covered both successful responses, unconfirmed revocation, unexpected server errors, and a network failure. The running home page showed Open workspace, and a signed-out request to the workspace redirected to sign-in. Live signed-in browser acceptance remains pending.

### P02.2 return to sign-in after a provider rejection - 1 December 2026

The [web OAuth callback](apps/web/src/lib/server/oauth-sign-in.ts) sends rejected sign-ins to the standard sign-in page with a generic retry message. A simulated canonical denial exercised the same response used for a duplicate email and confirmed that session issuance was skipped. The callback check also preserved the accepted workspace destination and OAuth cookie cleanup. Both provider rejection URLs on the running local Next.js server returned directly to the sign-in page and rendered the retry message. Live duplicate-email provider consent remains for owner acceptance.

### P02 project administration and linked account plan - 2 December 2026

The owner confirmed browser login is working and specified project-scoped administration with multiple administrators and a join request path, connected Google/GitHub/password methods for one account, and secured passkey and every-call tool authorization. The [completion plan](docs/p02-project-access-and-identity-plan.md), [Decision 0022 proposal](docs/decisions/0022-p02-project-administration-and-account-linking.md), and revised [web](docs/web-implementation/p02-identity-tenancy-permissions-and-audit.md) and [backend](docs/backend-implementation/p02-identity-tenancy-permissions-and-audit.md) plans are ready for owner review. Existing tenant bootstrap and administration are still the runtime baseline. Implementation, migration and new checkpoint acceptance are pending review.

### Development runtime cleanup - 3 December 2026

The [shared launcher](scripts/dev.py) starts the API and web independently using application settings. [Decision 0025](docs/decisions/0025-phase-neutral-development-runtime.md) removes the earlier checkpoint-specific launch paths and placeholder routes. The home page exposes the workspace and keeps the API connection check under Developer tools.

Local quality, unit, production build and credential-free browser smoke checks passed. Both development commands started against the configured hosted connection with the disposable database override. Database preflight, provider discovery, the workspace link and web-to-API connectivity passed. Provider consent, mail delivery and manual acceptance were outside this verification.
