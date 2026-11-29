import { SessionControls } from "../../components/session-controls";
import Link from "next/link";

export default function SignInPage() {
  return (
    <main id="main-content" className="shell sign-in" tabIndex={-1}>
      <h1>Sign in to ShipSense</h1>
      <p>Google, GitHub and email sign-in are currently unavailable.</p>
      <Link href="/">Return to ShipSense</Link>
      <SessionControls />
    </main>
  );
}
