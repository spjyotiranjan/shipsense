"""Execute an explicitly delegated, local read-only inventory job."""

import base64
import hashlib
import hmac
import json
import os
import time
from uuid import UUID


def run(job: UUID) -> int:
    secret = os.environ["SHIPSENSE_WORKER_SIGNING_KEY"]
    worker = str(UUID(os.environ["SHIPSENSE_WORKER_ID"]))
    if len(secret) < 43:
        raise ValueError("Worker key unavailable")

    def encoded(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    now = int(time.time())
    claims = {
        "aud": "shipsense-worker",
        "iss": "shipsense-reference-worker",
        "sub": worker,
        "job": str(job),
        "iat": now,
        "exp": now + 30,
    }
    header = encoded(b'{"alg":"HS256","typ":"JWT"}') + "." + encoded(json.dumps(claims).encode())
    token = (
        header + "." + encoded(hmac.new(secret.encode(), header.encode(), hashlib.sha256).digest())
    )
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)
    try:
        conn.request(
            "POST",
            "/internal/v1/worker/inventory",
            json.dumps({"job": str(job)}),
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            print("Worker job unavailable")
            return 1
        print(json.dumps({"count": int(json.loads(response.read(4096))["count"])}))
        return 0
    finally:
        conn.close()
