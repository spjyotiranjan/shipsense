"use client";
import { useCallback, useEffect, useState } from "react";
import { access, errorText, passkey } from "../lib/access-client";
import { SignInMethods } from "./sign-in-methods";

type Method = "google" | "github" | "password";
const methods: Method[] = ["google", "github", "password"];
function methodLabel(method: Method) {
  if (method === "password") return "Email and password";
  return method === "google" ? "Google" : "GitHub";
}
type State = {
  email: string;
  connected: Method[];
  active: null | {
    _id: string;
    target: Method;
    verify: Method;
    purpose: string;
    stage: string;
  };
  events: { _id: string; at: string; action: string }[];
};
export function AccountMethods() {
  const [state, setState] = useState<State | null>(null),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  const [token, setToken] = useState(""),
    [verify, setVerify] = useState<Method>("google");
  const refresh = useCallback(async () => {
    const view = await access<State>("methods", { kind: "methods" });
    setState(view);
    setVerify((v) => (view.connected.includes(v) ? v : view.connected[0]));
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const proof = new URLSearchParams(location.hash.slice(1)).get("proof");
      const providerError = new URLSearchParams(location.search).has("error");
      if (proof || providerError) history.replaceState(null, "", "/account");
      if (proof) setToken(proof);
      if (providerError)
        setMessage(
          "Provider verification could not be completed. Retry or cancel the change.",
        );
      void refresh().catch((e) => setMessage(errorText(e)));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [refresh]);
  async function run(f: () => Promise<unknown>, success = "") {
    setBusy(true);
    setMessage("");
    try {
      await f();
      await refresh();
      setMessage(success);
    } catch (e) {
      setMessage(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  const active = state?.active;
  const call = (kind: string, extra: object = {}) =>
    access<{ state?: string }>("methods", {
      kind,
      intent: active?._id,
      ...extra,
    });
  const current = active?.stage === "reauth" ? active.verify : active?.target;
  return (
    <>
      <h2>Sign-in methods</h2>
      <p role="status">{message}</p>
      {!state ? (
        <button onClick={() => void run(refresh)}>Reload account</button>
      ) : (
        <fieldset disabled={busy}>
          <legend>{state.email}</legend>
          {!active ? (
            <>
              <label>
                Confirm changes with{" "}
                <select
                  value={verify}
                  onChange={(e) => setVerify(e.target.value as Method)}
                >
                  {state.connected.map((m) => (
                    <option key={m} value={m}>
                      {methodLabel(m)}
                    </option>
                  ))}
                </select>
              </label>
              <ul>
                {methods.map((m) => {
                  const connected = state.connected.includes(m);
                  return (
                    <li key={m}>
                      {methodLabel(m)} · {connected ? "Connected" : "Available"}{" "}
                      <button
                        disabled={connected && verify === m}
                        onClick={() =>
                          void run(() =>
                            access("methods", {
                              kind: "beginMethod",
                              target: m,
                              verifyWith: verify,
                              purpose: connected ? "remove" : "add",
                            }),
                          )
                        }
                      >
                        {connected ? "Remove" : "Connect"}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </>
          ) : (
            <>
              <h3>
                {active.purpose === "add" ? "Connect" : "Remove"}{" "}
                {methodLabel(active.target)}
              </h3>
              {active.stage === "confirm" ? (
                <button
                  onClick={() =>
                    void run(async () => {
                      await call("confirmMethod");
                      location.replace("/sign-in");
                    })
                  }
                >
                  Confirm change and sign in again
                </button>
              ) : (
                <>
                  <p>
                    {active.stage === "reauth"
                      ? "Verify your current sign-in method."
                      : "Verify the method you are adding."}
                  </p>
                  {current === "password" ? (
                    <>
                      {active.stage === "target" && (
                        <button
                          onClick={() =>
                            void run(
                              () => call("sendMailbox"),
                              "Check your inbox and open the link in this browser.",
                            )
                          }
                        >
                          Send verification email
                        </button>
                      )}
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          const password = String(
                            new FormData(e.currentTarget).get("password"),
                          );
                          void run(() =>
                            call(
                              active.stage === "reauth"
                                ? "verifyPassword"
                                : "mailboxProof",
                              { password, token },
                            ),
                          );
                        }}
                      >
                        <label>
                          {active.stage === "reauth"
                            ? "Current password"
                            : "New password (15 or more characters)"}
                          <input
                            required
                            name="password"
                            type="password"
                            autoComplete={
                              active.stage === "reauth"
                                ? "current-password"
                                : "new-password"
                            }
                            minLength={active.stage === "reauth" ? 1 : 15}
                          />
                        </label>
                        <button disabled={active.stage === "target" && !token}>
                          Verify
                        </button>
                      </form>
                    </>
                  ) : (
                    current && (
                      <SignInMethods
                        rejected={false}
                        intent={active._id}
                        only={current}
                      />
                    )
                  )}
                </>
              )}
              <button onClick={() => void run(() => call("cancelMethod"))}>
                Cancel change
              </button>
            </>
          )}
        </fieldset>
      )}
      <h2>Approval passkey</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const grant = String(new FormData(form).get("grant"));
          void run(async () => {
            await passkey({ kind: "enroll", token: grant });
            form.reset();
          }, "Passkey enrolled.");
        }}
      >
        <label>
          One-use enrollment grant
          <input name="grant" required type="password" autoComplete="off" />
        </label>
        <button disabled={busy}>Enroll passkey</button>
      </form>
      <h2>Account security history</h2>
      <ul>
        {state?.events.map((e) => (
          <li key={e._id}>
            {new Date(e.at).toLocaleString()} · {e.action}
          </li>
        ))}
      </ul>
    </>
  );
}
