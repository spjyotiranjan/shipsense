import { webOpenApi } from "../../lib/web-openapi";

export function GET() {
  return Response.json(webOpenApi, {
    headers: { "Cache-Control": "no-store" },
  });
}
