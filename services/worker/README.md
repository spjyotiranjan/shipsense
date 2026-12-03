# ShipSense worker

The Python worker runs a bounded project inventory request with an explicit `--inventory <job-uuid>`. Obtain the job through the authorized project workflow and configure the server-only worker credentials. See the [developer guide](../../docs/developer-setup.md#project-access-and-passkey-testing).

`npm run queue:smoke` tests duplicate, reordered, invalid and timed-out messages against an in-process queue with no effects. The API and worker do not share this queue across processes. The [architecture decision](../../docs/decisions/0002-architecture-baseline.md) specifies Azure Service Bus for durable asynchronous work.

Build with `uv build --package shipsense-worker`. The worker requires an explicit command. `SHIPSENSE_PROFILE` defaults to `local`.
