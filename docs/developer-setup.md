# Developer setup

Use the pinned Node, npm, Python and uv versions in `.node-version`, `.python-version`, `package.json` and `pyproject.toml`.

```powershell
npm run bootstrap
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
```

Keep `SHIPSENSE_PROFILE=local`; set `SHIPSENSE_MONGODB_DATABASE` to the exact database name, at most 63 bytes. Fill the MongoDB/R2 placeholders privately with existing non-production hosted credentials. `.env.local` is ignored. Keep the bucket private and use credentials restricted to the intended database and bucket. No database or storage service is installed or started by this repository.

Start the servers from the repository root in two terminals.

| Terminal | Command           | Address                                                                        |
| -------- | ----------------- | ------------------------------------------------------------------------------ |
| API      | `npm run dev:api` | [FastAPI Swagger UI](http://127.0.0.1:8000/docs)                               |
| Web      | `npm run dev:web` | [Local web](http://localhost:3000) or [optional HTTPS](https://localhost:3000) |

`npm run dev` is an alias for `npm run dev:web`. Next.js recompiles web edits and refreshes the browser. The API launcher restarts Uvicorn on Python changes in the API and the shared domain and local-core source directories. Restart a terminal after changing environment settings. Stop either service with Ctrl+C in its own terminal.

See [API configuration](../services/api/README.md) for the setting contract. Empty/invalid configuration leaves readiness at 503; liveness, version, OpenAPI and web diagnostics remain available. The diagnostic UI's Connected state means API reachability.

## Console diagnostics

The API terminal logs each request with its route template, status, elapsed time, and safe request ID. The web terminal logs sign-in and linking stages. For failed OAuth or session issuance, match `request_id` between the two terminals. Database startup errors appear in the API terminal before the server accepts requests. See [Decision 0024](decisions/0024-console-logging-and-database-preflight.md).

## API references

Open Developer tools on the web home page for the Swagger links or open each service's documentation directly.

| Service             | Swagger UI                                       | OpenAPI JSON                                          |
| ------------------- | ------------------------------------------------ | ----------------------------------------------------- |
| Next.js web backend | [Web Swagger UI](http://localhost:3000/docs)     | [Web OpenAPI](http://localhost:3000/openapi.json)     |
| FastAPI backend     | [FastAPI Swagger UI](http://127.0.0.1:8000/docs) | [FastAPI OpenAPI](http://127.0.0.1:8000/openapi.json) |

When using HTTPS, use [the HTTPS web Swagger UI](https://localhost:3000/docs). Use **Try it out** on the web diagnostics or FastAPI liveness operation to check each service. Sign in through the app before trying protected web operations. Use active test credentials and tenant data for authorized mutations. FastAPI's internal routes document the service credential and canonical session requirements, which the web backend supplies during normal use.

## Hosted database and sign-in

Use the existing hosted MongoDB cluster and set `SHIPSENSE_MONGODB_DATABASE` to the intended database. Use `shipsense-temp` for disposable development verification. With the shared local database connection, `npm run dev:api` checks the selected database, applies missing schema, and binds its verified collection UUIDs at startup. The setup connection needs permission to create collections and indexes on that database. Scoped runtime credentials use the explicit migration command and configured UUIDs.

```powershell
uv run --env-file .env.local --frozen --package shipsense-api python -m shipsense_api.database_schema
uv run --env-file .env.local --frozen --package shipsense-api python -m shipsense_api.database_schema --apply
```

Set `SHIPSENSE_AUTH_MIGRATION_URI` for repeatable setup. The migration command can use the existing `SHIPSENSE_MONGODB_URI` if the migration setting is blank. Run the command without `--apply` to inspect installed definitions. Keep the exact session and session audit collection UUIDs in `SHIPSENSE_AUTH_SESSION_UUID` and `SHIPSENSE_AUTH_AUDIT_UUID`. When using scoped runtime credentials, use the collection UUIDs reported for the selected database whenever you change `SHIPSENSE_MONGODB_DATABASE`.

If sign-in created authentication collections before setup, stop the local API and rerun the migration with `--repair-unmanaged` for a dry run. Add `--apply` to install the expected validators in place after record validation. Restart the API. The shared development launcher verifies and loads the selected database's collection UUIDs and reports startup failures in the API terminal.

For local development, set the OAuth credentials and `NEXTAUTH_SECRET` in the ignored repository-root `.env.local`. When scoped runtime URIs are absent, the launcher uses the shared `SHIPSENSE_MONGODB_URI` and selects the configured database explicitly. It supplies the local signing settings and collection IDs to the API process. [Decision 0023](decisions/0023-mongodb-database-selection.md)

For independently scoped runtime credentials, supply the scoped connection settings. Create cluster-restricted, collection-scoped Atlas database users and enter their server-only URIs in the ignored repository-root `.env.local`. Each URI path must name the configured `SHIPSENSE_MONGODB_DATABASE`. Use `authSource=admin` for Atlas SCRAM users. Use separate runtime users for each of the following grants.

| Setting                       | Required actions on application collections                                                                                                                                                                                                     |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SHIPSENSE_AUTH_SESSION_URI`  | Find/update on `auth_accounts` and `auth_sessions`, insert on `auth_session_audit`                                                                                                                                                              |
| `SHIPSENSE_AUTH_ISSUER_URI`   | Find/update on `auth_issuance_proofs` and `auth_accounts`, insert on `auth_sessions` and `auth_session_audit`                                                                                                                                   |
| `SHIPSENSE_AUTH_IDENTITY_URI` | Find/insert/update on accounts, find/insert on profiles and provider bindings, find/insert/update on OAuth attempts, password credentials, challenges, limits and outbox, insert on issuance proofs and both journey/password audit collections |
| `SHIPSENSE_AUTH_TENANT_URI`   | Find and update session/account fences, find identity profiles, read and update project access, approvals, passkeys and link records, and find/insert project and account audit records                                                         |

Only the migration identity may create collections or indexes in scoped runtime mode. Audit writers cannot update or delete receipts. A separate test-verification user may read the test database. Manage these Atlas users through the Atlas control plane and store credentials privately.

The development launcher defaults to `NEXTAUTH_URL=http://localhost:3000`. Add this exact callback in each provider's OAuth app settings.

| Provider | Local HTTP callback                              |
| -------- | ------------------------------------------------ |
| Google   | `http://localhost:3000/api/auth/callback/google` |
| GitHub   | `http://localhost:3000/api/auth/callback/github` |

Set `NEXTAUTH_URL=https://localhost:3000` in the root `.env.local` and restart both terminals to use HTTPS. Configure the corresponding HTTPS callback URLs for that mode. One protocol is selected per run on port 3000. The API and web share local signing material stored under `%LOCALAPPDATA%\ShipSense\dev` in a per-checkout directory. The HTTPS mode also uses its stable localhost certificate. FastAPI receives the hosted MongoDB and email settings.

Sign in and select **Create project** in the workspace. The creator receives project administration for the new project.

After both servers start, open [Sign in over HTTP](http://localhost:3000/sign-in). From the repo root, `npm run dev:open` opens the configured origin, and `npm run dev:open -- --check` verifies the listener without opening a browser. In HTTPS mode on Windows, the command opens a dedicated Chrome or Edge profile with an exception for the checkout certificate's public key. Use the same browser profile and origin for email verification links. If either port is occupied, close the older terminal for that service before relaunching it.

When you are ready for authorized email testing, set `SHIPSENSE_AUTH_EMAIL_ENABLED=1`, use the credentials of the configured Azure Communication Services account, and set `SHIPSENSE_AUTH_MAIL_KEY` to a private Fernet key. Set `SHIPSENSE_AUTH_MAX_MAIL_PER_DAY` within the test sender's quota. Open the verification link on the same configured browser origin. The Azure status reconciler does not resend an ambiguous submission. Google and GitHub do not send ShipSense verification mail.

## Project access and passkey testing

Run the additive migration shown above and start both services. In **Workspace → People**, invite another signed-in account by its account reference or generate a private join link. Recipients accept from **My invitations and requests**. Project administrators can review join requests and delegate administration. Start method changes from **Account → Sign-in methods** and complete verification in the browser that started the change.

For passkeys, select `NEXTAUTH_URL=https://localhost:3000`, restart both services, and use the configured browser launcher. Issue a short-lived enrollment grant for the intended account using the operator setup credential. Enter the grant privately on that signed-in account's **Account** page.

```powershell
uv run --env-file .env.local --frozen --package shipsense-api python -m shipsense_api.project_operator passkey-grant <account-uuid>
```

Create a service and a non-production environment in a project. Invite a second account as approver. The proposer submits the binding change under **Approvals**. The approver verifies with their passkey and applies the exact change in the same session. Use **View related history** to inspect the correlated records.

The operator can inventory legacy tenant authority with `project_operator inventory`. Run `project_operator migrate <mapping.json>` to validate a mapping containing `tenant`, `project`, `revision` and `members`. Each member entry includes the canonical `account` and exact `grants` with role, optional service and environment, and optional expiry. Run with `--apply` after the owner reviews the mapping. Source records and historical tenant receipts are retained. An operator can recover access with `project_operator recover-admin <project-uuid> <account-uuid> --revision <revision> --reason "<reason>"`.

When using separate runtime database identities, set `SHIPSENSE_PROJECT_AUDIT_UUID` from the `access_events` migration output and `SHIPSENSE_ACCOUNT_SECURITY_AUDIT_UUID` from `account_security_events`. The workspace identity needs find and insert authority on audit collections, and transactional read/write grants on the project, membership, passkey, method, and mail-outbox collections it uses. Keep update and delete authority off the audit collections.

The bounded worker check uses a designated project service account and the server-only worker settings from `.env.example`. Submit `delegateInventory` through the signed project API, then run `uv run --env-file .env.local --frozen --package shipsense-worker shipsense-worker --inventory <job-uuid>` for the returned job. Configure the server-only project, repository ID and secret for the GitHub receipt route. The route verifies the raw payload and records a scoped receipt. [GitHub webhook signature setup](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries)

## Quality checks

```powershell
npm run check
npm run test:unit
npm run build
```

Frozen installs, generated-contract drift, formatting, lint, strict types and offline secret checks are required. Build output and disposable captures/logs stay outside the repository (Next.js cache is ignored). Preserve the tracked Markdown hook with `git config core.hooksPath .githooks`.

## Clean integration commands

```powershell
npm run test:smoke
uv run --frozen --package shipsense-api python scripts/verify-integration-gates.py
```

These credential-free checks start only owned API/web/browser processes on loopback ports 8000/3000. They prove safe missing/invalid configuration, matching web/API version, actual stopped-API failure, retry, browser focus and recovery. They do not claim live hosted access. An already installed compatible Chrome/Chromium is required; optionally set `SHIPSENSE_CHROME`. Occupied ports fail without stopping another process. Evidence uses a unique private external temporary directory; optionally set an absolute external `SHIPSENSE_EVIDENCE_DIR`.

The existing real-connection integration test is optional and is not a separate release gate. To exercise its supported MongoDB/R2 coverage, stop your development API/web first and load private non-production settings explicitly:

```powershell
uv run --env-file .env.local --frozen --package shipsense-api python scripts/integration-smoke.py --hosted
```

Or run `npm run test:integration` with the server settings already loaded into the environment. This uses the same hosted settings as application startup. It verifies a scoped MongoDB read, authenticated R2 HeadBucket, anonymous/wrong-key authentication rejection using ListObjectsV2 with MaxKeys=0 (no object names or contents), actual readiness 200 and API/web/browser stop/retry/recovery. It performs no writes, seed, migration, provisioning or provider-service restart. Authentication rejection is not a full bucket-policy audit. Missing credentials, TLS/access failures or a failed assertion exit nonzero; nothing skips to a live success.

Pull-request/push [Integration CI](../.github/workflows/integration.yml) runs the credential-free build/contracts/unit/browser checks without hosted secrets. There is no manual hosted-verification job, protected hosted-result or environment-approval acceptance gate. Keep provider settings private and isolated from untrusted PR execution. Unsupported or unexercised provider coverage remains explicit; mocked SDK checks and credential-free smoke do not establish live compatibility.
