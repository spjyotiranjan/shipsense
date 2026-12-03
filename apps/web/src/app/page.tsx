import Link from "next/link";
import { ConnectionStatus } from "../components/connection-status";

export default function HomePage() {
  return (
    <div className="shell">
      <header className="site-header">
        <Link className="brand" href="/">
          ShipSense
        </Link>
      </header>
      <main id="main-content" tabIndex={-1}>
        <h1>Your ShipSense workspace</h1>
        <Link href="/workspace">Open workspace</Link>
        <details className="developer-tools">
          <summary>Developer tools</summary>
          <ConnectionStatus />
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
