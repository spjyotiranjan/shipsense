import { NextRequest } from "next/server";
import {
  configuredBrowserOrigin,
  configuredSigningKey,
} from "../../../../lib/server/configured-session-authority";
import { cookieToken } from "../../../../lib/server/session-bridge";
import { serviceCredential } from "../../../../lib/server/service-credential";
import { readBoundedJson } from "../../../../lib/diagnostic-contract";

const paths = {
  projects: "projects/actions",
  methods: "account/methods",
  inventory: "tools/inventory",
} as const;
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ surface: string }> },
) {
  const origin = configuredBrowserOrigin();
  const failure = (status: number) =>
    Response.json(
      { state: "unavailable" },
      { status, headers: { "Cache-Control": "no-store" } },
    );
  if (
    !origin ||
    request.headers.get("origin") !== origin ||
    request.headers.get("content-type") !== "application/json"
  )
    return failure(403);
  const { surface } = await params;
  if (!Object.hasOwn(paths, surface)) return failure(404);
  const key = configuredSigningKey();
  if (!key) return failure(503);
  try {
    const session = await cookieToken(request, process.env.NEXTAUTH_SECRET);
    if (typeof session?.handle !== "string") return failure(401);
    const body = await readBoundedJson(
      new Response(request.body, { headers: request.headers }),
      32768,
    );
    if (
      !body ||
      typeof body !== "object" ||
      !("kind" in body) ||
      typeof body.kind !== "string"
    )
      return failure(422);
    const read = [
      "dashboard",
      "inventory",
      "members",
      "audit",
      "proposals",
      "methods",
    ].includes(body.kind);
    const response = await fetch(
      "http://127.0.0.1:8000/api/v1/" + paths[surface as keyof typeof paths],
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization:
            "Bearer " +
            serviceCredential(
              key,
              read ? "workspace:read" : "workspace:manage",
            ),
          "X-ShipSense-Session": session.handle,
        },
        body: JSON.stringify(body),
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(12000),
      },
    );
    return Response.json(await readBoundedJson(response, 262144), {
      status: response.status,
      headers: {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
      },
    });
  } catch {
    return failure(503);
  }
}
