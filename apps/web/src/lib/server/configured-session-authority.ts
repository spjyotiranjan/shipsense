import { apiSessionAuthority } from "./api-session-authority.ts";
import { unavailableAuthority } from "./session-bridge.ts";

export function configuredSessionAuthority(env = process.env) {
  if (
    env.SHIPSENSE_AUTH_RUNTIME !== "isolated" ||
    env.NEXTAUTH_URL !== "https://localhost:3000" ||
    !env.SHIPSENSE_AUTH_BFF_KID ||
    !env.SHIPSENSE_AUTH_BFF_PRIVATE_PEM
  )
    return unavailableAuthority;
  const before = Number(env.SHIPSENSE_AUTH_BFF_NOT_BEFORE);
  const after = Number(env.SHIPSENSE_AUTH_BFF_NOT_AFTER);
  if (
    !Number.isSafeInteger(before) ||
    !Number.isSafeInteger(after) ||
    before < 0 ||
    before >= after
  )
    return unavailableAuthority;
  return apiSessionAuthority("http://127.0.0.1:8000", {
    kid: env.SHIPSENSE_AUTH_BFF_KID,
    privatePem: env.SHIPSENSE_AUTH_BFF_PRIVATE_PEM.replaceAll("\\n", "\n"),
    status: "active",
    notBefore: before,
    notAfter: after,
  });
}
