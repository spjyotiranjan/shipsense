import { randomBytes, randomUUID } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import {
  configuredBrowserOrigin,
  configuredSigningKey,
} from "../../../../lib/server/configured-session-authority";
import { serviceCredential } from "../../../../lib/server/service-credential";
import { readBoundedJson } from "../../../../lib/diagnostic-contract";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: NextRequest) {
  const key = configuredSigningKey();
  const origin = configuredBrowserOrigin();
  const reply = (state: string, status: number) =>
    NextResponse.json(
      { state },
      {
        status,
        headers: {
          "Cache-Control": "no-store",
          "Referrer-Policy": "no-referrer",
        },
      },
    );
  if (
    !key ||
    !origin ||
    process.env.SHIPSENSE_AUTH_RUNTIME !== "hosted-test" ||
    process.env.SHIPSENSE_AUTH_EMAIL_ENABLED !== "1"
  )
    return reply("unavailable", 503);
  if (
    request.headers.get("origin") !== origin ||
    request.headers.get("content-type") !== "application/json"
  )
    return reply("denied", 403);
  try {
    const input: unknown = await readBoundedJson(
      new Response(request.body, { headers: request.headers }),
    );
    if (
      input === null ||
      typeof input !== "object" ||
      Array.isArray(input) ||
      !("purpose" in input) ||
      (input.purpose !== "register" && input.purpose !== "reset") ||
      !("stage" in input) ||
      (input.stage !== "start" && input.stage !== "confirm")
    )
      return reply("denied", 400);
    const cookieName = "__Host-shipsense.password-" + input.purpose;
    const cookies = request.cookies.getAll(cookieName);
    if (cookies.length > 1) return reply("denied", 400);
    const known = cookies[0]?.value;
    const browser =
      known && /^[A-Za-z0-9_-]{43}$/.test(known)
        ? known
        : input.stage === "start"
          ? randomBytes(32).toString("base64url")
          : null;
    if (!browser) return reply("denied", 400);
    const { stage, ...data } = input;
    const response = await fetch(
      "http://127.0.0.1:8000/internal/v1/auth/password/" + stage,
      {
        method: "POST",
        headers: {
          Authorization:
            "Bearer " +
            serviceCredential(
              key,
              stage === "start" ? "password:start" : "password:confirm",
            ),
          "Content-Type": "application/json",
          "X-Request-ID": randomUUID(),
        },
        body: JSON.stringify({ ...data, browser }),
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(7500),
      },
    );
    if (!response.ok)
      return reply(
        response.status >= 500 ? "unavailable" : "denied",
        response.status >= 500 ? 503 : 400,
      );
    const result = reply(
      stage === "start" ? "check_email" : "confirmed",
      stage === "start" ? 202 : 200,
    );
    result.cookies.set(cookieName, browser, {
      httpOnly: true,
      sameSite: "lax",
      secure: true,
      path: "/",
      maxAge: stage === "start" ? 3600 : 0,
    });
    return result;
  } catch {
    return reply("unavailable", 503);
  }
}
