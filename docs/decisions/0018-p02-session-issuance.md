# Decision 0018 - P02 one-use session issuance

**Date:** 29 November 2026.
**Status:** Proposed implementation boundary for synthetic verification. Runtime activation and hosted writes require separate evidence and approval.

An independently verified authentication exchange records a short-lived, purpose-bound proof for an active account and authentication epoch. The session issuer consumes that proof, increments the account fence and inserts a randomly generated session and redacted `session.issue` receipt in one majority transaction. New sessions have fixed 600-second idle and 900-second absolute limits under the existing session contract. The issuer releases the handle only after commit, cleanup and an expiry recheck. A failed or uncertain commit releases no handle. Replaying a consumed proof cannot create a second session. The issuer does not accept a caller-selected account or tenant.

Use a separate issuer client. Its setup identity provisions `auth_issuance_proofs` and installs the additive receipt validator before use. Proof verification and creation, authenticated browser exchange, and account/linking changes belong to separate trusted entry points. Existing session resolve/revoke roles keep their current privileges. The issuer binds inserts to provisioned collection UUIDs and never creates collections on demand. The internal issue route requires a dedicated session:issue BFF credential and accepts only a proof ID. Its response is private and marked no-store. The default API has no issuer. Browser sign-in remains unavailable.

## Local browser session integration

The local Next.js bridge selects FastAPI only when an explicit active BFF signing key is configured. Requests use the fixed loopback FastAPI origin and the browser remains on HTTPS. Browser session status and logout recheck canonical state. A BFF-only transport can request issuance from the internal API using a separately scoped credential. A verified browser exchange must supply the proof. The browser cannot submit a proof directly. An isolated FastAPI runtime composes the existing MongoDB adapters with separate resolution and issuance clients; its database name and host are restricted to synthetic local fixtures. Missing configuration leaves the default authority unavailable.
