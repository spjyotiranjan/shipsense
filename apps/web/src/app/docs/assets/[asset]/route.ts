import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { join } from "node:path";

export const runtime = "nodejs";

const resolveAsset = createRequire(join(process.cwd(), "package.json")).resolve;

const initializer = `SwaggerUIBundle({
  url: "/openapi.json",
  dom_id: "#swagger-ui",
  docExpansion: "list",
  displayRequestDuration: true,
  persistAuthorization: false,
  queryConfigEnabled: false,
  validatorUrl: null,
  requestInterceptor: (request) => {
    const url = new URL(request.url, window.location.href);
    if (url.origin !== window.location.origin) throw new Error("Only same-origin API requests are supported.");
    if (/^\\/api\\/auth\\/callback\\/(?:google|github)$/.test(url.pathname)) {
      throw new Error("Open the sign-in page to start the provider callback flow.");
    }
    return request;
  }
});`;

export async function GET(
  _request: Request,
  context: { params: Promise<{ asset: string }> },
) {
  const { asset } = await context.params;
  const headers = {
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
  };
  if (asset === "init.js")
    return new Response(initializer, {
      headers: { ...headers, "Content-Type": "text/javascript; charset=utf-8" },
    });
  if (asset === "swagger-ui-bundle.js")
    return new Response(
      new Uint8Array(
        await readFile(resolveAsset("swagger-ui-dist/swagger-ui-bundle.js")),
      ),
      {
        headers: {
          ...headers,
          "Content-Type": "text/javascript; charset=utf-8",
        },
      },
    );
  if (asset === "swagger-ui.css")
    return new Response(
      new Uint8Array(
        await readFile(resolveAsset("swagger-ui-dist/swagger-ui.css")),
      ),
      {
        headers: { ...headers, "Content-Type": "text/css; charset=utf-8" },
      },
    );
  return new Response(null, { status: 404 });
}
