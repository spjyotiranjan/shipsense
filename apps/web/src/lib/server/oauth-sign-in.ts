import NextAuth, { type NextAuthOptions } from "next-auth";
import Google from "next-auth/providers/google";
import GitHub from "next-auth/providers/github";
import Credentials from "next-auth/providers/credentials";
import { NextRequest } from "next/server";
import { serviceCredential, type SigningKey } from "./service-credential";
import { apiSessionAuthority } from "./api-session-authority";
import {
  bridgeOptions,
  clampCookies,
  cookieToken,
  deadline,
} from "./session-bridge";
import { readBoundedJson } from "../diagnostic-contract";

type RouteContext = { params: Promise<{ nextauth: string[] }> };
const redirectOrigin = {
  google: "https://accounts.google.com",
  github: "https://github.com",
};
const marker = /^[A-Za-z0-9_-]{32,256}$/;

function reply(state: string, status: number) {
  return Response.json(
    { state },
    {
      status,
      headers: {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
      },
    },
  );
}

export async function oauthSignIn(
  request: NextRequest,
  context: RouteContext,
  action: string,
  provider: string | undefined,
  key: SigningKey,
  secret: string,
  browserOrigin: string,
  apiOrigin: string,
) {
  const providerName =
    provider === "google" || provider === "github" ? provider : null;
  const start =
    action === "signin" && providerName && request.method === "POST";
  const callback =
    action === "callback" && providerName && request.method === "GET";
  const password =
    action === "callback" &&
    provider === "credentials" &&
    request.method === "POST";
  const read =
    (action === "providers" || action === "csrf") &&
    provider === undefined &&
    request.method === "GET";
  const search = request.nextUrl.searchParams;
  const correlation = crypto.randomUUID();
  const logProvider = providerName ?? (password ? "password" : "none");
  function warning(event: string, reason: string, status?: number) {
    console.warn("[shipsense.auth]", {
      event,
      reason,
      provider: logProvider,
      request_id: correlation,
      status,
    });
  }
  if (!start && !callback && !read && !password)
    return reply("unavailable", 503);
  if (
    (start || password) &&
    (request.headers.get("origin") !== browserOrigin ||
      !request.headers
        .get("content-type")
        ?.startsWith("application/x-www-form-urlencoded") ||
      request.nextUrl.search)
  )
    return reply("denied", 403);
  if (
    callback &&
    [...search.keys()].some((key) => search.getAll(key).length !== 1)
  )
    return reply("denied", 400);

  const intentCookie = "__Host-shipsense.method-intent";
  const intent = start
    ? request.headers.get("X-ShipSense-Method-Intent")
    : callback
      ? request.cookies.get(intentCookie)?.value
      : null;
  if (intent && !/^[0-9a-f-]{36}$/.test(intent)) return reply("denied", 400);
  const active =
    intent && (await cookieToken(request, secret).catch(() => null));
  if (intent && (!active || typeof active.handle !== "string"))
    return Response.redirect(new URL("/sign-in", browserOrigin), 303);
  let verified = false;
  async function methodProof(body: object) {
    if (!active || typeof active.handle !== "string")
      throw new Error("SESSION_DENIED");
    const response = await fetch(apiOrigin + "/api/v1/account/provider-proof", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + serviceCredential(key, "workspace:manage"),
        "X-ShipSense-Session": active.handle,
        "X-Request-ID": correlation,
      },
      body: JSON.stringify({ ...body, intent }),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(11000),
    });
    if (!response.ok) {
      warning("auth.link", "api_rejected", response.status);
      throw new Error("VERIFICATION_FAILED");
    }
  }
  const providers: NextAuthOptions["providers"] = [];
  if (process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET) {
    providers.push(
      Google({
        clientId: process.env.GOOGLE_CLIENT_ID,
        clientSecret: process.env.GOOGLE_CLIENT_SECRET,
        checks: ["state", "pkce", "nonce"],
      }),
    );
  }
  if (process.env.GITHUB_CLIENT_ID && process.env.GITHUB_CLIENT_SECRET) {
    providers.push(
      GitHub({
        clientId: process.env.GITHUB_CLIENT_ID,
        clientSecret: process.env.GITHUB_CLIENT_SECRET,
        checks: ["state", "pkce"],
        userinfo: { url: "https://api.github.com/user" },
      }),
    );
  }
  if (providerName && !providers.some((entry) => entry.id === providerName)) {
    warning("oauth.configuration", "provider_disabled");
    return reply("unavailable", 503);
  }

  async function exchange(kind: "start" | "verify", body: object) {
    const response = await fetch(
      apiOrigin + "/internal/v1/auth/oauth/" + kind,
      {
        method: "POST",
        headers: {
          Authorization:
            "Bearer " +
            serviceCredential(
              key,
              kind === "start" ? "oauth:start" : "oauth:verify",
            ),
          "Content-Type": "application/json",
          "X-Request-ID": correlation,
        },
        body: JSON.stringify(body),
        redirect: "error",
        cache: "no-store",
        signal: AbortSignal.timeout(11_000),
      },
    );
    if (!response.ok) {
      warning("oauth." + kind, "api_rejected", response.status);
      throw new Error("OAUTH_EXCHANGE_FAILED");
    }
    return readBoundedJson(response);
  }

  let canonical: { handle: string } | null = null;
  let expires: number | null = null;

  async function issue(proof: unknown) {
    if (
      !proof ||
      typeof proof !== "object" ||
      !("proofId" in proof) ||
      typeof proof.proofId !== "string"
    )
      throw new Error("SESSION_DENIED");
    const issued = await apiSessionAuthority(apiOrigin, key).issue(
      proof.proofId,
      correlation,
    );
    expires = deadline(issued.snapshot);
    canonical = { handle: issued.handle, ...issued.snapshot };
  }

  if (process.env.SHIPSENSE_AUTH_EMAIL_ENABLED === "1") {
    providers.push(
      Credentials({
        credentials: {
          email: { type: "email" },
          password: { type: "password" },
        },
        async authorize(input) {
          if (
            !password ||
            !input?.email ||
            !input.password ||
            input.email.length > 320 ||
            input.password.length > 128
          )
            return null;
          try {
            const response = await fetch(
              apiOrigin + "/internal/v1/auth/password/verify",
              {
                method: "POST",
                headers: {
                  Authorization:
                    "Bearer " + serviceCredential(key, "password:verify"),
                  "Content-Type": "application/json",
                  "X-Request-ID": correlation,
                },
                body: JSON.stringify({
                  email: input.email,
                  password: input.password,
                }),
                cache: "no-store",
                redirect: "error",
                signal: AbortSignal.timeout(9000),
              },
            );
            if (!response.ok) {
              warning("password.verify", "api_rejected", response.status);
              return null;
            }
            await issue(await readBoundedJson(response));
            return { id: "canonical" };
          } catch {
            warning("password.signin", "request_or_session_failed");
            return null;
          }
        },
      }),
    );
  }
  const options = bridgeOptions(secret, {});
  const safeCode = (code: string) =>
    /^[A-Z0-9_]{1,64}$/.test(code) ? code : "UNKNOWN";
  options.logger = {
    error(code) {
      warning("oauth.library", safeCode(code));
    },
    warn(code) {
      warning("oauth.library", safeCode(code));
    },
    debug() {},
  };
  options.providers = providers;
  options.useSecureCookies = true;
  options.pages = { signIn: "/sign-in", error: "/sign-in" };
  const workspaceUrl = new URL("/workspace", browserOrigin).href;
  options.callbacks = {
    async redirect() {
      return intent ? new URL("/account", browserOrigin).href : workspaceUrl;
    },
    async signIn({ account }) {
      if (password) return canonical !== null;
      const state = search.get("state");
      const token =
        providerName === "google" ? account?.id_token : account?.access_token;
      if (
        !callback ||
        !state ||
        !marker.test(state) ||
        !token ||
        account?.provider !== providerName
      )
        return false;
      let stage = intent ? "oauth.link" : "oauth.verify";
      try {
        if (intent) {
          await methodProof({
            kind: "providerFinish",
            proof: { provider: providerName, state, token },
          });
          verified = true;
          return new URL("/account", browserOrigin).href;
        }
        const proof = await exchange("verify", {
          provider: providerName,
          state,
          token,
        });
        stage = "session.issue";
        await issue(proof);
        return true;
      } catch {
        warning(stage, "sign_in_failed");
        return false;
      }
    },
    async jwt() {
      if (!canonical) throw new Error("SESSION_DENIED");
      return canonical;
    },
  };

  if (start || password) {
    const length = request.headers.get("content-length");
    if (length && (!/^[0-9]{1,6}$/.test(length) || Number(length) > 4096))
      return reply("denied", 413);
    const reader = request.clone().body?.getReader();
    let size = 0;
    while (reader) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > 4096) {
        void reader.cancel().catch(() => {});
        return reply("denied", 413);
      }
    }
  }

  const response = await NextAuth(options)(request, context);
  if (start) {
    try {
      const value: unknown = response.headers.has("location")
        ? { url: response.headers.get("location") }
        : await readBoundedJson(response.clone());
      if (
        !value ||
        typeof value !== "object" ||
        !("url" in value) ||
        typeof value.url !== "string"
      )
        throw new Error();
      const redirect = new URL(value.url);
      const state = redirect.searchParams.get("state");
      const nonce = redirect.searchParams.get("nonce");
      if (
        redirect.origin !== redirectOrigin[providerName] ||
        !state ||
        !marker.test(state) ||
        redirect.searchParams.get("code_challenge_method") !== "S256" ||
        redirect.searchParams.get("redirect_uri") !==
          browserOrigin + "/api/auth/callback/" + providerName ||
        (providerName === "google" && (!nonce || !marker.test(nonce)))
      )
        throw new Error();
      const result = intent
        ? await methodProof({
            kind: "providerStart",
            provider: providerName,
            state,
            nonce,
          }).then(() => ({ accepted: true }))
        : await exchange("start", {
            provider: providerName,
            state,
            nonce,
          });
      if (
        !result ||
        typeof result !== "object" ||
        !("accepted" in result) ||
        result.accepted !== true
      )
        throw new Error();
    } catch {
      warning("oauth.start", "authorization_start_failed");
      return reply("unavailable", 503);
    }
  }
  if ((start || callback || password) && (canonical || verified || start)) {
    console.info("[shipsense.auth]", {
      event: start ? "oauth.start" : intent ? "oauth.link" : "sign_in",
      outcome: "completed",
      provider: logProvider,
      request_id: correlation,
    });
  }
  if (
    callback &&
    response.status === 302 &&
    (!canonical || response.headers.get("Location") !== workspaceUrl)
  ) {
    // Keep NextAuth's OAuth cookie cleanup and send only a generic failure.
    response.headers.set(
      "Location",
      new URL("/sign-in?error=SignInFailed", browserOrigin).href,
    );
  }
  if (start || callback)
    response.headers.append(
      "Set-Cookie",
      intentCookie +
        "=" +
        (start && intent ? intent : "") +
        "; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=" +
        (start && intent ? 300 : 0),
    );
  if (callback && intent && response.status === 302)
    response.headers.set(
      "Location",
      new URL(
        verified ? "/account" : "/account?error=verification",
        browserOrigin,
      ).href,
    );
  if (expires !== null) clampCookies(response, expires);
  response.headers.set("Cache-Control", "no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  return response;
}
