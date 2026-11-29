"use client";

import { useState } from "react";

export function SessionControls() {
  const [pending, setPending] = useState<"check" | "signout" | null>(null);
  const [message, setMessage] = useState("");
  async function checkSession() {
    if (pending) return;
    setPending("check");
    setMessage("");
    try {
      const response = await fetch("/api/auth/session", {
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error();
      const value: unknown = await response.json();
      if (!value || typeof value !== "object") throw new Error();
      if ("state" in value && value.state === "signed_out") {
        setMessage("There is no active ShipSense session in this browser.");
      } else if (
        "expires" in value &&
        typeof value.expires === "string" &&
        Date.parse(value.expires) > Date.now()
      ) {
        setMessage("Your ShipSense session is active.");
      } else {
        throw new Error();
      }
    } catch {
      setMessage("ShipSense could not verify your session. Check again.");
    } finally {
      setPending(null);
    }
  }

  async function signOut() {
    if (pending) return;
    setPending("signout");
    setMessage("");
    try {
      const response = await fetch("/api/auth/signout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(5000),
      });
      const value: unknown = await response.json();
      if (
        response.ok &&
        value &&
        typeof value === "object" &&
        "state" in value &&
        value.state === "revoked"
      ) {
        setMessage(
          "Signed out of ShipSense. Your provider account remains separate.",
        );
      } else if (
        response.status === 503 &&
        value &&
        typeof value === "object" &&
        "state" in value &&
        value.state === "revocation_unconfirmed"
      ) {
        setMessage(
          "Browser session cleared. ShipSense could not confirm server sign-out.",
        );
      } else {
        setMessage(
          "Sign-out could not be confirmed. Retry clearing this browser session.",
        );
      }
    } catch {
      setMessage(
        "Sign-out could not be confirmed. Retry clearing this browser session.",
      );
    } finally {
      setPending(null);
    }
  }
  return (
    <section
      className="foundation-state"
      aria-labelledby="session-heading"
      aria-busy={pending !== null}
    >
      <h2 id="session-heading">Browser session</h2>
      <div className="session-actions">
        <button
          className="retry-button"
          type="button"
          onClick={checkSession}
          aria-disabled={pending !== null}
        >
          {pending === "check" ? "Checking session…" : "Check session"}
        </button>
        <button
          className="retry-button"
          type="button"
          onClick={signOut}
          aria-disabled={pending !== null}
        >
          {pending === "signout" ? "Signing out…" : "Sign out"}
        </button>
      </div>
      <p role="status" aria-live="polite">
        {message}
      </p>
    </section>
  );
}
