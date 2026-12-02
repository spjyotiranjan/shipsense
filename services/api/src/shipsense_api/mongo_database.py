"""Server-side selection of the exact configured MongoDB database."""

import re
from collections.abc import Mapping
from urllib.parse import urlsplit

DATABASE_ENV = "SHIPSENSE_MONGODB_DATABASE"


def validate_database_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,62}", name) or name.lower() in {
        "admin",
        "config",
        "local",
    }:
        raise ValueError(f"Set {DATABASE_ENV} to a valid MongoDB database name.")
    return name


def configured_database(env: Mapping[str, str]) -> str:
    return validate_database_name(env.get(DATABASE_ENV, ""))


def migration_target(env: Mapping[str, str]) -> tuple[str, str]:
    database = configured_database(env)
    dedicated = env.get("SHIPSENSE_AUTH_MIGRATION_URI")
    uri = dedicated or env.get("SHIPSENSE_MONGODB_URI", "")
    parsed = urlsplit(uri)
    if (
        env.get("SHIPSENSE_PROFILE", "local") != "local"
        or parsed.scheme != "mongodb+srv"
        or not parsed.hostname
        or not parsed.username
        or not parsed.password
        or parsed.fragment
        or (dedicated and parsed.path not in ("", "/", f"/{database}"))
    ):
        raise ValueError("Invalid hosted MongoDB migration settings.")
    return uri, database
