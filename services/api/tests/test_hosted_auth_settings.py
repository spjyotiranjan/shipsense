"""Keep the existing-URI development mode explicit and narrow."""

import unittest
from urllib.parse import urlunsplit

from shipsense_api.hosted_auth_runtime import (
    SCOPED_URI_KEYS,
    hosted_database_uris,
)
from shipsense_api.mongo_database import migration_target


def mongo_uri(username: str, database: str) -> str:
    authority = f"{username}:fixture@cluster.example.mongodb.net"
    return urlunsplit(("mongodb+srv", authority, "/" + database, "", ""))


class HostedAuthSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = {
            "SHIPSENSE_MONGODB_DATABASE": "shipsense-temp",
            "SHIPSENSE_PROFILE": "local",
            "NEXTAUTH_URL": "https://localhost:3000",
            "SHIPSENSE_MONGODB_URI": mongo_uri("local-owner", "foundation"),
        }

    def test_shared_local_uri_preserves_authentication_database(self) -> None:
        for origin in ("http://localhost:3000", "https://localhost:3000"):
            with self.subTest(origin=origin):
                self.assertEqual(
                    hosted_database_uris({**self.env, "NEXTAUTH_URL": origin}),
                    (self.env["SHIPSENSE_MONGODB_URI"],),
                )

    def test_existing_uri_requires_exact_local_origin_and_cannot_mix_modes(self) -> None:
        for settings in (
            {"SHIPSENSE_PROFILE": "production"},
            {"NEXTAUTH_URL": "http://127.0.0.1:3000"},
            {"NEXTAUTH_URL": "http://example.test:3000"},
            {"NEXTAUTH_URL": "http://localhost:3000/"},
            {"NEXTAUTH_URL": "http://localhost:8080"},
            {"SHIPSENSE_MONGODB_URI": "mongodb://127.0.0.1"},
        ):
            with self.subTest(settings=tuple(settings)), self.assertRaises(ValueError):
                hosted_database_uris({**self.env, **settings})

    def test_existing_uri_does_not_implicitly_replace_scoped_credentials(self) -> None:
        with self.assertRaises(KeyError):
            hosted_database_uris(
                {**self.env, SCOPED_URI_KEYS[0]: mongo_uri("resolver", "shipsense-temp")}
            )
        scoped = {
            key: mongo_uri(f"service-{index}", "shipsense-temp")
            for index, key in enumerate(SCOPED_URI_KEYS)
        }
        settings = self.env | scoped
        self.assertEqual(hosted_database_uris(settings), tuple(scoped.values()))
        with self.assertRaises(ValueError):
            hosted_database_uris(settings | {"SHIPSENSE_MONGODB_DATABASE": "other"})
        with self.assertRaises(ValueError):
            hosted_database_uris(settings | {SCOPED_URI_KEYS[1]: scoped[SCOPED_URI_KEYS[0]]})

    def test_missing_reserved_and_invalid_database_names_are_rejected(self) -> None:
        without_database = {k: v for k, v in self.env.items() if k != "SHIPSENSE_MONGODB_DATABASE"}
        for name in ("", "Admin", "config", "local", "nested/name", "t" * 64):
            with self.subTest(name=name), self.assertRaises(ValueError):
                hosted_database_uris(without_database | {"SHIPSENSE_MONGODB_DATABASE": name})
        with self.assertRaises(ValueError):
            hosted_database_uris(without_database)

    def test_migrations_use_the_configured_target(self) -> None:
        self.assertEqual(
            migration_target(self.env), (self.env["SHIPSENSE_MONGODB_URI"], "shipsense-temp")
        )
        uri = mongo_uri("migration", "selected")
        env = self.env | {"SHIPSENSE_AUTH_MIGRATION_URI": uri}
        with self.assertRaises(ValueError):
            migration_target(env)
        self.assertEqual(
            migration_target(env | {"SHIPSENSE_MONGODB_DATABASE": "selected"}), (uri, "selected")
        )
