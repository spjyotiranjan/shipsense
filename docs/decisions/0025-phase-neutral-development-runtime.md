# Decision 0025 ? Shared development runtime

**Date:** 3 December 2026
**Status:** Accepted per owner direction.

Use phase identifiers in planning documents and acceptance records. Start the current application with `npm run dev:api` and `npm run dev:web` in separate terminals. Root `.env.local` describes application dependencies and sign-in credentials. The launcher supplies checkout signing keys and performs shared database schema preflight under [Decision 0024](0024-console-logging-and-database-preflight.md).

The home page exposes the workspace and keeps API connection checks under Developer tools. Credential-free checks exercise the same application with authentication unavailable. Isolated session fixtures run through direct test setup, and queue smoke remains an explicit diagnostic command.
