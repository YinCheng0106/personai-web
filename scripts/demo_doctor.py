#!/usr/bin/env python3
"""Offline configuration checks only. Never import either application."""

from __future__ import annotations

import argparse
import ipaddress
import os
from pathlib import Path
import re
import stat
import sys
from typing import NamedTuple
from urllib.parse import unquote, urlsplit


MAX_ENV_BYTES = 1024 * 1024
WEB_REQUIRED = (
    "DATABASE_URL", "BETTER_AUTH_SECRET", "BETTER_AUTH_URL",
    "NEXT_PUBLIC_BETTER_AUTH_URL", "BETTER_AUTH_TRUSTED_ORIGINS",
    "AUTH_ISSUER", "AUTH_AUDIENCE", "NEXT_PUBLIC_API_BASE", "NEXT_PUBLIC_WS_BASE",
)
API_REQUIRED = (
    "DATABASE_URL", "AUTH_ISSUER", "AUTH_AUDIENCE", "AUTH_JWKS_URL", "CORS_ORIGINS",
)
LOOPBACK_HOSTS = frozenset(("localhost", "127.0.0.1", "::1"))
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
DB_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
DEMO_NAME = re.compile(r"(?:demo|demo_[a-z0-9_]+|[a-z][a-z0-9_]*_demo(?:_[a-z0-9_]+)?)\Z")
BAD_PERCENT = re.compile(r"%(?![0-9a-fA-F]{2})")
QUICK_TUNNEL = re.compile(r"(?i)(?:^|[^a-z0-9-])(?:[a-z0-9-]+\.)*trycloudflare\.com(?:\.?)(?=[:/\s,#?\"']|$)")


class Diagnostic(NamedTuple):
    status: str
    code: str
    message: str


class Policy(NamedTuple):
    mode: str
    db_host: str
    db_port: int
    db_name: str
    db_isolation: str


class URL(NamedTuple):
    scheme: str
    host: str
    port: int
    path: str


def fail(code: str, message: str) -> Diagnostic:
    return Diagnostic("FAIL", code, message)


def parse_env(text: str, label: str) -> tuple[dict[str, str], list[Diagnostic]]:
    """A deliberately small literal dotenv subset; no expansion or execution.

    Diagnostics contain only fixed labels and line numbers, never input text,
    arbitrary key names, exception messages or paths.
    """
    values: dict[str, str] = {}
    errors: list[Diagnostic] = []
    seen: set[str] = set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        where = f"{label} line {number}"
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not KEY.fullmatch(name):
            errors.append(fail("E_ENV_SYNTAX", f"{where}: expected a literal KEY=value assignment."))
            continue
        if name in seen:
            errors.append(fail("E_ENV_DUPLICATE", f"{where}: duplicate assignment is ambiguous."))
        seen.add(name)
        valid = True
        if value.startswith(("'", '"')):
            quote = value[0]
            end = value.find(quote, 1)
            tail = value[end + 1:] if end >= 0 else ""
            if end < 0 or (tail and not re.fullmatch(r"\s+#.*", tail)):
                valid = False
            else:
                value = value[1:end]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
            # dotenv implementations disagree on an embedded unquoted '#'.
            if any(c.isspace() for c in value) or any(c in value for c in "'\"#;|&<>()"):
                valid = False
        if any(c in value for c in "$`\\") or any(ord(c) < 32 or ord(c) == 127 for c in value):
            valid = False
        if not valid:
            errors.append(fail("E_ENV_SYNTAX", f"{where}: unsupported quoting, shell syntax or control character."))
            continue
        values[name] = value
    return values, errors


def read_env(path: Path, label: str) -> tuple[dict[str, str], list[Diagnostic]]:
    """Only explicitly supplied, bounded, regular UTF-8 files are read."""
    try:
        flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                return {}, [fail("E_ENV_FILE", f"{label}: a regular UTF-8 file is required.")]
            data = source.read(MAX_ENV_BYTES + 1)
        if len(data) > MAX_ENV_BYTES:
            return {}, [fail("E_ENV_FILE", f"{label}: environment file exceeds the size limit.")]
        return parse_env(data.decode("utf-8"), label)
    except (OSError, ValueError, UnicodeError):
        return {}, [fail("E_ENV_FILE", f"{label}: cannot read a regular UTF-8 environment file.")]


def _host_valid(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        # Browser URL parsers can reinterpret numeric/hex hosts as IPv4.
        if re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", host.split(".")[-1]):
            return False
        return bool(len(host) <= 253 and all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in host.split(".")
        ))


def parse_url(value: str, schemes: tuple[str, ...], path: str = "") -> URL | None:
    """Strict canonical origin, or the single exact JWKS endpoint."""
    try:
        if (not value or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
                or any(c in value for c in "\\?#%") or not value.isascii()):
            return None
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (parts.scheme not in schemes or not _host_valid(host)
                or parts.username is not None or parts.password is not None
                or parts.path != path or parts.query or parts.fragment):
            return None
        port = parts.port
        if port is not None and not 1 <= port <= 65535:
            return None
        host_literal = f"[{host}]" if ":" in host else host
        authority = host_literal + (f":{port}" if port is not None else "")
        # Reject empty/zero-padded ports, case and parser/browser discrepancies.
        if parts.netloc != authority or value != f"{parts.scheme}://{authority}{path}":
            return None
        return URL(parts.scheme, host, port or (443 if parts.scheme in ("https", "wss") else 80), path)
    except ValueError:
        return None


def _public_host(host: str) -> bool:
    """Syntactic public-host check only; deliberately never resolve DNS."""
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host and not (host in LOOPBACK_HOSTS or host.endswith((".localhost", ".local", ".internal")))


def _placeholder(value: str) -> bool:
    return value.lower() in {"password", "secret", "changeme", "change_me", "replace_me"} or value.upper().startswith("CHANGE_ME")


def validate_database(value: str, label: str, policy: Policy) -> tuple[tuple[str, int, str] | None, list[Diagnostic]]:
    errors: list[Diagnostic] = []
    where = f"{label} DATABASE_URL"
    try:
        if (not value.isascii() or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
                or "\\" in value or BAD_PERCENT.search(value)):
            raise ValueError
        parts = urlsplit(value)
        schemes = ("postgres", "postgresql") if label == "Web" else ("postgres", "postgresql", "postgresql+psycopg")
        host = parts.hostname or ""
        port = parts.port
        name = parts.path[1:]
        if (parts.scheme not in schemes or not _host_valid(host) or port is None
                or not 1 <= port <= 65535 or not DB_NAME.fullmatch(name)):
            raise ValueError
        credentials, sep, authority = parts.netloc.rpartition("@")
        user, colon, password = credentials.partition(":")
        host_literal = f"[{host}]" if ":" in host else host
        if authority != f"{host_literal}:{port}" or not sep or not colon or "@" in credentials:
            raise ValueError
        # Reserved delimiters must be percent encoded in credentials.
        allowed = re.compile(r"(?:[A-Za-z0-9_.~!$&'()*+,;=:-]|%[0-9a-fA-F]{2})+\Z")
        if (not allowed.fullmatch(user) or not allowed.fullmatch(password)
                or ":" in user or _placeholder(unquote(password))
                or any(ord(c) < 32 or ord(c) == 127 for c in unquote(user + password))):
            errors.append(fail("E_DB_CREDENTIALS", f"{where}: explicit non-placeholder credentials are required."))
        if "?" in value or "#" in value:
            errors.append(fail("E_DB_PARAMETERS", f"{where}: query parameters and fragments are forbidden, including empty delimiters."))
        if host not in LOOPBACK_HOSTS or host != policy.db_host:
            errors.append(fail("E_DB_HOST", f"{where}: target must exactly match the approved loopback host."))
        if port != policy.db_port:
            errors.append(fail("E_DB_PORT", f"{where}: port differs from the explicitly approved port."))
        if name != policy.db_name:
            errors.append(fail("E_DB_NAME", f"{where}: database differs from the explicitly approved demo database."))
        return (host, port, name), errors
    except ValueError:
        return None, [fail("E_DB_URL", f"{where}: invalid PostgreSQL URL; explicit host, port, credentials and database are required.")]


def validate(web: dict[str, str], api: dict[str, str], policy: Policy) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    if (policy.mode not in ("local", "public") or policy.db_host not in LOOPBACK_HOSTS
            or not 1 <= policy.db_port <= 65535 or not DEMO_NAME.fullmatch(policy.db_name)
            or policy.db_isolation != "isolated-demo"):
        diagnostics.append(fail("E_DB_POLICY", "Explicit loopback host, valid port, demo-named database and isolated-demo declaration are required."))
    for label, env, required in (("Web", web, WEB_REQUIRED), ("API", api, API_REQUIRED)):
        for key in required:
            if not env.get(key, "").strip():
                diagnostics.append(fail("E_REQUIRED", f"{label} {key}: explicit nonempty value is required; runtime defaults are not accepted."))
        # Unknown keys are never emitted, even if they contain terminal controls.
        for value in env.values():
            if QUICK_TUNNEL.search(unquote(value)):
                diagnostics.append(fail("E_QUICK_TUNNEL", f"{label}: obsolete Quick Tunnel hostname is forbidden."))
                break

    secret = web.get("BETTER_AUTH_SECRET", "")
    if secret and (len(secret) < 32 or secret != secret.strip() or _placeholder(secret)):
        diagnostics.append(fail("E_AUTH_SECRET", "Web BETTER_AUTH_SECRET: a non-placeholder secret of at least 32 characters is required."))
    urls: dict[str, URL] = {}

    def check_url(env: dict[str, str], key: str, label: str, schemes: tuple[str, ...], path: str = "") -> URL | None:
        value = env.get(key, "")
        if not value:
            return None
        result = parse_url(value, schemes, path)
        if result is None:
            diagnostics.append(fail("E_URL", f"{label} {key}: invalid canonical URL, scheme, path, credentials or parameters."))
            return None
        if policy.mode == "public" and (result.scheme not in ("https", "wss") or not _public_host(result.host)):
            diagnostics.append(fail("E_PUBLIC_TRANSPORT", f"{label} {key}: public demos require HTTPS/WSS and a syntactically public host."))
        if policy.mode == "local" and result.host not in LOOPBACK_HOSTS:
            diagnostics.append(fail("E_LOCAL_ORIGIN", f"{label} {key}: local mode permits only literal loopback hosts."))
        return result

    for key in ("BETTER_AUTH_URL", "NEXT_PUBLIC_BETTER_AUTH_URL", "AUTH_ISSUER", "NEXT_PUBLIC_API_BASE", "NEXT_PUBLIC_WS_BASE"):
        result = check_url(web, key, "Web", ("ws", "wss") if key == "NEXT_PUBLIC_WS_BASE" else ("http", "https"))
        if result:
            urls[key] = result
    check_url(api, "AUTH_ISSUER", "API", ("http", "https"))
    check_url(api, "AUTH_JWKS_URL", "API", ("http", "https"), "/api/auth/jwks")
    auth_origin = web.get("BETTER_AUTH_URL", "")
    if auth_origin and web.get("NEXT_PUBLIC_BETTER_AUTH_URL") and auth_origin != web["NEXT_PUBLIC_BETTER_AUTH_URL"]:
        diagnostics.append(fail("E_AUTH_ORIGIN", "Better Auth server and browser origins must match exactly."))
    if (web.get("AUTH_ISSUER") and api.get("AUTH_ISSUER")
            and (web["AUTH_ISSUER"] != api["AUTH_ISSUER"] or web["AUTH_ISSUER"] != auth_origin)):
        diagnostics.append(fail("E_JWT_ISSUER", "Web/API JWT issuers must exactly match the Better Auth origin."))
    audiences = (web.get("AUTH_AUDIENCE", ""), api.get("AUTH_AUDIENCE", ""))
    if all(audiences) and (audiences[0] != audiences[1] or any(
            value != value.strip() or any(c.isspace() for c in value) or "," in value for value in audiences)):
        diagnostics.append(fail("E_JWT_AUDIENCE", "Web/API JWT audiences must be the same unambiguous scalar."))
    if api.get("AUTH_JWKS_URL") and auth_origin and api["AUTH_JWKS_URL"] != auth_origin + "/api/auth/jwks":
        diagnostics.append(fail("E_JWKS", "API JWKS must be the Better Auth origin plus /api/auth/jwks."))
    base, ws = urls.get("NEXT_PUBLIC_API_BASE"), urls.get("NEXT_PUBLIC_WS_BASE")
    if base and ws and (base.host != ws.host or base.port != ws.port or
                       {"http": "ws", "https": "wss"}[base.scheme] != ws.scheme):
        diagnostics.append(fail("E_API_WS", "API and WebSocket schemes, hosts and effective ports must correspond."))
    if urls.get("BETTER_AUTH_URL") and base and urls["BETTER_AUTH_URL"].scheme == "https" and base.scheme != "https":
        diagnostics.append(fail("E_MIXED_CONTENT", "An HTTPS Web origin requires HTTPS API and WSS WebSocket transport."))

    origin_lists: dict[str, set[str]] = {}
    for label, env, key in (("Web", web, "BETTER_AUTH_TRUSTED_ORIGINS"), ("API", api, "CORS_ORIGINS")):
        if not env.get(key):
            continue
        entries = [item.strip() for item in env[key].split(",")]
        if not all(entries) or len(entries) != len(set(entries)):
            diagnostics.append(fail("E_ORIGIN_LIST", f"{label} {key}: empty or duplicate origins are ambiguous."))
        valid_entries: set[str] = set()
        for entry in entries:
            if check_url({key: entry}, key, label, ("http", "https")):
                valid_entries.add(entry)
        origin_lists[key] = valid_entries
        if auth_origin and auth_origin not in valid_entries:
            diagnostics.append(fail("E_ORIGIN_MISSING", f"{label} {key}: the Better Auth Web origin must be explicitly included."))
    if len(origin_lists) == 2 and origin_lists["BETTER_AUTH_TRUSTED_ORIGINS"] != origin_lists["CORS_ORIGINS"]:
        diagnostics.append(fail("E_ORIGIN_SET", "Better Auth and CORS origin sets must match under the Phase 1 demo policy."))

    targets = []
    for label, env in (("Web", web), ("API", api)):
        if env.get("DATABASE_URL"):
            target, errors = validate_database(env["DATABASE_URL"], label, policy)
            diagnostics.extend(errors)
            if target:
                targets.append(target)
    if len(targets) == 2 and targets[0] != targets[1]:
        diagnostics.append(fail("E_DB_TARGET", "Web and API must reference the same approved database target."))
    return diagnostics


def report(diagnostics: list[Diagnostic]) -> tuple[str, int]:
    failed = any(item.status == "FAIL" for item in diagnostics)
    rows = list(diagnostics)
    rows.extend((
        Diagnostic("NOT VERIFIED", "N_BUILD_PROVENANCE", "Next.js artifacts are not tied to a source commit and environment fingerprint; no artifact inspection or guess is performed."),
        Diagnostic("NOT VERIFIED", "N_DB_ISOLATION", "Database existence, ownership, roles, schema, data isolation and port forwarding are not inspected."),
        Diagnostic("NOT VERIFIED", "N_RUNTIME", "DNS, TLS, JWKS retrieval, services, camera, MediaPipe, authentication and PK flows are not tested."),
        Diagnostic("NOT VERIFIED", "N_ENV_EFFECTIVE", "Explicit input files do not prove the environment used by a running process or browser bundle."),
    ))
    if not failed:
        rows.insert(0, Diagnostic("PASS", "P_CONFIGURATION", "Explicit configuration satisfies the offline Phase 1 policy."))
    rows.append(Diagnostic("NOT VERIFIED", "N_READINESS", "Configuration checks do not establish application readiness."))
    return "\n".join(f"{item.status} {item.code}: {item.message}" for item in rows) + "\n", int(failed)


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # argparse's default error can echo a secret passed as an argument.
        self.exit(2, "FAIL E_ARGUMENTS: explicit valid arguments are required; use --help.\n")


def main(argv: list[str] | None = None) -> int:
    parser = SafeArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--web-env", required=True, type=Path, help="Explicit Web dotenv input; no auto-discovery")
    parser.add_argument("--api-env", required=True, type=Path, help="Explicit API dotenv input; no auto-discovery")
    parser.add_argument("--mode", required=True, choices=("local", "public"))
    parser.add_argument("--db-host", required=True, help="Approved literal loopback host")
    parser.add_argument("--db-port", required=True, type=int)
    parser.add_argument("--db-name", required=True, help="Approved dedicated demo database name")
    parser.add_argument("--db-isolation", required=True, choices=("isolated-demo",), help="Operator declaration only; actual isolation remains NOT VERIFIED")
    args = parser.parse_args(argv)
    web, web_errors = read_env(args.web_env, "Web")
    api, api_errors = read_env(args.api_env, "API")
    diagnostics = web_errors + api_errors + validate(
        web, api, Policy(args.mode, args.db_host, args.db_port, args.db_name, args.db_isolation)
    )
    output, status = report(diagnostics)
    print(output, end="")
    return status


if __name__ == "__main__":
    sys.exit(main())
