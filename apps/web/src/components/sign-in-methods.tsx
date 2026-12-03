"use client";

import { useState } from "react";

const providers = { google: "Google", github: "GitHub" } as const;
type Provider = keyof typeof providers;

export function SignInMethods({
  rejected,
  intent,
  only,
}: Readonly<{ rejected: boolean; intent?: string; only?: Provider }>) {
  const [pending, setPending] = useState<Provider | null>(null);
  const [message, setMessage] = useState(
    rejected
      ? "Sign-in could not be completed. Try again with your existing sign-in method."
      : "",
  );

  async function start(provider: Provider) {
    if (pending) return;
    setPending(provider);
    setMessage("");
    try {
      const csrf = await fetch("/api/auth/csrf", {
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(5000),
      });
      if (!csrf.ok) throw new Error();
      const data: unknown = await csrf.json();
      if (
        !data ||
        typeof data !== "object" ||
        !("csrfToken" in data) ||
        typeof data.csrfToken !== "string"
      )
        throw new Error();
      const response = await fetch("/api/auth/signin/" + provider, {
        method: "POST",
        headers: intent ? { "X-ShipSense-Method-Intent": intent } : {},
        body: new URLSearchParams({ csrfToken: data.csrfToken, json: "true" }),
        redirect: "error",
        signal: AbortSignal.timeout(15_000),
      });
      if (!response.ok) throw new Error();
      const result: unknown = await response.json();
      if (
        !result ||
        typeof result !== "object" ||
        !("url" in result) ||
        typeof result.url !== "string"
      )
        throw new Error();
      const target = new URL(result.url);
      if (
        target.origin !==
        (provider === "google"
          ? "https://accounts.google.com"
          : "https://github.com")
      )
        throw new Error();
      window.location.assign(target);
      return;
    } catch {
      setMessage("ShipSense could not start sign-in. Try again in a moment.");
    }
    setPending(null);
  }

  return (
    <div className="social-sign-in" aria-busy={pending !== null}>
      <div className="session-actions">
        {(only ? [only] : (Object.keys(providers) as Provider[])).map(
          (provider) => (
            <button
              className="retry-button"
              type="button"
              aria-disabled={pending !== null}
              key={provider}
              onClick={() => start(provider)}
            >
              {pending === provider
                ? "Connecting…"
                : "Continue with " + providers[provider]}
            </button>
          ),
        )}
      </div>
      <p role="status" aria-live="polite">
        {message}
      </p>
    </div>
  );
}
