import { readBoundedJson } from "../diagnostic-contract.ts";
import { serviceCredential, type SigningKey } from "./service-credential.ts";
import {
  deadline,
  type SessionAuthority,
  type Snapshot,
} from "./session-bridge.ts";

type Issued = { handle: string; snapshot: Snapshot };
type BoundAuthority = SessionAuthority & {
  issue(proofId: string, correlationId: string): Promise<Issued>;
};

const handlePattern = /^[A-Za-z0-9_-]{43}$/;
const proofPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const unavailable = () => new Error("AUTHORITY_UNAVAILABLE");

function readSnapshot(value: unknown): Snapshot {
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.keys(value).sort().join(",") !==
      "absoluteExpiresAt,createdAt,idleExpiresAt,lastActivityAt"
  )
    throw unavailable();
  const snapshot = value as Snapshot;
  deadline(snapshot);
  return snapshot;
}

export function apiSessionAuthority(
  origin: string,
  key: SigningKey,
  fetcher: typeof fetch = fetch,
): BoundAuthority {
  if (origin !== "http://127.0.0.1:8000") throw unavailable();

  async function call(
    action: "issue" | "resolve" | "revoke",
    body: { handle: string } | { proofId: string },
    correlationId: string,
  ): Promise<unknown> {
    try {
      if (!/^[A-Za-z0-9_-]{1,64}$/.test(correlationId)) throw unavailable();
      if (
        "handle" in body
          ? !handlePattern.test(body.handle)
          : !proofPattern.test(body.proofId)
      )
        throw unavailable();
      const response = await fetcher(
        `${origin}/internal/v1/auth/session/${action}`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${serviceCredential(key, `session:${action}`)}`,
            "Content-Type": "application/json",
            "X-Request-ID": correlationId,
          },
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(3000),
          cache: "no-store",
          redirect: "error",
        },
      );
      if (
        !response.ok ||
        response.headers.get("x-request-id") !== correlationId ||
        (action === "issue" &&
          response.headers.get("cache-control") !== "no-store")
      ) {
        await response.body?.cancel();
        throw unavailable();
      }
      return await readBoundedJson(response);
    } catch {
      throw unavailable();
    }
  }
  return {
    async issue(proofId, correlationId) {
      const value = await call("issue", { proofId }, correlationId);
      if (
        !value ||
        typeof value !== "object" ||
        Object.keys(value).sort().join(",") !== "handle,snapshot" ||
        !("handle" in value) ||
        typeof value.handle !== "string" ||
        !handlePattern.test(value.handle) ||
        !("snapshot" in value)
      )
        throw unavailable();
      return { handle: value.handle, snapshot: readSnapshot(value.snapshot) };
    },
    async resolve(handle, correlationId) {
      return readSnapshot(await call("resolve", { handle }, correlationId));
    },
    async revoke(handle, correlationId) {
      const value = await call("revoke", { handle }, correlationId);
      if (
        !value ||
        typeof value !== "object" ||
        Object.keys(value).join(",") !== "state" ||
        (value as { state: unknown }).state !== "revoked"
      )
        throw unavailable();
    },
  };
}
