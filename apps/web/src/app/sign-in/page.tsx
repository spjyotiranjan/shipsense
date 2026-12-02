import Link from "next/link";
import { PasswordForms } from "../../components/password-forms";
import { SignInMethods } from "../../components/sign-in-methods";
import { configuredSigningKey } from "../../lib/server/configured-session-authority";
export default async function SignInPage({
  searchParams,
}: Readonly<{
  searchParams: Promise<{ error?: string; flow?: string }>;
}>) {
  const params = await searchParams;
  const enabled =
    process.env.SHIPSENSE_AUTH_RUNTIME === "hosted-test" &&
    Boolean(
      configuredSigningKey() &&
      (process.env.NEXTAUTH_SECRET?.length ?? 0) >= 32,
    );
  return (
    <main id="main-content" className="shell sign-in auth-page" tabIndex={-1}>
      <h1>Sign in to ShipSense</h1>
      {enabled ? (
        <SignInMethods rejected={Boolean(params.error)} />
      ) : (
        <p>Sign-in is unavailable in this development profile.</p>
      )}
      {enabled && process.env.SHIPSENSE_AUTH_EMAIL_ENABLED === "1" && (
        <PasswordForms flow={params.flow} />
      )}
      <Link href="/">Return to ShipSense</Link>
    </main>
  );
}
