"""Synthetic offline contract fixtures; never build/import PersonAI applications."""

import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "demo_provenance.py"
SPEC = importlib.util.spec_from_file_location("demo_provenance", SCRIPT)
provenance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(provenance)


def sources():
    return {"web": {"commit": "1" * 40, "dirty": False},
            "api": {"commit": "2" * 40, "dirty": False}}


def config():
    return {"NEXT_PUBLIC_BETTER_AUTH_URL": "https://web.example.com",
            "NEXT_PUBLIC_API_BASE": "https://api.example.com",
            "NEXT_PUBLIC_WS_BASE": "wss://api.example.com"}


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        # Temporary fixtures stay inside the original Web repository.
        self.temporary = tempfile.TemporaryDirectory(prefix=".provenance-test-", dir=SCRIPT.parents[1])
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.sources, self.config = sources(), config()
        self.manifest = provenance.generate(self.sources, self.config, self.config)
        for name in ("socket", "create_connection", "getaddrinfo"):
            blocker = patch.object(socket, name, side_effect=AssertionError("network forbidden"))
            blocker.start()
            self.addCleanup(blocker.stop)

    def check(self, **kwargs):
        return provenance.validate(self.manifest, self.sources, self.config, self.config, **kwargs)

    def code(self, expected, function=None):
        with self.assertRaises(provenance.Invalid) as raised:
            (function or self.check)()
        self.assertEqual(raised.exception.code, expected)

    def write(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def observe_build(self):
        artifact = self.root / "synthetic-release.archive"
        artifact.write_bytes(b"synthetic web and api release bytes\n")
        identity = self.root / "synthetic.BUILD_ID"
        identity.write_text("fixture-build_1\n", encoding="ascii")
        self.manifest["build_observation"] = {
            "next_build_id": "fixture-build_1",
            "artifact_sha256": provenance.artifact_digest(artifact),
            "input_fingerprint": self.manifest["input_fingerprint"],
        }
        return artifact, identity

    def test_valid_draft_has_no_build_or_runtime_claim(self):
        self.assertEqual(self.check(), [])
        self.assertTrue(all(v is None for v in self.manifest["build_observation"].values()))
        self.assertEqual(self.manifest["build_verification"], "NOT VERIFIED")
        self.assertEqual(self.manifest["runtime_verification"], "NOT VERIFIED")

    def test_every_required_field_is_required(self):
        original = copy.deepcopy(self.manifest)
        paths = [(key,) for key in original]
        paths += [("sources", role, key) for role in ("web", "api") for key in ("commit", "dirty")]
        paths += [("sources", role) for role in ("web", "api")]
        paths += [("public_config", key) for key in self.config]
        paths += [("build_observation", key) for key in original["build_observation"]]
        for path in paths:
            with self.subTest(path=path):
                self.manifest = copy.deepcopy(original)
                target = self.manifest
                for key in path[:-1]:
                    target = target[key]
                del target[path[-1]]
                self.code("E_REQUIRED")

    def test_invalid_source_revisions(self):
        for role in ("web", "api"):
            for value in ("", "abc123", "g" * 40, "A" * 40, "0" * 40, "1" * 64,
                          "1" * 40 + "\n", None, 123, True, "SENSITIVE-SENTINEL"):
                with self.subTest(role=role, value=value):
                    self.manifest["sources"][role]["commit"] = value
                    self.code("E_SOURCE_REVISION")
            self.manifest["sources"][role]["commit"] = self.sources[role]["commit"]

    def test_source_dirty_record_and_current_tree_are_rejected(self):
        for role in ("web", "api"):
            for recorded in (True, False):
                with self.subTest(role=role, recorded=recorded):
                    target = self.manifest["sources"] if recorded else self.sources
                    target[role]["dirty"] = True
                    self.assertIn("E_SOURCE_DIRTY", self.check())
                    target[role]["dirty"] = False

    def test_dirty_status_is_not_a_truthy_string(self):
        for value in ("false", 0, 1, None):
            self.manifest["sources"]["web"]["dirty"] = value
            self.code("E_SOURCE_DIRTY")

    def test_changed_current_commit_is_rejected(self):
        self.sources["api"]["commit"] = "3" * 40
        self.assertIn("E_SOURCE_CHANGED", self.check())

    def test_expected_sources_cannot_bypass_validation(self):
        self.sources["web"]["commit"] = "malformed"
        self.code("E_SOURCE_REVISION")

    def test_unknown_schema_versions_and_types(self):
        for value in (0, 2, "1", True, 1.0, None):
            self.manifest["schema_version"] = value
            self.code("E_SCHEMA_VERSION")

    def test_nonobject_manifest_is_rejected(self):
        for value in (None, [], 1, "SENSITIVE-SENTINEL"):
            self.manifest = value
            self.code("E_STRUCTURE")

    def test_unknown_fields_are_rejected_at_all_levels(self):
        for path in ((), ("sources",), ("sources", "web"), ("public_config",), ("build_observation",)):
            self.manifest = provenance.generate(self.sources, self.config, self.config)
            target = self.manifest
            for key in path:
                target = target[key]
            target["SENSITIVE-SENTINEL"] = "SENSITIVE-SENTINEL"
            self.code("E_FIELDS")

    def test_public_value_allowlist_requires_exact_operator_approval(self):
        changed = dict(self.config, NEXT_PUBLIC_API_BASE="https://changed.example.com")
        self.code("E_CONFIG_APPROVAL", lambda: provenance.public_config(changed, self.config))

    def test_approved_configuration_change_invalidates_old_manifest(self):
        self.config["NEXT_PUBLIC_API_BASE"] = "https://changed.example.com"
        self.code("E_CONFIG_APPROVAL")

    def test_all_private_and_unknown_keys_are_rejected_before_hashing(self):
        for key in ("DATABASE_URL", "BETTER_AUTH_SECRET", "TOKEN", "PRIVATE_KEY", "NEXT_PUBLIC_TOKEN"):
            candidate = dict(self.config, **{key: "SENSITIVE-SENTINEL"})
            with patch.object(provenance, "fingerprint", side_effect=AssertionError("must not hash")):
                self.code("E_PUBLIC_CONFIG", lambda: provenance.generate(self.sources, candidate, candidate))

    def test_unsafe_public_values_are_rejected_even_if_allowlisted(self):
        values = ("https://user:SENSITIVE-SENTINEL@api.example.com", "https://api.example.com?token=secret",
                  "https://api.example.com/path", "https://api.example.com#secret", "https://api.example.com?",
                  "https://api.example.com/", "https://API.example.com", "https://api.example.com:0443",
                  "https://api.example.com:0", "https://api.example.com:65536", "https://api.example.com\n",
                  "https://api.example.com\\secret", "https://api.example.com/%61", "SENSITIVE-SENTINEL",
                  "https://中文.example.com", None, [], 1)
        for value in values:
            candidate = dict(self.config, NEXT_PUBLIC_API_BASE=value)
            self.code("E_PUBLIC_CONFIG", lambda: provenance.public_config(candidate, candidate))

    def test_public_key_sets_and_schemes_are_fixed(self):
        for candidate in ({}, [], None, dict(self.config, NEXT_PUBLIC_WS_BASE="https://api.example.com")):
            self.code("E_PUBLIC_CONFIG", lambda: provenance.public_config(candidate, candidate))

    def test_fingerprint_is_canonical_and_has_no_newline(self):
        canonical = provenance.canonical(self.config)
        self.assertNotIn(b"\n", canonical)
        self.assertEqual(provenance.fingerprint(self.config), provenance.fingerprint(dict(reversed(list(self.config.items())))))
        self.assertEqual(canonical, b'{"NEXT_PUBLIC_API_BASE":"https://api.example.com","NEXT_PUBLIC_BETTER_AUTH_URL":"https://web.example.com","NEXT_PUBLIC_WS_BASE":"wss://api.example.com"}')

    def test_invalid_and_stale_configuration_fingerprints(self):
        for value in (None, "", "sha256:abc", "md5:" + "0" * 64, "sha256:" + "G" * 64,
                      "sha256:" + "0" * 64, "sha256:" + "0" * 64 + "\n"):
            self.manifest["public_config_fingerprint"] = value
            self.code("E_CONFIG_FINGERPRINT")

    def test_stale_input_fingerprint(self):
        self.manifest["input_fingerprint"] = "sha256:" + "0" * 64
        self.assertIn("E_INPUT_FINGERPRINT", self.check())

    def test_malformed_input_fingerprint(self):
        self.manifest["input_fingerprint"] = "sha256:bad"
        self.code("E_INPUT_FINGERPRINT")

    def test_observed_build_and_artifact_match_only_proves_equality(self):
        artifact, identity = self.observe_build()
        self.assertEqual(self.check(artifact=artifact, build_id_file=identity), [])
        self.assertEqual(self.check(artifact=artifact, build_id_file=identity, require_verified=True), ["E_BUILD_EVIDENCE"])

    def test_unexpected_artifact_bytes_are_rejected(self):
        artifact, _ = self.observe_build()
        artifact.write_bytes(b"tampered")
        self.assertIn("E_ARTIFACT_CHANGED", self.check(artifact=artifact))

    def test_artifact_changed_during_read_is_rejected(self):
        artifact, _ = self.observe_build()
        original = artifact.stat()
        changed = SimpleNamespace(st_dev=original.st_dev, st_ino=original.st_ino,
                                  st_size=original.st_size + 1,
                                  st_mtime_ns=original.st_mtime_ns,
                                  st_ctime_ns=original.st_ctime_ns)
        with patch.object(provenance.os, "fstat", side_effect=[original, original, changed]):
            self.code("E_ARTIFACT_CHANGED", lambda: provenance.artifact_digest(artifact))

    def test_invalid_artifact_digest(self):
        self.observe_build()
        self.manifest["build_observation"]["artifact_sha256"] = "sha256:bad"
        self.code("E_ARTIFACT_DIGEST")

    def test_stale_build_fingerprint(self):
        self.observe_build()
        self.manifest["build_observation"]["input_fingerprint"] = "sha256:" + "0" * 64
        self.assertIn("E_BUILD_STALE", self.check())

    def test_missing_build_evidence_and_identity_fail_closed(self):
        self.assertEqual(self.check(require_verified=True), ["E_ARTIFACT_MISSING", "E_BUILD_EVIDENCE", "E_BUILD_ID"])

    def test_missing_comparison_files_fail_strict_verification(self):
        self.observe_build()
        self.assertEqual(self.check(require_verified=True), ["E_ARTIFACT_MISSING", "E_BUILD_EVIDENCE", "E_BUILD_ID"])

    def test_partial_build_observations_are_rejected(self):
        self.manifest["build_observation"]["next_build_id"] = "candidate"
        self.assertIn("E_BUILD_INCOMPLETE", self.check())

    def test_ambiguous_or_invalid_manifest_build_identifiers(self):
        for value in ("", "one\ntwo", "a b", "../build", "a" * 129, ["one", "two"]):
            self.manifest["build_observation"]["next_build_id"] = value
            self.code("E_BUILD_ID")

    def test_changed_and_ambiguous_build_id_files(self):
        _, identity = self.observe_build()
        for value in ("another\n", "fixture-build_1\n\n", "fixture-build_1\r\n", "one\ntwo", ""):
            identity.write_text(value, encoding="ascii")
            try:
                self.assertIn("E_BUILD_ID", self.check(build_id_file=identity))
            except provenance.Invalid as error:
                self.assertEqual(error.code, "E_BUILD_ID")

    def test_self_asserted_verification_is_forbidden(self):
        for key in ("build_verification", "runtime_verification"):
            self.manifest[key] = "VERIFIED"
            self.code("E_TRUST_CLAIM")
            self.manifest[key] = "NOT VERIFIED"

    def test_absent_artifact_record_cannot_be_filled_by_existing_file(self):
        artifact = self.root / "existing"
        artifact.write_bytes(b"existing bytes prove no source relationship")
        self.assertIn("E_ARTIFACT_MISSING", self.check(artifact=artifact))
        self.assertIsNone(self.manifest["build_observation"]["artifact_sha256"])

    def test_json_duplicate_keys_and_nonfinite_numbers_are_rejected(self):
        for value in ('{"a":1,"a":1}', '{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}', '{broken'):
            path = self.root / "input"
            path.write_text(value, encoding="utf-8")
            self.code("E_JSON", lambda: provenance.read_json(path))

    def test_bounded_regular_utf8_inputs(self):
        invalid = self.root / "invalid"
        invalid.write_bytes(b"\xff")
        large = self.root / "large"
        large.write_bytes(b" " * (provenance.MAX_JSON_BYTES + 1))
        link = self.root / "symlink"
        link.symlink_to(invalid)
        for path in (invalid, large, link, self.root, self.root / "SENSITIVE-SENTINEL"):
            self.code("E_FILE", lambda: provenance.read_json(path))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO only")
    def test_fifo_json_artifact_and_identity_rejected_without_blocking(self):
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        for reader in (provenance.read_json, provenance.artifact_digest, provenance.read_build_id):
            self.code("E_FILE", lambda: reader(fifo))

    def test_artifact_directories_symlinks_and_missing_files_are_rejected(self):
        artifact, _ = self.observe_build()
        link = self.root / "link"
        link.symlink_to(artifact)
        for path in (link, self.root, self.root / "missing"):
            self.code("E_FILE", lambda: self.check(artifact=path))

    def test_no_mutation_or_process_environment_fallback(self):
        before = copy.deepcopy((self.manifest, self.sources, self.config))
        with patch.dict(os.environ, {"DATABASE_URL": "SENSITIVE-SENTINEL", "NEXT_PUBLIC_API_BASE": "SENSITIVE-SENTINEL"}):
            self.assertEqual(self.check(), [])
            self.code("E_PUBLIC_CONFIG", lambda: provenance.generate(self.sources, {}, {}))
        self.assertEqual(before, (self.manifest, self.sources, self.config))

    def test_generated_manifest_owns_its_source_snapshot(self):
        before = copy.deepcopy(self.manifest)
        self.sources["web"]["commit"] = "3" * 40
        self.sources["api"]["dirty"] = True
        self.config["NEXT_PUBLIC_API_BASE"] = "https://changed.example.com"
        self.assertEqual(self.manifest, before)

    def test_source_snapshot_uses_head_and_status_without_git_mutation(self):
        outputs = [str(self.root).encode(), b"1" * 40 + b"\n", b"?? fixture\n"]
        with patch.object(provenance.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, stdout=value, stderr=b"") for value in outputs]) as runner:
            self.assertEqual(provenance.source_state(self.root), {"commit": "1" * 40, "dirty": True})
        self.assertEqual([call.args[0][6] for call in runner.call_args_list], ["rev-parse", "rev-parse", "status"])
        for call in runner.call_args_list:
            self.assertIn("--no-optional-locks", call.args[0])
            self.assertIn("core.fsmonitor=false", call.args[0])
            self.assertNotIn("DATABASE_URL", call.kwargs["env"])

    def test_git_errors_are_redacted(self):
        with patch.object(provenance.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 1, stdout=b"SENSITIVE-SENTINEL", stderr=b"SENSITIVE-SENTINEL")):
            self.code("E_SOURCE_GIT", lambda: provenance.source_state(self.root))

    def args(self, command):
        public = self.write("public.json", self.config)
        approved = self.write("approved.json", self.config)
        args = [command, "--web-repo", "synthetic-web", "--api-repo", "synthetic-api",
                "--public-config", str(public), "--approved-public-config", str(approved)]
        if command != "generate":
            args += ["--manifest", str(self.write("manifest.json", self.manifest))]
        return args

    def invoke(self, args, state=None):
        out, err = io.StringIO(), io.StringIO()
        # Use distinct synthetic commits for Web and API.
        with patch.object(provenance, "source_state", side_effect=[
                (state or self.sources["web"]), (state or self.sources["api"])]) as reader:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = provenance.main(args)
        return status, out.getvalue(), err.getvalue(), reader

    def test_cli_generate_and_check_are_explicitly_unverified(self):
        status, output, error, _ = self.invoke(self.args("generate"))
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output), self.manifest)
        self.assertIn("NOT VERIFIED N_BUILD_PROVENANCE", error)
        self.assertIn("NOT VERIFIED N_RUNTIME", error)
        status, output, error, _ = self.invoke(self.args("check"))
        self.assertEqual((status, output), (0, ""))
        self.assertIn("P_MANIFEST_CONSISTENCY", error)

    def test_cli_dirty_generate_outputs_truthful_draft_and_nonzero(self):
        status, output, error, _ = self.invoke(self.args("generate"), state={"commit": "1" * 40, "dirty": True})
        self.assertEqual(status, 1)
        self.assertTrue(json.loads(output)["sources"]["web"]["dirty"])
        self.assertIn("E_SOURCE_DIRTY", error)
        self.assertNotIn("PASS", error)

    def test_cli_never_auto_reads_or_stamps_existing_next_directory(self):
        args = self.args("generate")
        expected = {provenance.SCHEMA_PATH, self.root / "public.json", self.root / "approved.json"}
        original = provenance.read_json
        with patch.object(provenance, "read_json", side_effect=original) as reader, patch.object(
                provenance, "artifact_digest", side_effect=AssertionError("must not inspect artifact")):
            status, output, _, _ = self.invoke(args)
        self.assertEqual(status, 0)
        self.assertEqual({call.args[0] for call in reader.call_args_list}, expected)
        self.assertTrue(all(v is None for v in json.loads(output)["build_observation"].values()))

    def test_cli_redacts_secrets_in_files_keys_values_paths_and_arguments(self):
        args = self.args("check")
        self.write("public.json", {"DATABASE_URL": "postgres://user:SENSITIVE-SENTINEL@host/db"})
        status, output, error, reader = self.invoke(args)
        self.assertEqual(status, 1)
        reader.assert_not_called()
        self.assertNotIn("SENSITIVE-SENTINEL", output + error)
        for argv in ([], ["--SENSITIVE-SENTINEL"], self.args("generate") + ["--artifact", "SENSITIVE-SENTINEL"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                provenance.main(argv)
            self.assertEqual(raised.exception.code, 2)
            self.assertNotIn("SENSITIVE-SENTINEL", err.getvalue())

    def test_actual_cli_process_exit_codes_with_synthetic_source_reader(self):
        # Isolated process, deterministic Git substitute, no applications or network.
        harness = (
            "import importlib.util,socket,sys;"
            "s=importlib.util.spec_from_file_location('p',sys.argv[1]);"
            "p=importlib.util.module_from_spec(s);s.loader.exec_module(p);"
            "socket.socket=lambda *a,**k:(_ for _ in ()).throw(AssertionError('network forbidden'));"
            "p.source_state=lambda path: {'commit':('1' if str(path)=='synthetic-web' else '2')*40,'dirty':False};"
            "sys.exit(p.main(sys.argv[2:]))"
        )
        for command, expected in (("generate", 0), ("check", 0), ("verify", 1)):
            process = subprocess.run([sys.executable, "-B", "-c", harness, str(SCRIPT), *self.args(command)],
                                     capture_output=True, text=True, timeout=10)
            self.assertEqual(process.returncode, expected, process.stderr)
            self.assertIn("NOT VERIFIED N_RUNTIME", process.stderr)
            if command == "verify":
                self.assertIn("E_BUILD_EVIDENCE", process.stderr)
        artifact, identity = self.observe_build()
        process = subprocess.run([sys.executable, "-B", "-c", harness, str(SCRIPT), *self.args("verify"),
                                  "--artifact", str(artifact), "--build-id-file", str(identity)],
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 1)
        self.assertIn("E_BUILD_EVIDENCE", process.stderr)
        self.assertNotIn("E_BUILD_ID", process.stderr)
        self.assertNotIn("E_ARTIFACT_CHANGED", process.stderr)
        self.manifest["schema_version"] = 99
        process = subprocess.run([sys.executable, "-B", "-c", harness, str(SCRIPT), *self.args("check")],
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 1)
        self.assertIn("E_SCHEMA_VERSION", process.stderr)
        process = subprocess.run([sys.executable, "-B", str(SCRIPT), "SENSITIVE-SENTINEL"],
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 2)
        self.assertIn("E_ARGUMENTS", process.stderr)
        self.assertNotIn("SENSITIVE-SENTINEL", process.stdout + process.stderr)


if __name__ == "__main__":
    unittest.main()
