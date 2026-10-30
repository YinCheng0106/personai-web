#!/usr/bin/env python3
"""Phase 2B-1 offline admission/evidence checks. Never execute a build or service.

v2 checks local observer records and explicit artifact bytes. It is not a signed
attestation and cannot authenticate a builder or establish causal provenance.
"""

from __future__ import annotations

from email.parser import BytesParser
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
import zipfile

import demo_doctor as doctor
import demo_provenance as v1


SCHEMA = Path(__file__).with_name("demo_build_evidence.schema.v2.json")
POLICY = doctor.Policy("public", "127.0.0.1", 55433,
                       "personai_demo_release", "isolated-demo")
COMMANDS = {"web": "node node_modules/next/dist/bin/next build",
            "api": "python -m hatchling build -t wheel"}
LIMITATION = "Local unsigned observations; no authenticated source-to-artifact attestation"


def require(condition, code):
    if not condition:
        raise v1.Invalid(code)


def shape(value, rule):
    """Validate exactly the keywords used by this versioned schema."""
    if rule.get("type") == "array":
        require(type(value) is list, "E_STRUCTURE")
        require(len(value) >= rule.get("minItems", 0), "E_STRUCTURE")
        for item in value:
            shape(item, rule["items"])
        return
    if value is None and "null" in rule.get("type", []):
        return
    # The v1 shape checker handles the common strict object/scalar subset.
    # Recurse here so arrays in nested v2 objects cannot bypass their rules.
    if type(value) is dict and (rule.get("type") == "object"
                               or rule.get("type") == ["object", "null"]):
        require(set(value) == set(rule["required"]), "E_FIELDS")
        for key in value:
            shape(value[key], rule["properties"][key])
        return
    v1.shape(value, rule)


def inputs(sources, config, files):
    return v1.fingerprint({"schema_version": 2, "sources": sources,
                           "public_config": config, "source_inputs": files})


def public_config(candidate, approved):
    result = v1.public_config(candidate, approved)
    require(not any(doctor.QUICK_TUNNEL.search(value) for value in result.values()), "E_QUICK_TUNNEL")
    return result


def source_inputs(web, api):
    return {key: v1.artifact_digest(path) for key, path in {
        "web_package": web / "package.json", "web_lock": web / "bun.lock",
        "web_next_config": web / "next.config.mjs",
        "api_project": api / "pyproject.toml",
        "api_version": api / "src/personai_api/__about__.py",
    }.items()}


def profile_gate(web, api, approved):
    """Only explicitly supplied dedicated files; no env or secret fallback."""
    errors = []
    for values, required in ((web, doctor.WEB_REQUIRED), (api, doctor.API_REQUIRED)):
        require(set(values) <= set(required), "E_PROFILE_FIELDS")
    for diagnostic in doctor.validate(web, api, POLICY):
        if diagnostic.status == "FAIL":
            errors.append(diagnostic.code)
    candidate = {key: web.get(key, "") for key in v1.PUBLIC_KEYS}
    public_config(candidate, approved)
    return sorted(set(errors))


def load_profile(path, label):
    require(not path.is_symlink() and not path.parent.is_symlink(), "E_PROFILE_PERMISSIONS")
    require(path.stat().st_mode & 0o777 == 0o600, "E_PROFILE_PERMISSIONS")
    require(path.parent.stat().st_mode & 0o777 == 0o700, "E_PROFILE_PERMISSIONS")
    values, diagnostics = doctor.read_env(path, label)
    require(not any(d.status == "FAIL" for d in diagnostics), "E_PROFILE_FILE")
    return values


def prepare(web, api, web_env, api_env, approved):
    sources = {"web": v1.source_state(web), "api": v1.source_state(api)}
    require(not any(s["dirty"] for s in sources.values()), "E_SOURCE_DIRTY")
    errors = profile_gate(load_profile(web_env, "Web"), load_profile(api_env, "API"), approved)
    # An offline checker cannot claim control of Next workers, dotenv reads,
    # next-env.d.ts writes, dependency inputs, or network access during a build.
    errors += ["E_BUILD_NOT_INVOKED", "E_EFFECTIVE_ENV_NOT_WITNESSED",
               "E_TYPES_OUTPUT_NOT_ISOLATED", "E_DEPENDENCIES_NOT_CAPTURED"]
    files = source_inputs(web, api)
    return {"schema_version": 2, "sources": sources, "source_inputs": files,
            "public_config": approved, "public_config_fingerprint": v1.fingerprint(approved),
            "input_fingerprint": inputs(sources, approved, files),
            "gate": "BLOCKED", "blockers": sorted(set(errors)), "builds": None,
            "trust_boundary": LIMITATION,
            "runtime_verification": "NOT VERIFIED", "end_to_end_verification": "NOT VERIFIED"}


def explicit_file(root, name):
    require(type(name) is str and bool(re.fullmatch(r"[a-zA-Z0-9_.-]+", name))
            and name not in (".", ".."), "E_ARTIFACT_PATH")
    # Refuse symlinks anywhere in the explicitly supplied path, including root.
    require(not any(p.is_symlink() for p in (root, *root.parents)), "E_ARTIFACT_PATH")
    path = root / name
    require(not path.is_symlink() and path.is_file(), "E_ARTIFACT_MISSING")
    return path


def web_identity(path, expected):
    try:
        with tarfile.open(path, "r:*") as archive:
            members = archive.getmembers()
            names = [m.name for m in members]
            require(len(names) == len(set(names)), "E_ARTIFACT_PARTIAL")
            for member in members:
                part = PurePosixPath(member.name)
                require(not part.is_absolute() and ".." not in part.parts
                        and not member.issym() and not member.islnk()
                        and (member.isfile() or member.isdir()), "E_ARTIFACT_PATH")
            require("next/BUILD_ID" in names and "next/required-server-files.json" in names
                    and any(n.startswith("next/server/") for n in names)
                    and any(n.startswith("next/static/") for n in names), "E_ARTIFACT_PARTIAL")
            member = archive.getmember("next/BUILD_ID")
            require(member.isfile() and member.size <= 129, "E_BUILD_ID")
            with archive.extractfile(member) as stream:
                identity = stream.read(130).removesuffix(b"\n").decode("ascii")
            require(identity == expected and bool(v1.BUILD_ID.fullmatch(identity)), "E_BUILD_ID")
    except (tarfile.TarError, UnicodeError, KeyError):
        raise v1.Invalid("E_ARTIFACT_FORMAT") from None


def wheel_identity(path, version):
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            require(len(names) == len(set(names)), "E_ARTIFACT_PARTIAL")
            require(all(not PurePosixPath(n).is_absolute() and ".." not in PurePosixPath(n).parts
                        for n in names), "E_ARTIFACT_PATH")
            prefix = f"personai_api-{version}.dist-info/"
            require(all(prefix + n in names for n in ("METADATA", "WHEEL", "RECORD"))
                    and "personai_api/__about__.py" in names, "E_ARTIFACT_PARTIAL")
            require(archive.getinfo(prefix + "METADATA").file_size <= 65536, "E_ARTIFACT_FORMAT")
            metadata = BytesParser().parsebytes(archive.read(prefix + "METADATA"))
            require(metadata.get_all("Name") == ["personai-api"]
                    and metadata.get_all("Version") == [version], "E_PACKAGE_IDENTITY")
    except (zipfile.BadZipFile, KeyError):
        raise v1.Invalid("E_ARTIFACT_FORMAT") from None


def inventory(path):
    data = v1.read_json(path)
    require(type(data) is dict and bool(data), "E_DEPENDENCY_EVIDENCE")
    for name, version in data.items():
        require(bool(re.fullmatch(r"[@a-zA-Z0-9_./+-]{1,160}", name))
                and type(version) is str
                and bool(re.fullmatch(r"[a-zA-Z0-9_.+!-]{1,100}", version)), "E_DEPENDENCY_EVIDENCE")


def verify(manifest, sources, approved, files, root):
    """Check explicit records/receipts and bytes; do not authenticate their author."""
    shape(manifest, v1.read_json(SCHEMA))
    require(not any(s["dirty"] for s in manifest["sources"].values())
            and not any(s["dirty"] for s in sources.values()), "E_SOURCE_DIRTY")
    require(manifest["sources"] == sources and manifest["source_inputs"] == files, "E_SOURCE_CHANGED")
    public_config(manifest["public_config"], approved)
    require(manifest["public_config_fingerprint"] == v1.fingerprint(approved), "E_CONFIG_FINGERPRINT")
    require(manifest["input_fingerprint"] == inputs(sources, approved, files), "E_INPUT_FINGERPRINT")
    require(manifest["gate"] == "PRODUCED" and not manifest["blockers"]
            and manifest["builds"] is not None, "E_BUILD_BLOCKED")
    run_ids = set()
    for role in ("web", "api"):
        build = manifest["builds"][role]
        require(build["exit_code"] == 0, "E_BUILD_INVOCATION")
        require(build["command"] == COMMANDS[role], "E_BUILD_INVOCATION")
        require(build["sources_before"] == sources == build["sources_after"], "E_SOURCE_CHANGED")
        require(build["input_fingerprint"] == manifest["input_fingerprint"], "E_BUILD_IDENTITY")
        require(build["invocation_id"] == build["run_id"] + ":" + role, "E_BUILD_IDENTITY")
        run_ids.add(build["run_id"])
        receipt = v1.read_json(explicit_file(root, role + ".receipt.json"))
        require(receipt == build, "E_BUILD_RECEIPT")
        artifact = explicit_file(root, build["artifact"])
        require(v1.artifact_digest(artifact) == build["artifact_sha256"], "E_ARTIFACT_DIGEST")
        dependencies = explicit_file(root, role + ".dependencies.json")
        inventory(dependencies)
        require(v1.artifact_digest(dependencies) == build["dependencies_sha256"], "E_DEPENDENCY_EVIDENCE")
        if role == "web":
            web_identity(artifact, build["next_build_id"])
        else:
            wheel_identity(artifact, build["package_version"])
    require(len(run_ids) == 1, "E_BUILD_IDENTITY")
    return ["SOURCE VERIFIED", "BUILD RECORDS AND ARTIFACT BYTES CHECKED",
            "RUNTIME NOT VERIFIED", "END-TO-END NOT VERIFIED"]


def rollback_candidate(manifest, sources, approved, files, root):
    """Explicit existing candidate only. No deletion, copying, promotion or service action."""
    return verify(manifest, sources, approved, files, root)


def main(argv=None):
    parser = v1.SafeParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "verify", "rollback-check"))
    for name in ("web-repo", "api-repo", "approved-public-config"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("web-env", "api-env", "manifest", "artifact-root"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args(argv)
    try:
        approved = v1.read_json(args.approved_public_config)
        public_config(approved, approved)
        if args.command == "prepare":
            require(args.web_env is not None and args.api_env is not None
                    and args.manifest is None and args.artifact_root is None, "E_ARGUMENTS")
            result = prepare(args.web_repo, args.api_repo, args.web_env, args.api_env, approved)
            print(json.dumps(result, indent=2, sort_keys=True))
            print("FAIL E_BUILD_BLOCKED", file=sys.stderr)
            return 1
        require(args.manifest is not None and args.artifact_root is not None
                and args.web_env is None and args.api_env is None, "E_ARGUMENTS")
        sources = {"web": v1.source_state(args.web_repo), "api": v1.source_state(args.api_repo)}
        statuses = verify(v1.read_json(args.manifest), sources, approved,
                          source_inputs(args.web_repo, args.api_repo), args.artifact_root)
        for status in statuses:
            print(status)
        print("LIMITATION: " + LIMITATION)
        return 0
    except v1.Invalid as error:
        print("FAIL " + error.code, file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, RecursionError):
        print("FAIL E_INPUT", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
