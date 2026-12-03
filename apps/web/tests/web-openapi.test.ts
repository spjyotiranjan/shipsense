import assert from "node:assert/strict";
import test from "node:test";
import { webOpenApi } from "../src/lib/web-openapi.ts";

test("web OpenAPI documents every browser-facing operation on its own origin", () => {
  assert.deepEqual(webOpenApi.servers, [
    { url: "/", description: "Current web origin" },
  ]);
  const operations = Object.entries(webOpenApi.paths).flatMap(
    ([path, methods]) =>
      Object.keys(methods).map((method) => method.toUpperCase() + " " + path),
  );
  assert.deepEqual(operations.sort(), [
    "GET /api/auth/callback/{provider}",
    "GET /api/auth/csrf",
    "GET /api/auth/providers",
    "GET /api/auth/session",
    "GET /api/health/connection",
    "POST /api/access/inventory",
    "POST /api/access/methods",
    "POST /api/access/projects",
    "POST /api/account/password",
    "POST /api/auth/callback/credentials",
    "POST /api/auth/signin/{provider}",
    "POST /api/auth/signout",
  ]);
  assert.deepEqual(webOpenApi.paths["/api/access/projects"].post.security, [
    { BrowserSession: [] },
  ]);
  assert.equal(
    webOpenApi.components.securitySchemes.BrowserSession.in,
    "cookie",
  );
  assert.equal("SessionRequest" in webOpenApi.components.schemas, false);
});

test("web OpenAPI only imports schemas that it can resolve", () => {
  const serialized = JSON.stringify(webOpenApi);
  const references = [
    ...serialized.matchAll(/#\/components\/schemas\/([^"]+)"/g),
  ];
  assert.ok(references.length > 0);
  for (const [, name] of references)
    assert.ok(
      Object.hasOwn(webOpenApi.components.schemas, name),
      "Missing schema " + name,
    );
});
