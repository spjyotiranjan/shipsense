"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

type Purpose = "register" | "reset";
type Mode = "sign-in" | Purpose;

export function PasswordForms({ flow }: Readonly<{ flow?: string }>) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>(
    flow === "register" || flow === "reset" ? flow : "sign-in",
  );
  const [proof, setProof] = useState<string>();
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const value = new URLSearchParams(window.location.hash.slice(1)).get(
      "proof",
    );
    if (value && /^[A-Za-z0-9_-]{43}$/.test(value)) {
      queueMicrotask(() => setProof(value));
      window.history.replaceState(
        null,
        "",
        window.location.pathname + window.location.search,
      );
    }
  }, []);

  function choose(next: Mode) {
    setProof(undefined);
    setMessage("");
    setMode(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setPending(true);
    setMessage("");
    const fields = new FormData(event.currentTarget);
    const email = String(fields.get("email") ?? "");
    const password = String(fields.get("password") ?? "");
    try {
      if (mode === "sign-in") {
        const csrf = await fetch("/api/auth/csrf", {
          redirect: "error",
          cache: "no-store",
          signal: AbortSignal.timeout(5000),
        });
        if (!csrf.ok) throw new Error("unavailable");
        const { csrfToken } = await csrf.json();
        if (typeof csrfToken !== "string") throw new Error("unavailable");
        const response = await fetch("/api/auth/callback/credentials", {
          method: "POST",
          body: new URLSearchParams({
            csrfToken,
            email,
            password,
            json: "true",
          }),
          redirect: "error",
          signal: AbortSignal.timeout(12_000),
        });
        const session = await fetch("/api/auth/session", {
          cache: "no-store",
          redirect: "error",
          signal: AbortSignal.timeout(5000),
        });
        const value: unknown = await session.json();
        if (
          !response.ok ||
          !session.ok ||
          !value ||
          typeof value !== "object" ||
          !("expires" in value)
        )
          throw new Error("sign-in");
        router.push("/workspace");
        return;
      }
      const body = proof
        ? { purpose: mode, stage: "confirm", token: proof, password }
        : {
            purpose: mode,
            stage: "start",
            email,
            ...(mode === "register"
              ? { fullName: String(fields.get("fullName") ?? ""), password }
              : {}),
          };
      const response = await fetch("/api/account/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        redirect: "error",
        signal: AbortSignal.timeout(9000),
      });
      if (!response.ok)
        throw new Error(response.status >= 500 ? "unavailable" : "denied");
      if (proof) {
        setProof(undefined);
        setMode("sign-in");
        setMessage(
          mode === "register"
            ? "Email verified. You can sign in now."
            : "Password changed. Sign in with your new password.",
        );
      } else {
        setMessage(
          "Check your inbox for a link. If you need another link, submit this form again in a minute.",
        );
      }
    } catch (error) {
      if (error instanceof Error && error.message === "sign-in") {
        setMessage(
          "Sign-in failed. Check your email and password, verify your email, or use your existing social sign-in.",
        );
      } else if (error instanceof Error && error.message === "denied") {
        setMessage(
          proof
            ? "This link could not be used. Request a new link in this browser."
            : "Check the details and try again.",
        );
      } else {
        setMessage(
          "ShipSense could not complete the request. Try again in a moment.",
        );
      }
    } finally {
      setPending(false);
    }
  }

  const title =
    mode === "register"
      ? proof
        ? "Verify email"
        : "Create an account"
      : mode === "reset"
        ? proof
          ? "Set a new password"
          : "Reset your password"
        : "Sign in with email";

  return (
    <section
      className="foundation-state"
      aria-labelledby="password-heading"
      aria-busy={pending}
    >
      <h2 id="password-heading">{title}</h2>
      <form
        className="password-form"
        onSubmit={submit}
        key={mode + Boolean(proof)}
      >
        {!proof && mode === "register" && (
          <label>
            Full name
            <input
              name="fullName"
              autoComplete="name"
              required
              maxLength={120}
            />
          </label>
        )}
        {!proof && (
          <label>
            Email
            <input
              name="email"
              type="email"
              autoComplete="email"
              required
              maxLength={254}
            />
          </label>
        )}
        {(mode !== "reset" || proof) && (
          <label>
            {mode === "reset" ? "New password" : "Password"}
            <input
              name="password"
              type="password"
              autoComplete={
                mode === "sign-in" ? "current-password" : "new-password"
              }
              minLength={mode === "sign-in" ? undefined : 15}
              maxLength={128}
              required
            />
          </label>
        )}
        <button type="submit" className="retry-button" disabled={pending}>
          {pending ? "Working…" : title}
        </button>
      </form>
      <div className="session-actions">
        {mode !== "sign-in" && (
          <button
            type="button"
            onClick={() => choose("sign-in")}
            disabled={pending}
          >
            Back to sign in
          </button>
        )}
        {mode !== "register" && (
          <button
            type="button"
            onClick={() => choose("register")}
            disabled={pending}
          >
            Create account
          </button>
        )}
        {mode !== "reset" && (
          <button
            type="button"
            onClick={() => choose("reset")}
            disabled={pending}
          >
            Forgot password
          </button>
        )}
        {proof && (
          <button type="button" onClick={() => choose(mode)} disabled={pending}>
            Request another link
          </button>
        )}
      </div>
      <p role="status">{message}</p>
    </section>
  );
}
