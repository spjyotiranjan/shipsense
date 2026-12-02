export async function access<T>(
  surface: "projects" | "methods" | "inventory",
  command: object,
): Promise<T> {
  const response = await fetch("/api/access/" + surface, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(command),
    cache: "no-store",
    redirect: "error",
  });
  if (response.status === 401) {
    window.location.replace("/sign-in");
    throw new Error("Sign in to continue.");
  }
  if (!response.ok)
    throw new Error(
      response.status === 409
        ? "This change conflicts with the current state. Refresh and try again."
        : response.status === 404
          ? "This action is unavailable to your account."
          : response.status === 422
            ? "Check the values and try again."
            : "ShipSense could not complete the request. Try again.",
    );
  return response.json() as Promise<T>;
}
export function errorText(error: unknown) {
  return error instanceof Error
    ? error.message
    : "Something went wrong. Try again.";
}
export async function passkey(command: object) {
  if (location.protocol !== "https:")
    throw new Error("Open the configured HTTPS workspace to use a passkey.");
  const start = await access<{
    challenge: string;
    registration: boolean;
    options: PublicKeyCredentialCreationOptionsJSON &
      PublicKeyCredentialRequestOptionsJSON;
  }>("projects", command);
  const credential = start.registration
    ? await navigator.credentials.create({
        publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(
          start.options,
        ),
      })
    : await navigator.credentials.get({
        publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(
          start.options,
        ),
      });
  if (!(credential instanceof PublicKeyCredential))
    throw new Error("Passkey confirmation was cancelled.");
  await access("projects", {
    kind: "ceremony",
    challenge: start.challenge,
    credential: credential.toJSON(),
  });
}
