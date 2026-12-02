import NextAuth from "next-auth";
import { NextRequest } from "next/server";
import { bridgeRequest } from "../../../../lib/server/session-bridge";
import {
  configuredBrowserOrigin,
  configuredSessionAuthority,
  configuredSigningKey,
} from "../../../../lib/server/configured-session-authority";

import { oauthSignIn } from "../../../../lib/server/oauth-sign-in";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type Context = { params: Promise<{ nextauth: string[] }> };

async function handler(request: NextRequest, context: Context) {
  const { nextauth } = await context.params;
  const [action, provider] = nextauth;
  const key = configuredSigningKey();
  const secret = process.env.NEXTAUTH_SECRET;
  const origin = configuredBrowserOrigin();
  if (
    key &&
    secret &&
    secret.length >= 32 &&
    origin &&
    process.env.SHIPSENSE_AUTH_RUNTIME === "hosted-test" &&
    nextauth.length <= 2 &&
    ["providers", "csrf", "signin", "callback"].includes(action)
  ) {
    return oauthSignIn(
      request,
      context,
      action,
      provider,
      key,
      secret,
      origin,
      "http://127.0.0.1:8000",
    );
  }
  return bridgeRequest(
    request,
    nextauth.length === 1 ? action : "unavailable",
    configuredSessionAuthority(),
    process.env.NEXTAUTH_SECRET,
    async (sanitized, options) =>
      NextAuth(options)(new NextRequest(sanitized), context),
    origin,
  );
}

export { handler as GET, handler as POST };
