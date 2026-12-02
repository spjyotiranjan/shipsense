# Decision 0021 — Existing hosted connection for local Phase 2

**Date:** 30 November 2026
**Status:** Accepted for local development by the owner. [Decision 0023](0023-mongodb-database-selection.md) supersedes the fixed database name. [Decision 0024](0024-console-logging-and-database-preflight.md) replaces the original local opt-in with application configuration and startup validation.

The owner cannot connect to the Atlas management interface and directed us to use the hosted MongoDB connection already in the ignored repository-root .env.local. For local HTTPS development, an explicit opt-in allows the FastAPI authentication and workspace adapters to share SHIPSENSE_MONGODB_URI. Every Phase 2 adapter selects the fixed shipsense-p02-test database regardless of the URI database path. Existing authentication and audit checks still apply, and the URI remains server-side.

This development mode shares one database identity, so Atlas permissions do not separate the underlying runtime adapters. The opt-in is limited to the local profile and cannot be combined with separately scoped runtime URIs. Keep the scoped identities for deployed runtime and least-privilege verification under Decision 0019. Use the existing migrations workflow separately.

Run the API and web in separate shells with the root development commands. Both use the same local, per-checkout signing material from the current user's state directory. The launcher creates it atomically and reuses it across independent service restarts. Only the web process receives the private signing key and TLS key. FastAPI receives the public signing key and retains the hosted database and mail configuration. The loopback HTTPS origin and certificate are stable across reloads.

**1 December 2026 follow-up.** Next.js resolves localhost to IPv4 first on the local development launcher. The OAuth origin stays at HTTPS localhost. The optional browser launcher verifies the exact checkout certificate against the running sign-in endpoint, then opens a dedicated Chrome or Edge profile with that certificate's public-key fingerprint. The local exception is confined to that profile and key.

**1 December 2026 HTTP follow-up.** The owner requested HTTP access. The hosted test launcher accepts either exact loopback origin, `http://localhost:3000` or `https://localhost:3000`, selected by `NEXTAUTH_URL` in the root local environment. HTTP is the local default and is limited to the development web runtime and local API profile. Cookies retain their Secure, HttpOnly and host-only attributes. Browser and API origin checks stay exact, and OAuth callbacks and email proofs use the selected origin. Register the HTTP callbacks separately with the OAuth providers. The HTTPS mode remains available for the same checkout.
