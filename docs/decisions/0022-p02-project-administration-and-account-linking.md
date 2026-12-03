# Decision 0022 — Project administration, connected sign-in methods and action authorization

**Date:** 2 December 2026

**Status:** Accepted for implementation by the owner on 2 December 2026.

## Owner direction

- Human administration is scoped to a project. Multiple people can administer the same project. A project administrator can add people to that project, and signed-in people can request to join it. ShipSense has no site-wide head administrator.
- A signed-in user can connect Google, GitHub, and a verified email/password credential to the same ShipSense account. Any connected method can sign in to that account.
- Secure the approval and passkey flow. Authorize each tool invocation against the actor and the target scope. The general-purpose worker/API calling discussion is parked for review.

## Accepted implementation choices

- Preserve the tenant boundary for isolation and use the project as the widest human administration scope. A self-service project starts in a new isolation container, with its creator as the first project administrator. Active administrators can delegate administration within that project. Existing projects and grants need an explicit migration mapping and an audited recovery path. An operator used for exceptional recovery or first passkey enrollment has separate, narrowly scoped authority.
- Have administrators invite existing verified accounts by an exact account reference. Membership starts on acceptance. A private, revocable project link lets a signed-in person apply to join. An administrator approves a request and selects a permitted role. A request on its own carries zero permissions.
- Require fresh proof through a connected sign-in method before changing account methods, and independent proof of the new provider or mailbox. Keep matching email as a collision check. Reserve provider subjects to one canonical account. Invalidate prior sessions on credential changes and return the user to sign-in. Require fresh proof of a remaining usable method before removal.
- Require a trusted HTTPS browser origin for passkey enrollment and approval acceptance. Keep the one-use first-enrollment operator grant from [Decision 0019](0019-p02-product-runtime.md). Require user verification and tie each approval challenge to the exact action revision, active session, account, and origin. Check current permissions before every tool call and again before an effect.
- Keep the bounded reference worker and signed provider callback in the existing phase criteria pending scope review. Keep the project roles and browser and service credential boundaries distinct.

This decision updates the tenant administrator and bootstrap model in [Decision 0019](0019-p02-product-runtime.md). [Decision 0021](0021-p02-existing-hosted-development-connection.md) continues to cover local sign-in. See the [Phase 2 completion plan](../p02-project-access-and-identity-plan.md) for acceptance. The project runtime replaces the tenant administration routes and bootstrap command. The offline project operator retains read access to legacy tenant records for reviewed migrations.
