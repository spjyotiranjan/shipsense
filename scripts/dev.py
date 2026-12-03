"""Start one ShipSense development service using the repository settings."""

import argparse
import base64
import hashlib
import ipaddress
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import webbrowser
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from pymongo.write_concern import WriteConcern
from shipsense_api.database_schema import (
    MigrationStateError,
    initialize_runtime_schema,
    migrate,
    verify_transaction_server,
)
from shipsense_api.hosted_auth_runtime import (
    LOCAL_AUTH_ORIGINS,
    LOCAL_HTTP_ORIGIN,
    LOCAL_HTTPS_ORIGIN,
    SCOPED_URI_KEYS,
    hosted_database_uris,
)
from shipsense_api.mongo_database import configured_database, migration_target
from uvicorn import Config, Server

ROOT = Path(__file__).resolve().parents[1]
SIGN_IN_PATH = "/sign-in"
AUTH_CONFIG = (
    "SHIPSENSE_MONGODB_DATABASE",
    "NEXTAUTH_SECRET",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GITHUB_CLIENT_ID",
    "GITHUB_CLIENT_SECRET",
)
COLLECTION_PINS = {
    "SHIPSENSE_AUTH_SESSION_UUID": "auth_sessions",
    "SHIPSENSE_AUTH_AUDIT_UUID": "auth_session_audit",
    "SHIPSENSE_PROJECT_AUDIT_UUID": "access_events",
    "SHIPSENSE_ACCOUNT_SECURITY_AUDIT_UUID": "account_security_events",
}
MAIL_CONFIG = (
    "AZURE_COMMUNICATION_CONNECTION_STRING",
    "AZURE_COMMUNICATION_EMAIL_SENDER",
    "SHIPSENSE_AUTH_MAIL_KEY",
)
WEB_KEYS = frozenset(
    {
        "NEXTAUTH_SECRET",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "GITHUB_CLIENT_ID",
        "GITHUB_CLIENT_SECRET",
    }
)


WEB_PROCESS_KEYS = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "HOME",
        "PATHEXT",
        "PROGRAMFILES",
    }
)


API_ADDRESS = "127.0.0.1"
API_PORT = 8000
API_SOURCES = (
    ROOT / "services/api/src",
    ROOT / "packages/domain/src",
    ROOT / "packages/local-core/src",
)


def prepare_shared_database(env: dict[str, str], runtime_uri: str) -> dict[str, str] | None:
    target = configured_database(env)

    def connect(uri: str) -> MongoClient[dict[str, object]]:
        return MongoClient(
            uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000, socketTimeoutMS=5000
        )

    def provision() -> None:
        setup_uri, _ = migration_target(env)
        if urlsplit(setup_uri).hostname != urlsplit(runtime_uri).hostname:
            raise MigrationStateError("Setup and runtime connections must use the same host.")
        print(f"INFO event=database.initialize database={target} outcome=started", flush=True)
        with connect(setup_uri) as setup:
            verify_transaction_server(setup)
            database = setup.get_database(target, write_concern=WriteConcern("majority"))
            migrate(database, apply=True)

    try:
        with connect(runtime_uri) as client:
            verify_transaction_server(client)
            identities = initialize_runtime_schema(client[target], provision)
    except MigrationStateError as exc:
        print(f"ERROR event=database.preflight database={target} reason={exc}", file=sys.stderr)
        return None
    except (PyMongoError, ValueError, KeyError) as exc:
        print(
            f"ERROR event=database.preflight database={target} reason={type(exc).__name__}",
            file=sys.stderr,
        )
        return None
    print(f"INFO event=database.preflight database={target} outcome=ready", flush=True)
    return {variable: identities[collection] for variable, collection in COLLECTION_PINS.items()}


def serve_api() -> None:
    server = Server(
        Config(
            "shipsense_api.main:create_app",
            factory=True,
            host=API_ADDRESS,
            port=API_PORT,
            access_log=False,
            timeout_graceful_shutdown=5,
        )
    )

    def stop_on_parent_exit() -> None:
        os.read(sys.stdin.fileno(), 1)
        server.should_exit = True

    Thread(target=stop_on_parent_exit, daemon=True).start()
    server.run()


def api_source_versions() -> dict[Path, int]:
    versions = {}
    for directory in API_SOURCES:
        for path in directory.rglob("*.py"):
            try:
                versions[path] = path.stat().st_mtime_ns
            except FileNotFoundError:
                # Editors can replace or remove a file during this scan.
                continue
    return versions


def watch_api(env: dict[str, str]) -> int:
    with socket.socket() as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((API_ADDRESS, API_PORT))
        except OSError:
            print(
                f"Could not bind {API_ADDRESS}:{API_PORT}. Check for an older API shell.",
                file=sys.stderr,
            )
            return 2

    print("API reload is watching the API and shared Python source directories.", flush=True)
    versions = api_source_versions()
    try:
        while True:
            with subprocess.Popen(
                [sys.executable, __file__, "api", "--serve"],
                cwd=ROOT,
                env=env,
                stdin=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            ) as worker:
                changed = False
                try:
                    while not changed and worker.poll() is None:
                        time.sleep(0.35)
                        current = api_source_versions()
                        changed = current != versions
                        versions = current
                finally:
                    assert worker.stdin is not None
                    worker.stdin.close()
                    try:
                        worker.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait()
                if not changed:
                    print(
                        "API worker stopped. Save a Python source change to retry.", file=sys.stderr
                    )
                    while True:
                        current = api_source_versions()
                        if current != versions:
                            versions = current
                            break
                        time.sleep(0.35)
                print("Reloading FastAPI.", flush=True)
    except KeyboardInterrupt:
        return 130


def create_certificate(directory: Path) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=90))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.IPv4Address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    key_file = directory / "localhost-key.pem"
    cert_file = directory / "localhost-cert.pem"
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def local_keys() -> tuple[Path, int, int]:
    local_app_data = os.environ.get("LOCALAPPDATA")
    state = (
        Path(local_app_data)
        if local_app_data and sys.platform == "win32"
        else Path.home() / ".local" / "state"
    )
    checkout = hashlib.sha256(os.fsencode(os.path.normcase(ROOT))).hexdigest()[:16]
    parent = state / "ShipSense" / "dev"
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = parent / checkout

    if not directory.exists():
        # Two shells may start at once. Publish all keys together, so both use
        # the same complete set even if both are generating it.
        candidate = Path(tempfile.mkdtemp(prefix="keys-", dir=parent))
        try:
            create_certificate(candidate)
            signing = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            (candidate / "bff-private.pem").write_bytes(
                signing.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            (candidate / "bff-public.pem").write_bytes(
                signing.public_key().public_bytes(
                    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
                )
            )
            try:
                candidate.rename(directory)
            except OSError:
                if not directory.is_dir():
                    raise
        finally:
            if candidate.exists():
                shutil.rmtree(candidate)

    certificate = x509.load_pem_x509_certificate((directory / "localhost-cert.pem").read_bytes())
    before = int(certificate.not_valid_before_utc.timestamp())
    after = int(certificate.not_valid_after_utc.timestamp())
    if not before <= int(time.time()) < after:
        raise ValueError("Local certificate expired or system clock changed.")
    return directory, before, after


def check_sign_in(connection: HTTPConnection) -> None:
    try:
        connection.request("GET", SIGN_IN_PATH)
        if connection.getresponse().status != 200:
            raise ValueError("Sign-in route unavailable")
    finally:
        connection.close()


def open_local_browser(check: bool) -> int:
    origin = os.environ.get("NEXTAUTH_URL") or LOCAL_HTTP_ORIGIN
    if origin not in LOCAL_AUTH_ORIGINS:
        print("NEXTAUTH_URL must be a local ShipSense origin.", file=sys.stderr)
        return 2
    url = origin + SIGN_IN_PATH
    if origin == LOCAL_HTTP_ORIGIN:
        try:
            check_sign_in(HTTPConnection("localhost", 3000, timeout=8))
        except OSError, ValueError, HTTPException:
            print(f"Could not reach {url}. Start npm run dev:web first.", file=sys.stderr)
            return 1
        if check:
            print(f"Verified {url}.")
            return 0
        if not webbrowser.open(url):
            print(f"Open {url} in your browser.", file=sys.stderr)
            return 1
        print(f"Opened {url}.")
        return 0

    try:
        directory, _, _ = local_keys()
        cert_path = directory / "localhost-cert.pem"
        context = ssl.create_default_context(cafile=cert_path)
        check_sign_in(HTTPSConnection("localhost", 3000, context=context, timeout=8))
        certificate = x509.load_pem_x509_certificate(cert_path.read_bytes())
    except OSError, ValueError, HTTPException:
        print(
            "Could not verify https://localhost:3000/sign-in with this checkout's certificate. "
            "Start npm run dev:web and wait for Next.js to be ready.",
            file=sys.stderr,
        )
        return 1

    if check:
        print("Verified the checkout certificate and HTTPS sign-in page.")
        return 0

    candidates = (
        base / browser
        for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
        if (location := os.environ.get(variable))
        for base in (Path(location),)
        for browser in (
            "Google/Chrome/Application/chrome.exe",
            "Microsoft/Edge/Application/msedge.exe",
        )
    )
    executable = next((path for path in candidates if path.is_file()), None)
    if executable is None:
        print(
            "The dedicated ShipSense browser requires Chrome or Edge on Windows.", file=sys.stderr
        )
        return 1

    public_key = certificate.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    digest = hashlib.sha256(public_key).digest()
    fingerprint = base64.b64encode(digest).decode("ascii")
    profile = directory / (executable.stem + "-profile-" + digest.hex()[:12])
    try:
        subprocess.Popen(
            [
                str(executable),
                f"--user-data-dir={profile}",
                f"--ignore-certificate-errors-spki-list={fingerprint}",
                "--no-first-run",
                "--no-default-browser-check",
                "--new-window",
                url,
            ],
            env={
                name: value
                for name, value in os.environ.items()
                if name.upper() in WEB_PROCESS_KEYS
            },
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        print("Could not open the dedicated ShipSense browser.", file=sys.stderr)
        return 1
    print("Opened the ShipSense sign-in page in a dedicated browser profile.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("api", "web", "open"))
    parser.add_argument(
        "--check", action="store_true", help="Check configuration without starting a service."
    )
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.service == "open":
        return open_local_browser(args.check)
    if args.serve:
        if args.service != "api" or args.check:
            parser.error("invalid API worker arguments")
        serve_api()
        return 0

    env = os.environ.copy()
    auth_configured = any(
        env.get(name) for name in ("NEXTAUTH_SECRET", "GOOGLE_CLIENT_ID", "GITHUB_CLIENT_ID")
    )
    if not auth_configured:
        if args.check:
            print(f"ShipSense {args.service} can start without sign-in credentials.")
            return 0
        return watch_api(env) if args.service == "api" else start_web(env)

    origin = env.get("NEXTAUTH_URL") or LOCAL_HTTP_ORIGIN
    env["NEXTAUTH_URL"] = origin
    shared_connection = not any(env.get(key) for key in SCOPED_URI_KEYS)
    database_keys = (
        ("SHIPSENSE_MONGODB_URI",) if shared_connection else (*SCOPED_URI_KEYS, *COLLECTION_PINS)
    )
    required = (
        AUTH_CONFIG
        + database_keys
        + (MAIL_CONFIG if env.get("SHIPSENSE_AUTH_EMAIL_ENABLED") == "1" else ())
    )
    missing = [key for key in required if not env.get(key)]
    if origin not in LOCAL_AUTH_ORIGINS:
        print(
            "NEXTAUTH_URL must be http://localhost:3000 or https://localhost:3000.", file=sys.stderr
        )
        return 2
    if missing:
        print("Set these keys in the root .env.local: " + ", ".join(missing), file=sys.stderr)
        return 2
    if len(env["NEXTAUTH_SECRET"]) < 32:
        print("NEXTAUTH_SECRET is too short.", file=sys.stderr)
        return 2
    try:
        uris = hosted_database_uris(env)
    except KeyError, ValueError:
        print(
            "The authentication database connection settings are invalid or mixed.", file=sys.stderr
        )
        return 2
    if args.check:
        print(f"ShipSense {args.service} configuration is available.")
        return 0
    if args.service == "api" and shared_connection:
        pins = prepare_shared_database(env, uris[0])
        if pins is None:
            return 2
        env.update(pins)

    try:
        directory, before, after = local_keys()
        shared = {
            "NEXTAUTH_URL": env["NEXTAUTH_URL"],
            "SHIPSENSE_AUTH_EMAIL_ENABLED": env.get("SHIPSENSE_AUTH_EMAIL_ENABLED", "0"),
            "SHIPSENSE_AUTH_BFF_KID": "local-web",
            "SHIPSENSE_AUTH_BFF_NOT_BEFORE": str(before),
            "SHIPSENSE_AUTH_BFF_NOT_AFTER": str(after),
        }
        if args.service == "api":
            public_pem = (directory / "bff-public.pem").read_text(encoding="ascii")
        else:
            private_pem = (directory / "bff-private.pem").read_text(encoding="ascii")
    except OSError, ValueError:
        print("Could not load the per-checkout development keys.", file=sys.stderr)
        return 2

    if args.service == "api":
        api_env = {
            **env,
            **shared,
            "SHIPSENSE_PROFILE": "local",
            "SHIPSENSE_AUTH_BFF_PUBLIC_PEM": public_pem,
        }
        for unused in (
            "NEXTAUTH_SECRET",
            "GOOGLE_CLIENT_SECRET",
            "SHIPSENSE_AUTH_MIGRATION_URI",
            "ATLAS_CLIENT_ID",
            "ATLAS_CLIENT_SECRET",
            "SHIPSENSE_AUTH_BFF_PRIVATE_PEM",
        ):
            api_env.pop(unused, None)
        return watch_api(api_env)

    child_env = {
        **env,
        **shared,
        "SHIPSENSE_API_ORIGIN": "http://127.0.0.1:8000",
        "NODE_OPTIONS": "--dns-result-order=ipv4first",
        "SHIPSENSE_PROFILE": "local",
        "SHIPSENSE_AUTH_BFF_PRIVATE_PEM": private_pem,
    }
    return start_web(child_env, directory if origin == LOCAL_HTTPS_ORIGIN else None)


def start_web(env: dict[str, str], tls_directory: Path | None = None) -> int:
    command = [
        "node",
        str(ROOT / "node_modules" / "next" / "dist" / "bin" / "next"),
        "dev",
        "--hostname",
        "127.0.0.1",
        "--port",
        "3000",
    ]
    if tls_directory is not None:
        command.extend(
            [
                "--experimental-https",
                "--experimental-https-key",
                str(tls_directory / "localhost-key.pem"),
                "--experimental-https-cert",
                str(tls_directory / "localhost-cert.pem"),
            ]
        )
    cwd = ROOT / "apps" / "web"

    web_env = {
        name: value
        for name, value in env.items()
        if name.upper() in WEB_PROCESS_KEYS
        or name in WEB_KEYS
        or name
        in {
            "NEXTAUTH_URL",
            "NODE_OPTIONS",
            "SHIPSENSE_API_ORIGIN",
            "SHIPSENSE_PROFILE",
            "SHIPSENSE_AUTH_EMAIL_ENABLED",
            "SHIPSENSE_AUTH_BFF_KID",
            "SHIPSENSE_AUTH_BFF_NOT_BEFORE",
            "SHIPSENSE_AUTH_BFF_NOT_AFTER",
            "SHIPSENSE_AUTH_BFF_PRIVATE_PEM",
        }
    }
    return run_service(command, cwd, web_env)


def run_service(command: list[str], cwd: Path, env: dict[str, str]) -> int:
    try:
        return subprocess.call(command, cwd=cwd, env=env)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
