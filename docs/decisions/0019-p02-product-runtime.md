# Decision 0019 — Phase 2 product runtime

**Date:** 29 November 2026
**Status:** Accepted owner direction. Runtime and phase acceptance are pending.

The [2 December project administration and account-linking proposal](0022-p02-project-administration-and-account-linking.md) is ready for owner review. The existing role and bootstrap rules are the current runtime baseline.

## Identity and storage

ShipSense supports Google, GitHub and verified email/password through NextAuth and the canonical FastAPI authority. A valid Google exchange requires Google-reported verified email. GitHub requires an authenticated, verified primary email, including a private address returned by its email API. ShipSense sends a mailbox challenge only for password registration, password enablement and password recovery. A social account resolves by stable provider subject. A verified email match can identify a collision and never authorizes linking, tenant membership or a password. This replaces the extra Google mailbox challenge in the earlier plan. Azure Communication Services Email remains the password mail provider.

Use `shipsense-p02-test` on the owner's existing hosted MongoDB cluster as the persistent non-production development acceptance target and documented database for future Phase 2 tests. This authorizes scoped setup and testing for that database. Preserve foundation and other database credentials and data. Confirm the existing cluster supports the required transactions, collection identity checks and narrow roles. Use separate migration, API, worker and verification identities. Run credential-free CI without a hosted connection. A disposable loopback replica set remains suitable for authorized synthetic failure and contention checks.

Keep the existing session envelope, separate BFF authority and canonical lifecycle limits. Retain the timing, fencing, failure and reconciliation requirements in Decision 0012. Integrate durable one-use authentication proof issuance under Decision 0018 with the real provider and password verifiers. Signed credentials and an opaque proof ID are transport inputs. Final issuance depends on a live server-verified unconsumed proof for the current account and epoch.

## Product gates

No sign-in grants tenancy. An operator bootstraps an exact existing account. Tenant administrators assign existing accounts and exact role grants through the authenticated workspace. Worker and callback credentials use different audiences or verification boundaries, separate from login. The initial governed effect changes a non-production service/environment binding in ShipSense and requires independent approval and a user-verified WebAuthn passkey. The first passkey enrollment uses a one-use operator grant bound to the account. Generic provider ingestion, model integration and archive/export execution stay with their scheduled phases.

Each checkpoint ships its relevant web and API flow, persistence, authorization, audit and negative verification. The agent prepares and verifies the complete running environment. The owner performs browser acceptance before phase closure.

**1 December 2026 follow-up.** The owner requested a return to the ShipSense home page after successful logout. The home page offers Open workspace. If the server cannot confirm logout, the workspace displays the existing warning.

**1 December 2026 sign-in follow-up.** A provider sign-in rejected during the callback returns to ShipSense sign-in with a generic retry message. Matching email does not authorize sign-in with an unlinked method, and the message does not disclose whether the account exists.

**Source:** Owner's Phase 2 recovery direction and approved implementation plan, 29 November 2026.
