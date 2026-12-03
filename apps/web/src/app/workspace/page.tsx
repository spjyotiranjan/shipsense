import Link from "next/link";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { configuredBrowserOrigin } from "../../lib/server/configured-session-authority";
import { cookieToken } from "../../lib/server/session-bridge";
import { ProjectWorkspace } from "../../components/project-workspace";
import { SessionControls } from "../../components/session-controls";

export default async function WorkspacePage() {
  const origin = configuredBrowserOrigin();
  const incoming = await headers();
  const token =
    origin &&
    (await cookieToken(
      new Request(origin, {
        headers: { cookie: incoming.get("cookie") ?? "" },
      }),
      process.env.NEXTAUTH_SECRET,
    ).catch(() => null));
  if (!token) redirect("/sign-in");
  return (
    <main id="main-content" className="shell sign-in" tabIndex={-1}>
      <h1>Workspace</h1>
      <Link href="/account">Account and sign-in methods</Link>
      <ProjectWorkspace />
      <SessionControls />
    </main>
  );
}
