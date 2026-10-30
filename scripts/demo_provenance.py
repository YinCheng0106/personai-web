#!/usr/bin/env python3
"""Offline Phase 2A provenance records; never attest a build or running service."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from urllib.parse import urlsplit


SCHEMA_PATH = Path(__file__).with_name("demo_provenance.schema.v1.json")
PUBLIC_KEYS = (
    "NEXT_PUBLIC_BETTER_AUTH_URL", "NEXT_PUBLIC_API_BASE", "NEXT_PUBLIC_WS_BASE",
)
MAX_JSON_BYTES = 64 * 1024
SHA = re.compile(r"(?!0{40}$)[0-9a-f]{40}\Z")
BUILD_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


class Invalid(Exception):
    """Only fixed diagnostic codes may cross the output boundary."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def fingerprint(value: object) -> str:
    return "sha256:" + hashlib.sha256(canonical(value)).hexdigest()


def regular_reader(path: Path):
    """No final-component symlinks, FIFOs, directories or automatic discovery."""
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    stream = os.fdopen(fd, "rb")
    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
        stream.close()
        raise Invalid("E_FILE")
    return stream


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid("E_JSON")
        result[key] = value
    return result


def read_json(path: Path):
    try:
        with regular_reader(path) as stream:
            raw = stream.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            raise Invalid("E_FILE")
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                          parse_constant=lambda _: reject_json())
    except (OSError, UnicodeError):
        raise Invalid("E_FILE") from None
    except (ValueError, RecursionError):
        raise Invalid("E_JSON") from None


def reject_json():
    raise Invalid("E_JSON")


def shape(value, rule):
    """The small v1 schema uses only these JSON Schema keywords (no dependencies)."""
    kinds = {"object": dict, "string": str, "boolean": bool,
             "integer": int, "null": type(None)}
    allowed = rule["type"] if isinstance(rule["type"], list) else [rule["type"]]
    code = rule.get("x-diagnostic", "E_STRUCTURE")
    if not any(type(value) is kinds[kind] for kind in allowed):
        raise Invalid(code)
    if "const" in rule and value != rule["const"]:
        raise Invalid(code)
    if isinstance(value, dict):
        if set(rule["required"]) - value.keys():
            raise Invalid("E_REQUIRED")
        if value.keys() - rule["properties"].keys():
            raise Invalid("E_FIELDS")
        for key, item in value.items():
            shape(item, rule["properties"][key])
    if isinstance(value, str):
        if "pattern" in rule and not re.fullmatch(rule["pattern"], value):
            raise Invalid(code)


def public_config(candidate, approved):
    """Approval is an operator-reviewed exact-value allowlist, never a whole env."""
    for config in (candidate, approved):
        if type(config) is not dict or set(config) != set(PUBLIC_KEYS):
            raise Invalid("E_PUBLIC_CONFIG")
        for key in PUBLIC_KEYS:
            value = config[key]
            if type(value) is not str or len(value) > 256 or not value.isascii():
                raise Invalid("E_PUBLIC_CONFIG")
            try:
                parts = urlsplit(value)
                host = parts.hostname or ""
                port = parts.port
                scheme = ("ws", "wss") if key == "NEXT_PUBLIC_WS_BASE" else ("http", "https")
                # Deliberately conservative: DNS names/IPv4 only, no URL credentials,
                # path, query, fragment, escaping, whitespace or arbitrary payloads.
                if (parts.scheme not in scheme or not re.fullmatch(
                        r"[a-z0-9]+(?:[.-][a-z0-9]+)*", host)
                        or parts.username is not None or parts.password is not None
                        or parts.path or parts.query or parts.fragment
                        or port is not None and not 1 <= port <= 65535):
                    raise Invalid("E_PUBLIC_CONFIG")
                origin = parts.scheme + "://" + host + (f":{port}" if port is not None else "")
                if value != origin:
                    raise Invalid("E_PUBLIC_CONFIG")
            except ValueError:
                raise Invalid("E_PUBLIC_CONFIG") from None
    if candidate != approved:
        raise Invalid("E_CONFIG_APPROVAL")
    return dict(candidate)


def source_state(repo: Path) -> dict:
    """Observe only HEAD and Git tracked/nonignored changes; never print Git output."""
    def git(*args):
        result = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(repo), *args],
            capture_output=True, timeout=15, check=False,
            env={"PATH": os.defpath, "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": os.devnull},
        )
        if result.returncode:
            raise Invalid("E_SOURCE_GIT")
        return result.stdout.decode("utf-8").strip()

    try:
        root = Path(git("rev-parse", "--show-toplevel")).resolve()
        if root != repo.resolve():
            raise Invalid("E_SOURCE_GIT")
        commit = git("rev-parse", "--verify", "HEAD^{commit}")
        dirty = bool(git("status", "--porcelain=v1", "--untracked-files=all",
                         "--ignore-submodules=none"))
        if not SHA.fullmatch(commit):
            raise Invalid("E_SOURCE_REVISION")
        return {"commit": commit, "dirty": dirty}
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise Invalid("E_SOURCE_GIT") from None


def inputs_fingerprint(sources, config_fingerprint):
    return fingerprint({"schema_version": 1, "sources": sources,
                        "public_config_fingerprint": config_fingerprint})


def generate(sources, config, approved):
    config = public_config(config, approved)
    schema = read_json(SCHEMA_PATH)
    shape(sources, schema["properties"]["sources"])
    # A record must not change when a caller later mutates its source snapshot.
    sources = {role: dict(record) for role, record in sources.items()}
    config_hash = fingerprint(config)
    manifest = {
        "schema_version": 1,
        "sources": sources,
        "public_config": config,
        "public_config_fingerprint": config_hash,
        "input_fingerprint": inputs_fingerprint(sources, config_hash),
        "build_observation": {"next_build_id": None, "artifact_sha256": None,
                              "input_fingerprint": None},
        "build_verification": "NOT VERIFIED",
        "runtime_verification": "NOT VERIFIED",
    }
    shape(manifest, schema)
    return manifest


def artifact_digest(path: Path) -> str:
    """Hash an explicitly selected immutable release archive, never a directory."""
    try:
        with regular_reader(path) as stream:
            before = os.fstat(stream.fileno())
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            after = os.fstat(stream.fileno())
            current = path.lstat()
            identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            if identity(before) != identity(after) or identity(before) != identity(current):
                raise Invalid("E_ARTIFACT_CHANGED")
            return "sha256:" + digest.hexdigest()
    except OSError:
        raise Invalid("E_FILE") from None


def read_build_id(path: Path) -> str:
    try:
        with regular_reader(path) as stream:
            raw = stream.read(131)
        # Accept exactly the identifier, optionally followed by ONE LF.
        value = raw.removesuffix(b"\n").decode("ascii")
        if not BUILD_ID.fullmatch(value):
            raise Invalid("E_BUILD_ID")
        return value
    except (OSError, UnicodeError):
        raise Invalid("E_FILE") from None


def validate(manifest, sources, config, approved, *, artifact=None, build_id_file=None,
             require_verified=False):
    if type(manifest) is not dict:
        raise Invalid("E_STRUCTURE")
    if "schema_version" not in manifest:
        raise Invalid("E_REQUIRED")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise Invalid("E_SCHEMA_VERSION")
    shape(manifest, read_json(SCHEMA_PATH))
    public_config(manifest["public_config"], approved)
    public_config(config, approved)
    if manifest["public_config_fingerprint"] != fingerprint(config):
        raise Invalid("E_CONFIG_FINGERPRINT")
    # Validate expected/current source records too; the caller cannot bypass types.
    source_rule = read_json(SCHEMA_PATH)["properties"]["sources"]
    shape(sources, source_rule)
    errors = []
    if any(record["dirty"] for record in manifest["sources"].values()) or any(
            record["dirty"] for record in sources.values()):
        errors.append("E_SOURCE_DIRTY")
    if manifest["sources"] != sources:
        errors.append("E_SOURCE_CHANGED")
    if manifest["input_fingerprint"] != inputs_fingerprint(
            manifest["sources"], manifest["public_config_fingerprint"]):
        errors.append("E_INPUT_FINGERPRINT")
    observed = manifest["build_observation"]
    present = [value is not None for value in observed.values()]
    if any(present) and not all(present):
        errors.append("E_BUILD_INCOMPLETE")
    if observed["input_fingerprint"] is not None and (
            observed["input_fingerprint"] != manifest["input_fingerprint"]):
        errors.append("E_BUILD_STALE")
    if artifact is not None:
        actual = artifact_digest(artifact)
        if observed["artifact_sha256"] is None:
            errors.append("E_ARTIFACT_MISSING")
        elif actual != observed["artifact_sha256"]:
            errors.append("E_ARTIFACT_CHANGED")
    if build_id_file is not None:
        actual_id = read_build_id(build_id_file)
        if observed["next_build_id"] is None or actual_id != observed["next_build_id"]:
            errors.append("E_BUILD_ID")
    if require_verified:
        if observed["next_build_id"] is None or build_id_file is None:
            errors.append("E_BUILD_ID")
        if observed["artifact_sha256"] is None or artifact is None:
            errors.append("E_ARTIFACT_MISSING")
        # Phase 2A intentionally has NO accepted attestation or self-assertion path.
        # Matching files prove byte equality only, not how those bytes were built.
        errors.append("E_BUILD_EVIDENCE")
    return sorted(set(errors))


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "FAIL E_ARGUMENTS: valid explicit arguments required; use --help.\n")


def main(argv=None):
    parser = SafeParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("generate", "check", "verify"))
    parser.add_argument("--web-repo", required=True, type=Path)
    parser.add_argument("--api-repo", required=True, type=Path)
    parser.add_argument("--public-config", required=True, type=Path,
                        help="Dedicated public-only JSON, never an .env or process dump")
    parser.add_argument("--approved-public-config", required=True, type=Path,
                        help="Separately operator-reviewed exact public values")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--artifact", type=Path, help="Explicit archive; equality check only")
    parser.add_argument("--build-id-file", type=Path, help="Explicit ID; equality check only")
    args = parser.parse_args(argv)
    if (args.command != "generate" and args.manifest is None or
            args.command == "generate" and any(
                item is not None for item in (args.manifest, args.artifact, args.build_id_file))):
        parser.error("")
    try:
        config, approved = read_json(args.public_config), read_json(args.approved_public_config)
        # Validate before querying Git or serializing any candidate input.
        public_config(config, approved)
        sources = {"web": source_state(args.web_repo), "api": source_state(args.api_repo)}
        manifest = generate(sources, config, approved) if args.command == "generate" else read_json(args.manifest)
        errors = validate(manifest, sources, config, approved, artifact=args.artifact,
                          build_id_file=args.build_id_file, require_verified=args.command == "verify")
        if args.command == "generate":
            # Dirty drafts remain useful records but ALWAYS return nonzero.
            print(json.dumps(manifest, indent=2, sort_keys=True))
        for code in errors:
            print("FAIL " + code, file=sys.stderr)
        if not errors:
            print("PASS P_MANIFEST_CONSISTENCY: offline record checks only.", file=sys.stderr)
        print("NOT VERIFIED N_BUILD_PROVENANCE: no independently witnessed build evidence.", file=sys.stderr)
        print("NOT VERIFIED N_RUNTIME: running process identity and readiness are not inspected.", file=sys.stderr)
        return int(bool(errors))
    except Invalid as error:
        print("FAIL " + error.code, file=sys.stderr)
        print("NOT VERIFIED N_BUILD_PROVENANCE", file=sys.stderr)
        print("NOT VERIFIED N_RUNTIME", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError):
        print("FAIL E_FILE: input cannot be processed.", file=sys.stderr)
        print("NOT VERIFIED N_BUILD_PROVENANCE", file=sys.stderr)
        print("NOT VERIFIED N_RUNTIME", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
