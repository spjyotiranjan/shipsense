import { apiSessionAuthority } from "./api-session-authority.ts";
import { unavailableAuthority } from "./session-bridge.ts";

export function configuredBrowserOrigin(env = process.env) {
  const origin = env.NEXTAUTH_URL;
  if (origin === "https://localhost:3000") return origin;
  if (
    origin === "http://localhost:3000" &&
    env.NODE_ENV === "development" &&
    env.SHIPSENSE_PROFILE === "local" &&
    env.SHIPSENSE_AUTH_RUNTIME === "hosted-test"
  )
    return origin;
  return null;
}

export function configuredSigningKey(env = process.env) {
  if (
    !["isolated", "hosted-test"].includes(env.SHIPSENSE_AUTH_RUNTIME ?? "") ||
    !configuredBrowserOrigin(env) ||
    !env.SHIPSENSE_AUTH_BFF_KID ||
    !env.SHIPSENSE_AUTH_BFF_PRIVATE_PEM
  )
    return null;
  const before = Number(env.SHIPSENSE_AUTH_BFF_NOT_BEFORE);
  const after = Number(env.SHIPSENSE_AUTH_BFF_NOT_AFTER);
  if (
    !Number.isSafeInteger(before) ||
    !Number.isSafeInteger(after) ||
    before < 0 ||
    before >= after
  )
    return null;
  return {
    kid: env.SHIPSENSE_AUTH_BFF_KID,
    privatePem: env.SHIPSENSE_AUTH_BFF_PRIVATE_PEM.replaceAll("\\n", "\n"),
    status: "active" as const,
    notBefore: before,
    notAfter: after,
  };
}

export function configuredSessionAuthority(env = process.env) {
  const key = configuredSigningKey(env);
  return key
    ? apiSessionAuthority("http://127.0.0.1:8000", key)
    : unavailableAuthority;
}
