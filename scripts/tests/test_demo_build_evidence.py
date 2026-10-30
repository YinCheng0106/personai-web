"""Synthetic offline v2 evidence. No application, database, or build invocation."""

import copy
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import demo_build_evidence as evidence
import demo_provenance as v1


class BuildEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix=".build-evidence-test-", dir=SCRIPTS.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for name in ("socket", "create_connection", "getaddrinfo"):
            blocker = patch.object(socket, name, side_effect=AssertionError("network forbidden"))
            blocker.start()
            self.addCleanup(blocker.stop)
        self.sources = {r: {"commit": n * 40, "dirty": False} for r, n in (("web", "1"), ("api", "2"))}
        self.config = {"NEXT_PUBLIC_BETTER_AUTH_URL": "https://web.example.com",
                       "NEXT_PUBLIC_API_BASE": "https://api.example.com",
                       "NEXT_PUBLIC_WS_BASE": "wss://api.example.com"}
        self.files = {k: "sha256:" + "3" * 64 for k in (
            "web_package", "web_lock", "web_next_config", "api_project", "api_version")}
        self.manifest = {"schema_version": 2, "sources": copy.deepcopy(self.sources),
                         "source_inputs": self.files.copy(), "public_config": self.config.copy(),
                         "public_config_fingerprint": v1.fingerprint(self.config),
                         "input_fingerprint": evidence.inputs(self.sources, self.config, self.files),
                         "gate": "PRODUCED", "blockers": [], "builds": {},
                         "trust_boundary": evidence.LIMITATION,
                         "runtime_verification": "NOT VERIFIED", "end_to_end_verification": "NOT VERIFIED"}
        self.tar()
        self.wheel()
        for role in ("web", "api"):
            deps = self.write(role + ".dependencies.json", {"synthetic-package": "1.0.0"})
            artifact = self.root / ("web.tar" if role == "web" else "personai_api-0.0.1-py3-none-any.whl")
            build = {"run_id": "a" * 32, "invocation_id": "a" * 32 + ":" + role,
                     "command": evidence.COMMANDS[role], "exit_code": 0,
                     "input_fingerprint": self.manifest["input_fingerprint"],
                     "sources_before": copy.deepcopy(self.sources), "sources_after": copy.deepcopy(self.sources),
                     "artifact": artifact.name, "artifact_sha256": v1.artifact_digest(artifact),
                     "dependencies_sha256": v1.artifact_digest(deps),
                     "toolchain": {k: "1.0.0" for k in (
                         ("node", "bun", "next") if role == "web" else ("python", "hatch", "hatchling"))}}
            build.update({"next_build_id": "synthetic_build_1"} if role == "web" else {"package_version": "0.0.1"})
            self.manifest["builds"][role] = build
        self.receipts()

    def write(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data))
        return path

    def receipts(self):
        for role, build in self.manifest["builds"].items():
            self.write(role + ".receipt.json", build)

    def tar(self, identity=b"synthetic_build_1\n", partial=False):
        with tarfile.open(self.root / "web.tar", "w") as archive:
            content = {"next/BUILD_ID": identity, "next/required-server-files.json": b"{}",
                       "next/server/page.js": b"synthetic", "next/static/page.js": b"synthetic"}
            if partial:
                del content["next/static/page.js"]
            for name, data in content.items():
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))

    def wheel(self, name="personai-api", partial=False):
        with zipfile.ZipFile(self.root / "personai_api-0.0.1-py3-none-any.whl", "w") as archive:
            prefix = "personai_api-0.0.1.dist-info/"
            archive.writestr(prefix + "METADATA", f"Name: {name}\nVersion: 0.0.1\n")
            archive.writestr(prefix + "WHEEL", "Wheel-Version: 1.0\n")
            if not partial:
                archive.writestr(prefix + "RECORD", "synthetic fixture only")
            archive.writestr("personai_api/__about__.py", '__version__ = "0.0.1"')

    def refresh(self, role):
        build = self.manifest["builds"][role]
        build["artifact_sha256"] = v1.artifact_digest(self.root / build["artifact"])
        self.receipts()

    def check(self):
        return evidence.verify(self.manifest, self.sources, self.config, self.files, self.root)

    def reject(self, code):
        with self.assertRaises(v1.Invalid) as error:
            self.check()
        self.assertEqual(error.exception.code, code)

    def test_valid_build_records_and_artifacts_preserve_trust_limits(self):
        self.assertEqual(self.check(), ["SOURCE VERIFIED", "BUILD RECORDS AND ARTIFACT BYTES CHECKED",
                                       "RUNTIME NOT VERIFIED", "END-TO-END NOT VERIFIED"])

    def test_missing_artifact(self):
        (self.root / "web.tar").unlink()
        self.reject("E_ARTIFACT_MISSING")

    def test_altered_artifact_digest(self):
        with (self.root / "web.tar").open("ab") as f:
            f.write(b"altered")
        self.reject("E_ARTIFACT_DIGEST")

    def test_dirty_source_rejected(self):
        self.sources["web"]["dirty"] = True
        self.reject("E_SOURCE_DIRTY")

    def test_source_changes_after_build(self):
        self.manifest["builds"]["api"]["sources_after"]["api"]["commit"] = "4" * 40
        self.reject("E_SOURCE_CHANGED")

    def test_public_environment_mismatch(self):
        self.manifest["public_config"]["NEXT_PUBLIC_API_BASE"] = "https://other.example.com"
        self.reject("E_CONFIG_APPROVAL")

    def test_stale_quick_tunnel_even_if_allowlisted(self):
        self.config["NEXT_PUBLIC_API_BASE"] = "https://old.trycloudflare.com"
        self.manifest["public_config"] = self.config.copy()
        self.reject("E_QUICK_TUNNEL")

    def test_incorrect_build_identity(self):
        self.manifest["builds"]["web"]["invocation_id"] = "b" * 32 + ":web"
        self.reject("E_BUILD_IDENTITY")

    def test_different_release_pair_rejected(self):
        build = self.manifest["builds"]["api"]
        build.update(run_id="b" * 32, invocation_id="b" * 32 + ":api")
        self.receipts()
        self.reject("E_BUILD_IDENTITY")

    def test_incorrect_actual_next_build_id(self):
        self.tar(identity=b"other-build\n")
        self.refresh("web")
        self.reject("E_BUILD_ID")

    def test_failed_build_invocation(self):
        self.manifest["builds"]["web"]["exit_code"] = 1
        self.reject("E_BUILD_INVOCATION")

    def test_partial_web_artifact(self):
        self.tar(partial=True)
        self.refresh("web")
        self.reject("E_ARTIFACT_PARTIAL")

    def test_partial_api_artifact(self):
        self.wheel(partial=True)
        self.refresh("api")
        self.reject("E_ARTIFACT_PARTIAL")

    def test_partial_build_records(self):
        del self.manifest["builds"]["api"]
        self.reject("E_FIELDS")

    def test_unsupported_schema_versions(self):
        for version in (1, 3, True, "2", 2.0):
            with self.subTest(version=version):
                self.manifest["schema_version"] = version
                self.reject("E_SCHEMA_VERSION")

    def test_missing_receipt(self):
        (self.root / "api.receipt.json").unlink()
        self.reject("E_ARTIFACT_MISSING")

    def test_receipt_mismatch(self):
        self.write("web.receipt.json", {"untrusted": True})
        self.reject("E_BUILD_RECEIPT")

    def test_dependency_inventory_changed(self):
        self.write("api.dependencies.json", {"synthetic-package": "2.0.0"})
        self.reject("E_DEPENDENCY_EVIDENCE")

    def test_wheel_identity(self):
        self.wheel(name="unexpected-package")
        self.refresh("api")
        self.reject("E_PACKAGE_IDENTITY")

    def test_no_path_traversal_or_symlink_artifact(self):
        self.manifest["builds"]["web"]["artifact"] = ".."
        self.receipts()
        self.reject("E_ARTIFACT_PATH")
        self.manifest["builds"]["web"]["artifact"] = "link.tar"
        (self.root / "link.tar").symlink_to(self.root / "web.tar")
        self.receipts()
        self.reject("E_ARTIFACT_MISSING")

    def test_blocked_manifest_cannot_pass(self):
        self.manifest.update(gate="BLOCKED", blockers=["E_REQUIRED"], builds=None)
        self.reject("E_BUILD_BLOCKED")

    def test_unknown_secret_field_rejected(self):
        self.manifest["DATABASE_URL"] = "synthetic-private-marker"
        self.reject("E_FIELDS")

    def test_safe_rollback_is_explicit_readonly_verification(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = evidence.rollback_candidate(self.manifest, self.sources, self.config, self.files, self.root)
        self.assertIn("RUNTIME NOT VERIFIED", result)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def cli(self, manifest):
        path = self.write("manifest.json", manifest)
        approved = self.write("approved.json", self.config)
        script = (
            "import sys,socket;sys.path.insert(0,sys.argv[1]);import demo_build_evidence as e;"
            "socket.socket=lambda *a,**k:(_ for _ in ()).throw(AssertionError('offline'));"
            "sources=" + repr(self.sources) + ";files=" + repr(self.files) + ";"
            "e.v1.source_state=lambda p:sources[str(p)];e.source_inputs=lambda *a:files;"
            "raise SystemExit(e.main(sys.argv[2:]))"
        )
        return subprocess.run([sys.executable, "-B", "-c", script, str(SCRIPTS), "verify",
                               "--web-repo", "web", "--api-repo", "api", "--approved-public-config",
                               str(approved), "--manifest", str(path), "--artifact-root", str(self.root)],
                              capture_output=True, text=True, env={"PATH": os.defpath}, timeout=15)

    def test_cli_success_and_nonzero_failure(self):
        self.assertEqual(self.cli(self.manifest).returncode, 0)
        self.manifest["builds"]["api"]["exit_code"] = 2
        result = self.cli(self.manifest)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "FAIL E_BUILD_INVOCATION\n")

    def test_secret_redaction_in_real_cli(self):
        self.manifest["private-secret-marker"] = "synthetic-private-marker"
        result = self.cli(self.manifest)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("private-marker", result.stdout + result.stderr)
        self.assertNotIn("private-secret", result.stdout + result.stderr)

    def test_normal_next_config_and_isolated_distdir(self):
        node = shutil.which("node")
        self.assertIsNotNone(node)
        script = "import c from './next.config.mjs'; console.log(JSON.stringify(c))"
        for identity in (None, "a" * 32, "../.next", "/tmp/output", ""):
            env = {"PATH": os.defpath}
            if identity is not None:
                env["PERSONAI_RELEASE_ID"] = identity
            result = subprocess.run([node, "--input-type=module", "-e", script], env=env,
                                    cwd=SCRIPTS.parent, capture_output=True, text=True, timeout=15)
            with self.subTest(identity=identity):
                if identity is None:
                    self.assertEqual(json.loads(result.stdout), {})
                elif identity == "a" * 32:
                    self.assertEqual(json.loads(result.stdout), {"distDir": ".demo-releases/" + identity + "/next"})
                else:
                    self.assertNotEqual(result.returncode, 0)

    def profiles(self):
        origin = self.config["NEXT_PUBLIC_BETTER_AUTH_URL"]
        database = "postgresql://demo_role:synthetic-password@127.0.0.1:55433/personai_demo_release"
        web = dict(self.config, DATABASE_URL=database,
                   BETTER_AUTH_SECRET="synthetic-only-0123456789-abcdefghijklmnopqrstuvwxyz",
                   BETTER_AUTH_URL=origin, BETTER_AUTH_TRUSTED_ORIGINS=origin,
                   AUTH_ISSUER=origin, AUTH_AUDIENCE="personai-api")
        api = dict(DATABASE_URL=database, AUTH_ISSUER=origin, AUTH_AUDIENCE="personai-api",
                   AUTH_JWKS_URL=origin + "/api/auth/jwks", CORS_ORIGINS=origin)
        return web, api

    def test_next_config_preserves_existing_outputs_and_rejects_symlink_parents(self):
        fixture = self.root / "config-fixture"
        fixture.mkdir()
        (fixture / "next.config.mjs").write_bytes((SCRIPTS.parent / "next.config.mjs").read_bytes())
        base = fixture / ".demo-releases"
        output = base / ("b" * 32) / "next"
        output.mkdir(parents=True)
        marker = output / "preserve.txt"
        marker.write_bytes(b"existing-output-must-remain")
        (base / ("c" * 32)).symlink_to(self.root, target_is_directory=True)
        for identity in ("b" * 32, "c" * 32):
            result = subprocess.run([shutil.which("node"), "--input-type=module", "-e",
                                     "import './next.config.mjs'"], cwd=fixture,
                                    env={"PATH": os.defpath, "PERSONAI_RELEASE_ID": identity},
                                    capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(marker.read_bytes(), b"existing-output-must-remain")

    def test_complete_synthetic_profile_passes_configuration_only(self):
        web, api = self.profiles()
        self.assertEqual(evidence.profile_gate(web, api, self.config), [])

    def test_every_required_server_value_is_checked(self):
        for role in ("web", "api"):
            original = self.profiles()
            for key in original[0 if role == "web" else 1]:
                web, api = self.profiles()
                del (web if role == "web" else api)[key]
                with self.subTest(role=role, key=key):
                    try:
                        errors = evidence.profile_gate(web, api, self.config)
                    except v1.Invalid as error:
                        self.assertIn(key, v1.PUBLIC_KEYS)
                        self.assertEqual(error.code, "E_PUBLIC_CONFIG")
                    else:
                        self.assertIn("E_REQUIRED", errors)

    def test_unexpected_database_and_mismatched_server_settings(self):
        for field, value, code in (
            ("DATABASE_URL", "postgresql://demo_role:synthetic-password@remote.example.com:55433/personai_demo_release", "E_DB_HOST"),
            ("DATABASE_URL", "postgresql://demo_role:synthetic-password@127.0.0.1:55432/personai_demo_release", "E_DB_PORT"),
            ("AUTH_ISSUER", "https://other.example.com", "E_JWT_ISSUER"),
            ("AUTH_AUDIENCE", "other-api", "E_JWT_AUDIENCE"),
            ("AUTH_JWKS_URL", "https://other.example.com/api/auth/jwks", "E_JWKS"),
            ("CORS_ORIGINS", "https://other.example.com", "E_ORIGIN_MISSING"),
        ):
            web, api = self.profiles()
            api[field] = value
            with self.subTest(field=field, value=value):
                self.assertIn(code, evidence.profile_gate(web, api, self.config))

    def test_profile_permissions_and_no_environment_fallback(self):
        directory = self.root / "private"
        directory.mkdir(mode=0o700)
        path = directory / "web.env"
        path.write_text("AUTH_AUDIENCE=personai-api\n")
        path.chmod(0o600)
        with patch.dict(os.environ, {"DATABASE_URL": "synthetic-private-marker"}):
            self.assertEqual(evidence.load_profile(path, "Web"), {"AUTH_AUDIENCE": "personai-api"})
        path.chmod(0o644)
        with self.assertRaises(v1.Invalid) as error:
            evidence.load_profile(path, "Web")
        self.assertEqual(error.exception.code, "E_PROFILE_PERMISSIONS")

    def test_prepare_incomplete_profile_has_no_build_or_secret_claim(self):
        web, api = self.profiles()
        del web["DATABASE_URL"], web["BETTER_AUTH_SECRET"], api["DATABASE_URL"]
        with patch.object(v1, "source_state", side_effect=[self.sources["web"], self.sources["api"]]), \
                patch.object(evidence, "source_inputs", return_value=self.files), \
                patch.object(evidence, "load_profile", side_effect=[web, api]):
            result = evidence.prepare(Path("web"), Path("api"), Path("web.env"), Path("api.env"), self.config)
        evidence.shape(result, v1.read_json(evidence.SCHEMA))
        self.assertIsNone(result["builds"])
        self.assertEqual(result["gate"], "BLOCKED")
        self.assertIn("E_REQUIRED", result["blockers"])
        self.assertNotIn("DATABASE_URL", json.dumps(result))

    def test_prepare_complete_profile_still_requires_witnessed_isolation(self):
        with patch.object(v1, "source_state", side_effect=[self.sources["web"], self.sources["api"]]), \
                patch.object(evidence, "source_inputs", return_value=self.files), \
                patch.object(evidence, "load_profile", side_effect=self.profiles()):
            result = evidence.prepare(Path("web"), Path("api"), Path("web.env"), Path("api.env"), self.config)
        self.assertEqual(result["gate"], "BLOCKED")
        self.assertIn("E_EFFECTIVE_ENV_NOT_WITNESSED", result["blockers"])
        self.assertNotIn("E_REQUIRED", result["blockers"])

    def test_prepare_dirty_source_rejected_before_private_files(self):
        self.sources["web"]["dirty"] = True
        with patch.object(v1, "source_state", side_effect=[self.sources["web"], self.sources["api"]]), \
                patch.object(evidence, "load_profile") as load:
            with self.assertRaises(v1.Invalid) as error:
                evidence.prepare(Path("web"), Path("api"), Path("web.env"), Path("api.env"), self.config)
        self.assertEqual(error.exception.code, "E_SOURCE_DIRTY")
        load.assert_not_called()

    def test_installed_next_loader_reads_and_supplements_local_files(self):
        # Exercise the installed loader with synthetic files only, never the
        # application's .env.local. Inherited values do not suppress file reads.
        directory = self.root / "loader-fixture"
        directory.mkdir()
        (directory / ".env.local").write_text("SYNTHETIC_PRIORITY=file\nSYNTHETIC_EXTRA=local\n")
        script = (
            "const fs=require('fs');const read=fs.readFileSync;let observed=0;"
            "fs.readFileSync=function(p,...a){if(String(p).endsWith('/.env.local'))observed++;return read.call(this,p,...a)};"
            "const e=require('@next/env').loadEnvConfig(process.argv[1],false,{error(){}});"
            "if(e.combinedEnv.SYNTHETIC_PRIORITY!=='inherited'||e.combinedEnv.SYNTHETIC_EXTRA!=='local'||observed!==1)process.exit(1);"
        )
        result = subprocess.run([shutil.which("node"), "-e", script, str(directory)],
                                cwd=SCRIPTS.parent, env={"PATH": os.defpath, "SYNTHETIC_PRIORITY": "inherited"},
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
