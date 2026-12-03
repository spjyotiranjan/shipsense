"""Run an explicit worker command."""

import asyncio
import json
import os
import sys

from shipsense_local.queue import queue_smoke


def main() -> int:
    if os.environ.get("SHIPSENSE_PROFILE", "local") != "local":
        print(json.dumps({"error": "LOCAL_PROFILE_REQUIRED"}))
        return 2
    if len(sys.argv) == 3 and sys.argv[1] == "--inventory":
        from uuid import UUID

        from shipsense_worker.reference import run

        return run(UUID(sys.argv[2]))
    if sys.argv[1:] == ["--queue-smoke"]:
        print(json.dumps(asyncio.run(queue_smoke())))
        return 0
    print(
        json.dumps(
            {"error": "WORKER_COMMAND_REQUIRED", "commands": ["--inventory", "--queue-smoke"]}
        )
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
