import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseEnv } from "node:util";

const repo = fileURLToPath(new URL("../", import.meta.url));
const web = fileURLToPath(new URL("../apps/web/", import.meta.url));
const localSettings = fileURLToPath(new URL("../.env.local", import.meta.url));
const next = fileURLToPath(
  new URL("../node_modules/next/dist/bin/next", import.meta.url),
);
const [service, ...args] = process.argv.slice(2);

if (service !== "api" && service !== "web" && service !== "open") {
  console.error(
    "Choose npm run dev:api, npm run dev:web, or npm run dev:open.",
  );
  process.exit(2);
}

const hasLocalSettings = existsSync(localSettings);
let local = {};
try {
  if (hasLocalSettings) local = parseEnv(readFileSync(localSettings, "utf8"));
} catch {
  console.error("Could not read the root .env.local.");
  process.exit(2);
}

const authConfigured = [
  "NEXTAUTH_SECRET",
  "GOOGLE_CLIENT_ID",
  "GITHUB_CLIENT_ID",
].some((name) => Boolean(process.env[name] ?? local[name]));
const uv = [
  "run",
  ...(hasLocalSettings && service !== "open"
    ? ["--env-file", ".env.local"]
    : []),
  "--frozen",
  "--package",
  "shipsense-api",
];
const usesUv = authConfigured || service !== "web";
const command = usesUv ? "uv" : process.execPath;
const commandArgs =
  authConfigured || service === "open"
    ? [...uv, "python", "scripts/dev-phase2.py", service, ...args]
    : service === "api"
      ? [
          ...uv,
          "python",
          "scripts/dev-phase2.py",
          "api",
          "--foundation",
          ...args,
        ]
      : [next, "dev", "--hostname", "127.0.0.1", "--port", "3000", ...args];

const child = spawn(command, commandArgs, {
  cwd: usesUv ? repo : web,
  stdio: "inherit",
  env: {
    ...process.env,
    ...(service === "open"
      ? { NEXTAUTH_URL: process.env.NEXTAUTH_URL ?? local.NEXTAUTH_URL }
      : {}),
    SHIPSENSE_API_ORIGIN:
      process.env.SHIPSENSE_API_ORIGIN ?? "http://127.0.0.1:8000",
  },
});
child.once("error", () => {
  console.error("Could not start the ShipSense " + service + " command.");
  process.exitCode = 1;
});
child.once("exit", (code, signal) => {
  process.exitCode = code ?? (signal === "SIGINT" ? 130 : 1);
});
