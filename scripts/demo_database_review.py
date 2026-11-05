#!/usr/bin/env python3
"""Offline-only review gate. No driver imports, subprocesses, sockets or SQL execution.

The fixture contract models the REQUIRED catalog, not an observed PostgreSQL
catalog. SQL byte pins reject changed/unexpected statements; this is not a
general SQL parser and does not establish server acceptance of the statements.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "config/database/demo-local"
PREFIX = "personai_demo_local_"
OWNER = PREFIX + "owner"
API = PREFIX + "api"
WEB = PREFIX + "web"
APP_DML = {
    "inbody_profiles": ["SELECT", "INSERT", "UPDATE"],
    "workout_records": ["SELECT", "INSERT"],
    "body_profiles": ["SELECT", "INSERT", "UPDATE", "DELETE"],
    "body_measurements": ["SELECT", "INSERT", "UPDATE"],
}
AUTH_COLUMNS = {
    "user": ["id", "name", "email", "emailVerified", "image", "createdAt", "updatedAt"],
    "session": ["id", "expiresAt", "token", "createdAt", "updatedAt", "ipAddress", "userAgent", "userId"],
    "account": ["id", "accountId", "providerId", "userId", "accessToken", "refreshToken", "idToken", "accessTokenExpiresAt", "refreshTokenExpiresAt", "scope", "password", "createdAt", "updatedAt"],
    "verification": ["id", "identifier", "value", "expiresAt", "createdAt", "updatedAt"],
    "jwks": ["id", "publicKey", "privateKey", "createdAt", "expiresAt"],
}
CHAIN = {"0001": None, "0002": "0001", "0003": "0002", "0004": "0003"}
# Independent review pins, populated at review time, never from submitted fixtures.
REVIEWED_FILES = {
    "00-roles.sql": "5986b0c7ff56b124e52bda08dbff9e98b35b7e37b7e375cb50fd2d9bf1d05f85",
    "01-database.sql": "bf4905b3640cb04daf667795ff42896beee03e7c79794e085e0cc3deeb1ffb65",
    "10-schemas.sql": "7c2c2984d7aec13c28f9f13b8c7ee606dac066608cda3d2a0e6c9ec92be09399",
    "20-better-auth.generated.NOT_APPROVED.sql": "49d89b5e28296f096f7f770e6b62cf5c824cc89badfd523943e741d7ab8a790c",
    "21-better-auth-install.NOT_APPROVED.sql": "ad43095eea01580e24db7492eb7679b00034d7437544e576c1d630cf1712d76a",
    "30-runtime-grants-rls.sql": "3365a7343a72b5d9832bccb47e6a7e368fd57fd44a792df9753c3e4e4c58b5fc",
    "pg_hba.conf": "2ed62d6e14af20607489ac514cda00684e1bd8192b7f4f89cb6d79f649cf2c9d",
    "postgresql.conf": "cba922b4d2156c53f76c82c49fe2f3a27c3c3137eb13673f2f65b67bc003bf84"
}


class Rejected(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise Rejected(code)


def validate_target(target):
    expected = {
        "postgres_version": "17.11", "host": "127.0.0.1", "port": 55433,
        "database": "personai_demo_release", "auth_schema": "personai_auth",
        "api_schema": "public", "migration_head": "0004",
        "runtime_root": "/Users/yincheng/.local/share/personai-runtime/demo-local/",
    }
    require(type(target) is dict and json.dumps(target, sort_keys=True) ==
            json.dumps(expected, sort_keys=True), "E_TARGET")


def validate_database_url(value, consumer):
    """Validate in memory only; never include a rejected URL in an exception."""
    require(consumer in ("web", "api", "migrator"), "E_CONSUMER")
    try:
        parsed = urlsplit(value)
        scheme = "postgresql" if consumer == "web" else "postgresql+psycopg"
        require(parsed.scheme == scheme and parsed.hostname == "127.0.0.1"
                and parsed.port == 55433 and parsed.path == "/personai_demo_release"
                and parsed.username == PREFIX + consumer and bool(parsed.password)
                and not parsed.query and not parsed.fragment
                and not re.search(r"[\s\x00-\x1f\x7f]", value), "E_DATABASE_URL")
    except Rejected:
        raise
    except Exception:
        raise Rejected("E_DATABASE_URL") from None


def expected_catalog():
    roles = {}
    for name in ("bootstrap", "owner", "migrator", "web", "api"):
        roles[PREFIX + name] = {
            "superuser": name == "bootstrap", "bypassrls": False,
            "createdb": name == "bootstrap", "createrole": name == "bootstrap",
            "replication": False, "login": name != "owner",
            "inherit": name == "bootstrap",
            "connection_limit": 5 if name == "web" else 15 if name == "api" else -1,
        }
    tables = {}
    for table, commands in APP_DML.items():
        tables["public." + table] = {
            "owner": OWNER, "rls": True, "force_rls": True,
            "grants": {API: list(commands)},
            "policies": {command: {"roles": [API],
                "using": None if command == "INSERT" else "true",
                "check": "true" if command in ("INSERT", "UPDATE") else None}
                for command in commands},
        }
    tables["public.alembic_version"] = {
        "owner": OWNER, "rls": False, "force_rls": False, "grants": {}, "policies": {},
    }
    for table, columns in AUTH_COLUMNS.items():
        tables["personai_auth." + table] = {
            "owner": OWNER, "rls": False, "force_rls": False,
            "columns": list(columns),
            "grants": {WEB: ["SELECT", "INSERT"] if table == "jwks" else ["SELECT", "INSERT", "UPDATE", "DELETE"]},
            "policies": {},
        }
    return {
        "roles": roles,
        "memberships": [{"role": OWNER, "member": PREFIX + "migrator", "admin": False, "inherit": False, "set": True}],
        "database_owner": OWNER, "database_public_acl": [],
        "database_connect": [OWNER, PREFIX + "migrator", WEB, API],
        "database_create": [], "database_temp": [],
        "schema_owners": {"public": OWNER, "personai_auth": OWNER},
        "schema_grants": {"public": {API: ["USAGE"]}, "personai_auth": {WEB: ["USAGE"]}},
        "tables": tables, "sequences": {}, "routines": {},
        "future_runtime_grants": [], "future_public_grants": [],
        "auth_indexes": ["user_pkey", "user_email_key", "session_pkey", "session_token_key", "account_pkey", "verification_pkey", "jwks_pkey", "session_userId_idx", "account_userId_idx", "verification_identifier_idx"],
        "auth_foreign_keys": {"session.userId": "user.id ON DELETE CASCADE", "account.userId": "user.id ON DELETE CASCADE"},
    }


def validate_catalog(catalog):
    expected = expected_catalog()
    require(isinstance(catalog, dict) and set(catalog) == set(expected), "E_CATALOG_SHAPE")
    for name in expected:
        # Exact types reject NULL and truthy strings instead of treating them as flags.
        require(json.dumps(catalog[name], sort_keys=True) == json.dumps(expected[name], sort_keys=True), "E_CATALOG_" + name.upper())


def validate_chain(sources):
    require(len(sources) == 4, "E_REVISION_COUNT")
    actual = {}
    for raw in sources.values():
        module = ast.parse(raw)
        values = {}
        for node in module.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
                        require(target.id not in values, "E_DUPLICATE_REVISION_ASSIGNMENT")
                        values[target.id] = ast.literal_eval(node.value)
        require(set(values) == {"revision", "down_revision"}, "E_REVISION_METADATA")
        require(values["revision"] not in actual, "E_DUPLICATE_REVISION")
        actual[values["revision"]] = values["down_revision"]
    require(actual == CHAIN, "E_REVISION_CHAIN")


def validate_generated_auth(raw):
    require("--" not in raw and "/*" not in raw, "E_AUTH_COMMENTS")
    tables = re.findall(r'create table "([a-z]+)" \((.*?)\);', raw, re.S)
    require(len(tables) == 5 and {t for t, _ in tables} == set(AUTH_COLUMNS), "E_AUTH_TABLES")
    for name, body in tables:
        columns = re.findall(r'(?:^|, )"([A-Za-z]+)" (?:uuid|text|boolean|timestamptz)', body)
        require(columns == AUTH_COLUMNS[name], "E_AUTH_COLUMNS")
        require('"id" uuid default pg_catalog.gen_random_uuid() not null primary key' in body, "E_AUTH_ID")
        if name in ("session", "account"):
            require('"userId" uuid not null references "user" ("id") on delete cascade' in body, "E_AUTH_FOREIGN_KEY")
        if name == "user":
            require('"email" text not null unique' in body, "E_AUTH_EMAIL_UNIQUE")
        if name == "session":
            require('"token" text not null unique' in body, "E_AUTH_TOKEN_UNIQUE")
    indexes = re.findall(r'create index "([^"]+)" on "([^"]+)" \("([^"]+)"\);', raw)
    require(indexes == [("session_userId_idx", "session", "userId"), ("account_userId_idx", "account", "userId"), ("verification_identifier_idx", "verification", "identifier")], "E_AUTH_INDEXES")
    require(len([s for s in raw.split(';') if s.strip()]) == 8, "E_AUTH_STATEMENTS")


def validate_review_files(files):
    require(set(files) == set(REVIEWED_FILES) and len(files) >= 8, "E_FILE_SET")
    for name, raw in files.items():
        require(hashlib.sha256(raw).hexdigest() == REVIEWED_FILES[name], "E_REVIEWED_BYTES")


def validate_package(directory=INPUTS):
    contract = json.loads((directory / "contract.json").read_text())
    require(set(contract) == {"phase", "status", "target", "expected_catalog", "sql_applied", "credentials_generated"}, "E_CONTRACT_SHAPE")
    require(contract["phase"] == "2C-3A" and contract["status"] == "REVIEW ONLY", "E_PHASE")
    require(contract["sql_applied"] is False and contract["credentials_generated"] is False, "E_PHASE_BOUNDARY")
    validate_target(contract["target"])
    validate_catalog(contract["expected_catalog"])
    files = {}
    for path in directory.iterdir():
        if path.suffix in (".sql", ".conf"):
            require(path.is_file() and not path.is_symlink(), "E_FILE_TYPE")
            files[path.name] = path.read_bytes()
    validate_review_files(files)
    validate_generated_auth(files["20-better-auth.generated.NOT_APPROVED.sql"].decode())
    # Exact byte review also rejects any secret, resource reference or extra SQL
    # inserted after review, even when a submitter recalculates a separate manifest.
    return {"result": "PASS (offline contract only)", "sql_applied": False,
            "auth_sql": "NOT APPROVED", "runtime": "NOT VERIFIED", "e2e": "NOT VERIFIED"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-fixture", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.catalog_fixture:
            validate_catalog(json.loads(args.catalog_fixture.read_text()))
        result = validate_package()
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:
        # Deliberately redact paths, SQL, URL values and exception payloads.
        print("FAIL E_DATABASE_REVIEW")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
