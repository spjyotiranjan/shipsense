import canonical from "../../../../packages/contracts/openapi.json" with { type: "json" };

type Schema = Record<string, unknown>;

const ref = (name: string) => ({ $ref: "#/components/schemas/" + name });
const json = (schema: Schema) => ({ "application/json": { schema } });
const response = (description: string, schema: Schema) => ({
  description,
  content: json(schema),
});
const body = (schema: Schema) => ({ required: true, content: json(schema) });
const string = { type: "string" };
const uuid = { type: "string", format: "uuid" };
const secret = { type: "string", format: "password", writeOnly: true };
const object = (
  properties: Record<string, Schema>,
  required = Object.keys(properties),
) => ({
  type: "object",
  properties,
  required,
  additionalProperties: false,
});
const state = (...values: string[]) =>
  object({ state: { type: "string", enum: values } });
const unavailable = response(
  "Authentication or its upstream authority is unavailable.",
  state("unavailable"),
);
const denied = response("Invalid request or origin.", state("denied"));
const provider = {
  name: "provider",
  in: "path",
  required: true,
  schema: { type: "string", enum: ["google", "github"] },
};
const form = (properties: Record<string, Schema>, required: string[]) => ({
  required: true,
  content: {
    "application/x-www-form-urlencoded": {
      schema: object(properties, required),
    },
  },
});
const location = { description: "Browser redirect URL", schema: string };
const redirected = (description: string) => ({
  description,
  headers: { Location: location },
});
const urlResponse = object({ url: { type: "string", format: "uri" } });
const stateParam = {
  name: "state",
  in: "query",
  required: false,
  description: "Provider echo of the opaque state generated for this browser.",
  schema: string,
};
const redirectForm = {
  csrfToken: secret,
  json: { type: "string", enum: ["true"] },
};
const sessionHeader = {
  "X-Request-ID": { description: "Request correlation ID.", schema: uuid },
};
const trace = (result: Record<string, unknown>) => ({
  ...result,
  headers: sessionHeader,
});

const startFields = {
  stage: { const: "start" },
  email: { type: "string", format: "email", maxLength: 320 },
};
const password = { ...secret, minLength: 15, maxLength: 128 };
const passwordRequest = {
  oneOf: [
    object({
      ...startFields,
      purpose: { const: "register" },
      fullName: { ...string, minLength: 1, maxLength: 120 },
      password,
    }),
    object({ ...startFields, purpose: { const: "reset" } }),
    object({
      stage: { const: "confirm" },
      purpose: { type: "string", enum: ["register", "reset"] },
      token: { ...secret, pattern: "^[A-Za-z0-9_-]{43}$" },
      password,
    }),
  ],
};

function protectedOperation(
  path:
    | "/api/v1/projects/actions"
    | "/api/v1/account/methods"
    | "/api/v1/tools/inventory",
  operationId: string,
) {
  const operation = canonical.paths[path].post;
  return {
    post: {
      ...operation,
      operationId,
      tags: ["Workspace"],
      security: [{ BrowserSession: [] }],
      responses: { ...operation.responses, 403: denied },
    },
  };
}
const paths = {
  "/api/access/projects": protectedOperation(
    "/api/v1/projects/actions",
    "projectActions",
  ),
  "/api/access/methods": protectedOperation(
    "/api/v1/account/methods",
    "connectedMethods",
  ),
  "/api/access/inventory": protectedOperation(
    "/api/v1/tools/inventory",
    "inventoryTool",
  ),
  "/api/foundation": {
    get: {
      tags: ["Diagnostics"],
      operationId: "readApiVersionThroughWeb",
      summary: "Check connectivity to FastAPI",
      description:
        "Returns the canonical FastAPI version response after verifying its schema and request ID.",
      responses: {
        200: trace(response("Verified API version.", ref("VersionResponse"))),
        502: trace(
          response(
            "Upstream unavailable or response invalid.",
            ref("WebProxyError"),
          ),
        ),
        504: trace(
          response("Upstream deadline exceeded.", ref("WebProxyError")),
        ),
      },
    },
  },
  "/api/auth/session": {
    get: {
      tags: ["Browser session"],
      operationId: "readBrowserSession",
      summary: "Check the current browser session",
      description:
        "Uses the browser's existing secure cookie and resolves it through FastAPI. The response contains only expiry or signed-out state.",
      responses: {
        200: trace(
          response("Active session or signed out.", {
            oneOf: [
              object({ expires: { type: "string", format: "date-time" } }),
              state("signed_out"),
            ],
          }),
        ),
        503: trace(unavailable),
      },
    },
  },
  "/api/auth/signout": {
    post: {
      tags: ["Browser session"],
      operationId: "signOutBrowserSession",
      summary: "Sign out of ShipSense",
      description:
        "Revokes the canonical ShipSense session and clears its cookie. Already signed-out browsers receive an idempotent success. Uses the configured same-origin browser request.",
      requestBody: body({ type: "object", example: {} }),
      responses: {
        200: trace(
          response(
            "Revoked or already signed out.",
            state("revoked", "signed_out"),
          ),
        ),
        403: trace(denied),
        503: trace(
          response(
            "Cookie cleared without confirmation of canonical revocation.",
            state("revocation_unconfirmed"),
          ),
        ),
      },
    },
  },
  "/api/auth/providers": {
    get: {
      tags: ["Sign-in protocol"],
      operationId: "listSignInProviders",
      summary: "List configured sign-in methods",
      responses: {
        200: response("Public provider metadata keyed by provider ID.", {
          type: "object",
          additionalProperties: object({
            id: string,
            name: string,
            type: string,
            signinUrl: string,
            callbackUrl: string,
          }),
        }),
        503: unavailable,
      },
    },
  },
  "/api/auth/csrf": {
    get: {
      tags: ["Sign-in protocol"],
      operationId: "prepareSignInCsrf",
      summary: "Create the browser-bound sign-in CSRF value",
      description:
        "Returns a value paired with a cookie on the same origin. Use the NextAuth flow from the sign-in page.",
      responses: {
        200: response(
          "Browser-bound CSRF value.",
          object({ csrfToken: string }),
        ),
        503: unavailable,
      },
    },
  },
  "/api/auth/signin/{provider}": {
    post: {
      tags: ["Sign-in protocol"],
      operationId: "startProviderSignIn",
      summary: "Start Google or GitHub OAuth",
      description:
        "Requires the CSRF value from the same browser. Creates durable state and returns the provider authorization URL. This operation starts a real sign-in flow.",
      parameters: [provider],
      requestBody: form(redirectForm, ["csrfToken"]),
      responses: {
        200: response("Provider URL when json=true.", urlResponse),
        302: redirected(
          "Redirect to the provider when a redirect response is requested.",
        ),
        403: denied,
        413: response("Form body is too large.", state("denied")),
        503: unavailable,
      },
    },
  },
  "/api/auth/callback/{provider}": {
    get: {
      tags: ["Sign-in protocol"],
      operationId: "completeProviderSignIn",
      summary: "Receive the provider callback",
      description:
        "Called by Google or GitHub after user consent. Requires the matching cookies and one-use state. Start a new sign-in from the application to exercise this callback.",
      parameters: [
        provider,
        stateParam,
        {
          name: "code",
          in: "query",
          description: "One-use authorization code on success.",
          schema: string,
        },
        {
          name: "error",
          in: "query",
          description: "Provider error instead of a code.",
          schema: string,
        },
      ],
      responses: {
        302: redirected(
          "Redirect to workspace on success or to sign-in on failure.",
        ),
        400: denied,
        503: unavailable,
      },
    },
  },
  "/api/auth/callback/credentials": {
    post: {
      tags: ["Sign-in protocol"],
      operationId: "signInWithPassword",
      summary: "Sign in with verified email and password",
      description:
        "Requires password sign-in to be enabled and the CSRF value from the same browser. Successful sign-in sets the secure session cookie.",
      requestBody: form(
        {
          ...redirectForm,
          email: { ...string, format: "email", maxLength: 320 },
          password: { ...secret, maxLength: 128 },
        },
        ["csrfToken", "email", "password"],
      ),
      responses: {
        200: response(
          "NextAuth returns a redirect URL when json=true.",
          urlResponse,
        ),
        302: redirected("Redirect to workspace or sign-in."),
        403: denied,
        401: response(
          "Credentials rejected with a NextAuth error URL.",
          urlResponse,
        ),
        413: response("Form body is too large.", state("denied")),
        503: unavailable,
      },
    },
  },
  "/api/account/password": {
    post: {
      tags: ["Account"],
      operationId: "managePasswordChallenge",
      summary: "Start or confirm email verification or password reset",
      description:
        "Same-origin JSON. Confirmation requires the corresponding browser cookie and a one-use email proof. Start requests may queue real email when delivery is enabled.",
      requestBody: body(passwordRequest),
      responses: {
        200: response("Challenge confirmed.", state("confirmed")),
        202: response(
          "Generic acceptance. Delivery status is separate.",
          state("check_email"),
        ),
        400: denied,
        403: denied,
        503: unavailable,
      },
    },
  },
};

const canonicalSchemas: Record<string, Schema> = canonical.components.schemas;

function referencedSchemas() {
  const result: Record<string, Schema> = {
    WebProxyError: object({
      error: object({
        code: {
          type: "string",
          enum: ["API_UNAVAILABLE", "API_TIMEOUT", "UPSTREAM_CONTRACT_INVALID"],
        },
        message: string,
        requestId: uuid,
        retryable: { const: true },
      }),
    }),
  };
  function visit(value: unknown): void {
    if (
      typeof value === "string" &&
      value.startsWith("#/components/schemas/")
    ) {
      const name = value.slice("#/components/schemas/".length);
      if (Object.hasOwn(result, name)) return;
      const schema = canonicalSchemas[name];
      if (!schema) throw new Error("Unresolved web OpenAPI reference: " + name);
      result[name] = schema;
      visit(schema);
    } else if (value && typeof value === "object") {
      Object.values(value).forEach(visit);
    }
  }
  visit(paths);
  return result;
}

export const webOpenApi = {
  openapi: "3.1.0",
  info: {
    title: "ShipSense Web Backend",
    version: "0.1.0",
    description:
      "Next.js browser-facing API. API diagnostics work in the foundation runtime. Authentication and workspace routes require the configured Phase 2 runtime and canonical FastAPI authority. Passkey actions require HTTPS.",
  },
  servers: [{ url: "/", description: "Current web origin" }],
  tags: [
    {
      name: "Diagnostics",
      description: "Verify the Next.js to FastAPI connection.",
    },
    {
      name: "Browser session",
      description: "Inspect and end the current ShipSense session.",
    },
    {
      name: "Sign-in protocol",
      description:
        "Browser and provider protocol routes. Start interactive sign-in from the app.",
    },
    { name: "Account", description: "Password verification and recovery." },
    {
      name: "Workspace",
      description:
        "Project access, administration and approvals through the web backend.",
    },
  ],
  paths,
  components: {
    schemas: referencedSchemas(),
    securitySchemes: {
      BrowserSession: {
        type: "apiKey",
        in: "cookie",
        name: "__Host-shipsense.session-token",
        description:
          "HttpOnly cookie issued by the app. Sign in in this browser before trying protected operations.",
      },
    },
  },
};
