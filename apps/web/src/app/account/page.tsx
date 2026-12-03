import Link from "next/link";
import { AccountMethods } from "../../components/account-methods";
export default function AccountPage() {
  return (
    <main className="shell sign-in" id="main-content">
      <Link href="/workspace">Workspace</Link>
      <h1>Account</h1>
      <AccountMethods />
    </main>
  );
}
