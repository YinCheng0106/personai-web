"""Synthetic offline fixtures only; run with python3 -B -m unittest discover."""

import contextlib
import copy
import importlib.util
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "demo_doctor.py"
SPEC = importlib.util.spec_from_file_location("demo_doctor", SCRIPT)
doctor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(doctor)


def fixtures(public=False):
    web_origin = "https://demo.example.com" if public else "http://localhost:3000"
    api_origin = "https://api.example.com" if public else "http://localhost:8000"
    database = "postgresql://demo_role:synthetic-password@127.0.0.1:5544/personai_demo"
    web = {
        "DATABASE_URL": database,
        "BETTER_AUTH_SECRET": "synthetic-only-0123456789-abcdefghijklmnopqrstuvwxyz",
        "BETTER_AUTH_URL": web_origin,
        "NEXT_PUBLIC_BETTER_AUTH_URL": web_origin,
        "BETTER_AUTH_TRUSTED_ORIGINS": web_origin,
        "AUTH_ISSUER": web_origin,
        "AUTH_AUDIENCE": "personai-api",
        "NEXT_PUBLIC_API_BASE": api_origin,
        "NEXT_PUBLIC_WS_BASE": api_origin.replace("http", "ws", 1),
    }
    api = {
        "DATABASE_URL": database,
        "AUTH_ISSUER": web_origin,
        "AUTH_AUDIENCE": "personai-api",
        "AUTH_JWKS_URL": web_origin + "/api/auth/jwks",
        "CORS_ORIGINS": web_origin,
    }
    return web, api, doctor.Policy("public" if public else "local", "127.0.0.1", 5544, "personai_demo", "isolated-demo")


def dotenv(env):
    return "\n".join(f"{key}='{value}'" for key, value in env.items()) + "\n"


class DoctorTests(unittest.TestCase):
    def setUp(self):
        # An accidental network call is a test failure, even to localhost.
        self.blockers = [
            patch.object(socket, "socket", side_effect=AssertionError("network forbidden")),
            patch.object(socket, "create_connection", side_effect=AssertionError("network forbidden")),
            patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS forbidden")),
        ]
        for blocker in self.blockers:
            blocker.start()
            self.addCleanup(blocker.stop)
        self.web, self.api, self.policy = fixtures()

    def diagnostics(self):
        return doctor.validate(self.web, self.api, self.policy)

    def codes(self):
        return {item.code for item in self.diagnostics()}

    def assert_code(self, code):
        self.assertIn(code, self.codes())

    def test_correct_local_and_public_configuration(self):
        for public in (False, True):
            with self.subTest(public=public):
                self.assertEqual(doctor.validate(*fixtures(public)), [])

    def test_all_required_fields_are_explicit(self):
        for label, required in (("web", doctor.WEB_REQUIRED), ("api", doctor.API_REQUIRED)):
            for key in required:
                with self.subTest(label=label, key=key):
                    web, api, policy = fixtures()
                    del (web if label == "web" else api)[key]
                    self.assertIn("E_REQUIRED", {d.code for d in doctor.validate(web, api, policy)})

    def test_blank_required_field(self):
        self.api["AUTH_AUDIENCE"] = "   "
        self.assert_code("E_REQUIRED")

    def test_auth_server_client_mismatch(self):
        self.web["NEXT_PUBLIC_BETTER_AUTH_URL"] = "http://localhost:3001"
        self.assert_code("E_AUTH_ORIGIN")

    def test_issuer_mismatch_and_issuer_not_auth_origin(self):
        self.api["AUTH_ISSUER"] = "http://localhost:3001"
        self.assert_code("E_JWT_ISSUER")
        self.web["AUTH_ISSUER"] = self.api["AUTH_ISSUER"]
        self.assert_code("E_JWT_ISSUER")

    def test_audience_mismatch_or_ambiguity(self):
        for value in ("other-api", " personai-api ", "personai-api,other", "two audiences"):
            with self.subTest(value=value):
                self.api["AUTH_AUDIENCE"] = value
                self.assert_code("E_JWT_AUDIENCE")

    def test_wrong_jwks_origin_and_path(self):
        for value in ("http://localhost:3001/api/auth/jwks", "http://localhost:3000/jwks"):
            with self.subTest(value=value):
                self.api["AUTH_JWKS_URL"] = value
                self.assert_code("E_JWKS")

    def test_wrong_api_or_ws_scheme(self):
        for key, value in (("NEXT_PUBLIC_API_BASE", "ws://localhost:8000"),
                           ("NEXT_PUBLIC_WS_BASE", "http://localhost:8000")):
            with self.subTest(key=key):
                web, api, policy = fixtures()
                web[key] = value
                self.assertIn("E_URL", {d.code for d in doctor.validate(web, api, policy)})

    def test_api_ws_host_port_and_scheme_pairs(self):
        for value in ("ws://127.0.0.1:8000", "ws://localhost:8001", "wss://localhost:8000"):
            with self.subTest(value=value):
                self.web["NEXT_PUBLIC_WS_BASE"] = value
                self.assert_code("E_API_WS")

    def test_default_effective_ports_correspond(self):
        self.web, self.api, self.policy = fixtures(True)
        self.web["NEXT_PUBLIC_WS_BASE"] += ":443"
        self.assertEqual(self.diagnostics(), [])

    def test_public_https_wss_required(self):
        self.web, self.api, self.policy = fixtures(True)
        self.web["NEXT_PUBLIC_API_BASE"] = "http://api.example.com"
        self.web["NEXT_PUBLIC_WS_BASE"] = "ws://api.example.com"
        self.assert_code("E_PUBLIC_TRANSPORT")
        self.assert_code("E_MIXED_CONTENT")

    def test_public_rejects_loopback_private_hosts(self):
        self.web, self.api, self.policy = fixtures(True)
        for host in ("localhost", "127.0.0.1", "192.168.1.2", "100.64.0.1", "[::1]", "nas.local"):
            with self.subTest(host=host):
                self.web["NEXT_PUBLIC_API_BASE"] = "https://" + host
                self.assert_code("E_PUBLIC_TRANSPORT")

    def test_local_mode_rejects_external_origins(self):
        self.web["NEXT_PUBLIC_API_BASE"] = "https://api.example.com"
        self.assert_code("E_LOCAL_ORIGIN")

    def test_quick_tunnel_stale_values_even_unknown_keys(self):
        for value in ("https://old-demo.trycloudflare.com", "WSS://OLD.trycloudflare.com:443",
                      "https://old.trycloudflare.com.", "https%3A%2F%2Fold.trycloudflare.com"):
            with self.subTest(value=value):
                self.web["UNUSED_OLD_ORIGIN"] = value
                self.assert_code("E_QUICK_TUNNEL")

    def test_origin_allowlists(self):
        self.api["CORS_ORIGINS"] = "http://localhost:3001"
        self.assert_code("E_ORIGIN_MISSING")
        self.assert_code("E_ORIGIN_SET")
        for value in ("*", "https://*.example.com", "http://localhost:3000/", "http://localhost:3000?token=x"):
            with self.subTest(value=value):
                self.api["CORS_ORIGINS"] = value
                self.assert_code("E_URL")

    def test_duplicate_empty_and_extra_origin_entries(self):
        for value in ("http://localhost:3000,", "http://localhost:3000,http://localhost:3000"):
            with self.subTest(value=value):
                self.api["CORS_ORIGINS"] = value
                self.assert_code("E_ORIGIN_LIST")
        self.api["CORS_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"
        self.assert_code("E_ORIGIN_SET")
        self.web["BETTER_AUTH_TRUSTED_ORIGINS"] = self.api["CORS_ORIGINS"]
        self.assertEqual(self.diagnostics(), [])

    def test_remote_or_unapproved_database_host(self):
        for host in ("db.example.com", "project.supabase.co", "192.168.1.2", "localhost"):
            with self.subTest(host=host):
                self.api["DATABASE_URL"] = self.web["DATABASE_URL"].replace("127.0.0.1", host)
                self.assert_code("E_DB_HOST")

    def test_wrong_database_port_name_and_mismatched_targets(self):
        self.api["DATABASE_URL"] = self.web["DATABASE_URL"].replace(":5544/", ":5432/")
        self.assert_code("E_DB_PORT")
        self.assert_code("E_DB_TARGET")
        self.api["DATABASE_URL"] = self.web["DATABASE_URL"].replace("/personai_demo", "/postgres")
        self.assert_code("E_DB_NAME")

    def test_isolation_policy_is_mandatory_and_cannot_approve_remote(self):
        for policy in (self.policy._replace(db_host="db.example.com"), self.policy._replace(db_port=0),
                       self.policy._replace(db_name="personai"), self.policy._replace(db_name="postgres"),
                       self.policy._replace(db_name="notdemo"), self.policy._replace(db_isolation="shared")):
            with self.subTest(policy=policy):
                self.assertIn("E_DB_POLICY", {d.code for d in doctor.validate(self.web, self.api, policy)})

    def test_database_query_and_fragment_parameters(self):
        for suffix in ("?sslmode=require", "?host=production.example.com", "?port=5432", "?dbname=prod",
                       "?options=-csearch_path=public", "?", "#", "#secret"):
            with self.subTest(suffix=suffix):
                self.api["DATABASE_URL"] = self.web["DATABASE_URL"] + suffix
                self.assert_code("E_DB_PARAMETERS")

    def test_invalid_database_urls(self):
        for value in ("sqlite:///personai.db", "postgresql://u:p@localhost/personai_demo",
                      "postgresql://u:p@localhost:5544/", "postgresql://u:p@localhost:5544/a/b",
                      "postgresql://u:p@localhost:5544/personai%5fdemo",
                      "postgresql://u:p@localhost:05544/personai_demo",
                      "postgresql://u:p@localhost:65536/personai_demo",
                      "postgresql://u:p@localhost:5544/personai_demo\\",
                      "postgresql://u:p%ZZ@localhost:5544/personai_demo",
                      "postgresql://u:p@@localhost:5544/personai_demo"):
            with self.subTest(value=value):
                self.api["DATABASE_URL"] = value
                self.assert_code("E_DB_URL")

    def test_database_credentials_required_and_encoded_password_supported(self):
        for credentials in ("u:", ":synthetic", "u:CHANGE_ME", "u:p%00x"):
            with self.subTest(credentials=credentials):
                self.api["DATABASE_URL"] = f"postgresql://{credentials}@127.0.0.1:5544/personai_demo"
                self.assert_code("E_DB_CREDENTIALS")
        self.api["DATABASE_URL"] = "postgresql+psycopg://other_role:p%40ss%3Aword@127.0.0.1:5544/personai_demo"
        self.assertEqual(self.diagnostics(), [])

    def test_ipv6_loopback_database(self):
        self.policy = self.policy._replace(db_host="::1")
        self.web["DATABASE_URL"] = self.api["DATABASE_URL"] = self.web["DATABASE_URL"].replace("127.0.0.1", "[::1]")
        self.assertEqual(self.diagnostics(), [])

    def test_invalid_urls_and_parameters(self):
        for value in ("https:///missing", "//localhost:3000", "http://user:password@localhost:3000",
                      "http://localhost:3000/", "http://localhost:3000/api", "http://localhost:3000?",
                      "http://localhost:3000#", "http://localhost:3000?token=secret", "http://localhost:",
                      "http://localhost:03000", "http://localhost:99999", "http://localhost:0",
                      "http://[::1", "http://localhost:3000\\evil", "http://local host:3000",
                      "http://LOCALHOST:3000", "http://localhost.:3000", "http://local%68ost:3000",
                      "http://127.1:3000", "http://0x7f.0.0.1:3000", "http://0177.0.0.1:3000",
                      "https://example.com\n", "https://ｅxample.com"):
            with self.subTest(value=value):
                self.web["BETTER_AUTH_URL"] = value
                self.assert_code("E_URL")

    def test_secret_presence_and_placeholder_check(self):
        for value in ("short", "CHANGE_ME_WITH_OPENSSL_RAND_BASE64_32", " " * 33):
            with self.subTest(value=value):
                self.web["BETTER_AUTH_SECRET"] = value
                self.assertTrue({"E_AUTH_SECRET", "E_REQUIRED"} & self.codes())

    def test_literal_env_parsing(self):
        env, errors = doctor.parse_env("# comment\nexport A='literal # value' # comment\nB=abc== # comment\nC=\"\"\n", "Web")
        self.assertEqual(errors, [])
        self.assertEqual(env, {"A": "literal # value", "B": "abc==", "C": ""})

    def test_duplicate_assignments_even_same_value_are_failures(self):
        env, errors = doctor.parse_env("A=x\nA=x\n", "Web")
        self.assertEqual([e.code for e in errors], ["E_ENV_DUPLICATE"])

    def test_reject_shell_expansion_and_unsupported_syntax_without_execution(self):
        for value in ("$(touch /tmp/never-create-demo-doctor)", "`uname`", "${HOME}", "$HOME",
                      "abc;exit", "abc && exit", "'unterminated", '"a"junk', "'$HOME'",
                      "one two", "a\\n", "line\x00value"):
            with self.subTest(value=value):
                env, errors = doctor.parse_env("A=" + value, "Web")
                self.assertIn("E_ENV_SYNTAX", {e.code for e in errors})
                self.assertNotIn("A", env)
        for line in ("source unsafe.env", "BAD KEY=value", "A() { echo unsafe; }"):
            self.assertEqual(doctor.parse_env(line, "Web")[1][0].code, "E_ENV_SYNTAX")

    def test_shell_text_in_comments_is_ignored(self):
        env, errors = doctor.parse_env("A='literal' # $HOME $(never-execute)\n# `never-execute`\n", "Web")
        self.assertEqual(errors, [])
        self.assertEqual(env, {"A": "literal"})

    def test_unquoted_embedded_hash_is_rejected_as_ambiguous(self):
        env, errors = doctor.parse_env("A=value#suffix", "Web")
        self.assertNotIn("A", env)
        self.assertEqual(errors[0].code, "E_ENV_SYNTAX")
        self.assertEqual(doctor.parse_env("A='value#suffix'", "Web"), ({"A": "value#suffix"}, []))

    def test_no_environment_fallback_and_no_mutation(self):
        original = copy.deepcopy((self.web, self.api))
        with patch.dict(os.environ, {"AUTH_ISSUER": "SECRET-PRODUCTION", "DATABASE_URL": "SECRET-URL"}):
            self.assertEqual(self.diagnostics(), [])
            self.assertIn("E_REQUIRED", {d.code for d in doctor.validate({}, {}, self.policy)})
        self.assertEqual((self.web, self.api), original)

    def test_not_verified_classification_and_success_exit_semantics(self):
        output, status = doctor.report(self.diagnostics())
        self.assertEqual(status, 0)
        self.assertIn("PASS P_CONFIGURATION:", output)
        for code in ("N_BUILD_PROVENANCE", "N_DB_ISOLATION", "N_RUNTIME", "N_ENV_EFFECTIVE", "N_READINESS"):
            self.assertIn("NOT VERIFIED " + code + ":", output)
            self.assertNotIn("PASS " + code, output)

    def test_failure_never_includes_configuration_pass(self):
        del self.api["AUTH_ISSUER"]
        output, status = doctor.report(self.diagnostics())
        self.assertEqual(status, 1)
        self.assertNotIn("PASS P_CONFIGURATION", output)
        self.assertIn("NOT VERIFIED N_READINESS", output)

    def cli_args(self, web_path, api_path):
        return ["--web-env", str(web_path), "--api-env", str(api_path), "--mode", "local",
                "--db-host", "127.0.0.1", "--db-port", "5544", "--db-name", "personai_demo",
                "--db-isolation", "isolated-demo"]

    def test_cli_success_failure_exit_and_redaction_using_temporary_files(self):
        sentinel = "SENSITIVE-SENTINEL-DO-NOT-PRINT"
        with tempfile.TemporaryDirectory() as directory:
            web_path, api_path = Path(directory) / "web.input", Path(directory) / "api.input"
            web_path.write_text(dotenv(self.web), encoding="utf-8")
            api_path.write_text(dotenv(self.api), encoding="utf-8")
            args = self.cli_args(web_path, api_path)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(doctor.main(args), 0)
            self.assertIn("PASS P_CONFIGURATION", output.getvalue())
            self.web["BETTER_AUTH_SECRET"] = sentinel
            self.web["DATABASE_URL"] = f"postgresql://user:{sentinel}@remote.example.com:5432/prod?token={sentinel}"
            self.web["NEXT_PUBLIC_API_BASE"] = f"https://user:{sentinel}@remote.example.com?token={sentinel}"
            self.web["AUTH_AUDIENCE"] = sentinel
            self.web[sentinel] = sentinel
            web_path.write_text(dotenv(self.web) + f"{sentinel}\n", encoding="utf-8")
            before = (web_path.read_bytes(), api_path.read_bytes())
            output, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(stderr):
                self.assertEqual(doctor.main(args), 1)
            self.assertNotIn(sentinel, output.getvalue() + stderr.getvalue())
            self.assertNotIn(self.web["DATABASE_URL"], output.getvalue())
            self.assertEqual(before, (web_path.read_bytes(), api_path.read_bytes()))
            # Real process exit codes, still only synthetic fixtures and stdlib.
            process = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], capture_output=True, text=True, check=False)
            self.assertEqual(process.returncode, 1)
            self.assertNotIn(sentinel, process.stdout + process.stderr)
            web_path.write_text(dotenv(fixtures()[0]), encoding="utf-8")
            process = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], capture_output=True, text=True, check=False)
            self.assertEqual(process.returncode, 0)

    def test_argument_errors_never_echo_input(self):
        for args in ([], ["--unknown=SENSITIVE-SENTINEL"],
                     self.cli_args("SENSITIVE-SENTINEL", "SENSITIVE-SENTINEL") + ["--db-port", "SENSITIVE-SENTINEL"]):
            with self.subTest(args=args):
                error = io.StringIO()
                with contextlib.redirect_stderr(error), self.assertRaises(SystemExit) as raised:
                    doctor.main(args)
                self.assertEqual(raised.exception.code, 2)
                self.assertIn("E_ARGUMENTS", error.getvalue())
                self.assertNotIn("SENSITIVE-SENTINEL", error.getvalue())

    def test_file_errors_are_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing = root / "SENSITIVE-PATH"
            invalid = root / "invalid"
            invalid.write_bytes(b"\xff")
            big = root / "big"
            big.write_bytes(b"x" * (doctor.MAX_ENV_BYTES + 1))
            link = root / "link"
            link.symlink_to(invalid)
            for path in (missing, root, invalid, big, link):
                with self.subTest(path=path.name):
                    env, errors = doctor.read_env(path, "Web")
                    self.assertEqual(env, {})
                    self.assertEqual(errors[0].code, "E_ENV_FILE")
                    self.assertNotIn(str(path), str(errors))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO only")
    def test_fifo_is_rejected_without_blocking(self):
        with tempfile.TemporaryDirectory() as directory:
            fifo = Path(directory) / "input"
            os.mkfifo(fifo)
            self.assertEqual(doctor.read_env(fifo, "API")[1][0].code, "E_ENV_FILE")

    def test_main_does_not_read_build_artifacts_or_any_other_env_file(self):
        args = self.cli_args("explicit-web", "explicit-api")
        with patch.object(doctor, "read_env", side_effect=[(self.web, []), (self.api, [])]) as reader:
            with patch("builtins.open", side_effect=AssertionError("unexpected file read")), patch.object(
                os, "open", side_effect=AssertionError("unexpected file read")
            ), contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(doctor.main(args), 0)
            self.assertEqual(reader.call_args_list[0].args, (Path("explicit-web"), "Web"))
            self.assertEqual(reader.call_args_list[1].args, (Path("explicit-api"), "API"))
            self.assertIn("NOT VERIFIED N_BUILD_PROVENANCE", output.getvalue())


if __name__ == "__main__":
    unittest.main()
