import Link from "next/link";
import { FoundationStatus } from "../components/foundation-status";

export default function HomePage() {
  const hosted = process.env.SHIPSENSE_AUTH_RUNTIME === "hosted-test";

  return (
    <div className="shell">
      <header className="site-header">
        <Link className="brand" href="/">
          ShipSense
        </Link>
      </header>
      <main id="main-content" tabIndex={-1}>
        <h1>{hosted ? "Your ShipSense workspace" : "Developer foundation"}</h1>
        {hosted ? (
          <Link href="/workspace">Open workspace</Link>
        ) : (
          <FoundationStatus />
        )}
        <details className="developer-tools">
          <summary>Developer tools</summary>
          <nav aria-label="API documentation">
            <ul>
              <li>
                <Link href="/docs">Web backend Swagger UI</Link>
              </li>
              <li>
                <a href="http://127.0.0.1:8000/docs">
                  FastAPI backend Swagger UI
                </a>
              </li>
            </ul>
          </nav>
        </details>
      </main>
    </div>
  );
}
