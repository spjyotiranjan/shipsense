# Decision 0023 — Select MongoDB database by its configured name

**Date:** 2 December 2026
**Status:** Approved by the owner.

`SHIPSENSE_MONGODB_DATABASE` names the exact database for the hosted API, Phase 2 runtime and its setup tools. Validate the name before opening a connection. Reject MongoDB system database names and names outside the supported 63-byte format. Retain the local-only runtime profile, URI validation and server-only credentials.

Use `shipsense-temp` for development verification. Changing the configured name selects a different database. The shared local launcher prepares missing schema and pins collection UUIDs under [Decision 0024](0024-console-logging-and-database-preflight.md). Scoped deployments use the explicit migration command and configured UUIDs. Legacy project mapping and cutover follow a separate approval procedure.

Scoped runtime URIs must name the configured database path. When reusing the shared local connection, preserve its URI for authentication and select the target database explicitly. This supersedes profile suffixing in [Decision 0007](0007-local-foundation-dependencies.md) and the fixed Phase 2 names in [Decision 0019](0019-p02-product-runtime.md) and [Decision 0021](0021-p02-existing-hosted-development-connection.md).
