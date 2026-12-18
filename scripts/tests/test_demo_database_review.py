"""Synthetic offline controls; never instantiate a database driver or app."""
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import demo_database_review as review


class DatabaseReviewTests(unittest.TestCase):
    def setUp(self):
        self.catalog = review.expected_catalog()
        self.contract = json.loads((review.INPUTS / "contract.json").read_text())

    def reject(self, mutate):
        mutate(self.catalog)
        with self.assertRaises(review.Rejected):
            review.validate_catalog(self.catalog)

    def test_reviewed_package(self):
        self.assertFalse(review.validate_package()["sql_applied"])

    def test_exact_target(self):
        review.validate_target(self.contract["target"])

    def test_fixtures_cannot_mutate_review_oracle(self):
        self.catalog["tables"]["personai_auth.account"]["columns"].remove("password")
        self.catalog["tables"]["public.workout_records"]["grants"][review.API].append("DELETE")
        self.assertIn("password", review.expected_catalog()["tables"]["personai_auth.account"]["columns"])
        self.assertNotIn("DELETE", review.expected_catalog()["tables"]["public.workout_records"]["grants"][review.API])

    def test_unsafe_targets(self):
        for key, bad in [("host", "localhost"), ("host", "0.0.0.0"), ("host", "remote.invalid"), ("port", 55432), ("port", "55433"), ("port", 55433.0), ("database", "postgres"), ("runtime_root", "/tmp/personai"), ("auth_schema", "public"), ("migration_head", "head")]:
            with self.subTest(key=key, bad=bad):
                target = dict(self.contract["target"], **{key: bad})
                with self.assertRaises(review.Rejected):
                    review.validate_target(target)

    def test_url_isolation(self):
        base = "postgresql+psycopg://personai_demo_local_api:fixture-only@127.0.0.1:55433/personai_demo_release"
        review.validate_database_url(base, "api")
        review.validate_database_url(base.replace("+psycopg", "").replace("local_api:", "local_web:"), "web")
        for changed in [base.replace("55433", "55432"), base.replace("127.0.0.1", "localhost"), base.replace("127.0.0.1", "remote.invalid"), base.replace("personai_demo_release", "postgres"), base + "?options=-csearch_path=public", base + "#fragment", base.replace("local_api:", "local_owner:"), base.replace("fixture-only", ""), "sqlite:///personai.db", base.replace("55433", "wrong")]:
            with self.subTest(url_case=changed.split(":")[0]):
                with self.assertRaises(review.Rejected):
                    review.validate_database_url(changed, "api")

    def test_superuser_runtime(self):
        self.reject(lambda c: c["roles"][review.API].update(superuser=True))

    def test_bypassrls_runtime(self):
        self.reject(lambda c: c["roles"][review.WEB].update(bypassrls=True))

    def test_migrator_createrole(self):
        self.reject(lambda c: c["roles"][review.PREFIX + "migrator"].update(createrole=True))

    def test_runtime_membership(self):
        self.reject(lambda c: c["memberships"].append({"role": review.OWNER, "member": review.API, "set": True}))

    def test_migrator_automatic_inheritance(self):
        self.reject(lambda c: c["memberships"][0].update(inherit=True))

    def test_missing_boolean_fails(self):
        self.reject(lambda c: c["roles"][review.API].pop("superuser"))

    def test_null_flag_fails(self):
        self.reject(lambda c: c["roles"][review.API].update(bypassrls=None))

    def test_string_flag_fails(self):
        self.reject(lambda c: c["roles"][review.API].update(bypassrls="false"))

    def test_public_connect(self):
        self.reject(lambda c: c["database_public_acl"].append("CONNECT"))

    def test_runtime_temp(self):
        self.reject(lambda c: c["database_temp"].append(review.API))

    def test_schema_create(self):
        self.reject(lambda c: c["schema_grants"]["public"][review.API].append("CREATE"))

    def test_public_schema_usage(self):
        self.reject(lambda c: c["schema_grants"]["personai_auth"].update(PUBLIC=["USAGE"]))

    def test_schema_owner(self):
        self.reject(lambda c: c["schema_owners"].update(public=review.API))

    def test_runtime_table_owner(self):
        self.reject(lambda c: c["tables"]["public.workout_records"].update(owner=review.API))

    def test_missing_rls(self):
        self.reject(lambda c: c["tables"]["public.inbody_profiles"].update(rls=False))

    def test_missing_force_rls(self):
        self.reject(lambda c: c["tables"]["public.body_profiles"].update(force_rls=False))

    def test_missing_update_check(self):
        self.reject(lambda c: c["tables"]["public.body_profiles"]["policies"]["UPDATE"].update(check=None))

    def test_public_policy(self):
        self.reject(lambda c: c["tables"]["public.body_profiles"]["policies"]["SELECT"].update(roles=["PUBLIC"]))

    def test_missing_policy(self):
        self.reject(lambda c: c["tables"]["public.workout_records"]["policies"].pop("INSERT"))

    def test_web_application_access(self):
        self.reject(lambda c: c["tables"]["public.body_profiles"]["grants"].update({review.WEB: ["SELECT"]}))

    def test_api_authentication_access(self):
        self.reject(lambda c: c["tables"]["personai_auth.account"]["grants"].update({review.API: ["SELECT"]}))

    def test_missing_auth_table(self):
        self.reject(lambda c: c["tables"].pop("personai_auth.jwks"))

    def test_missing_auth_column(self):
        self.reject(lambda c: c["tables"]["personai_auth.account"]["columns"].remove("password"))

    def test_missing_auth_index(self):
        self.reject(lambda c: c["auth_indexes"].remove("session_token_key"))

    def test_wrong_foreign_key(self):
        self.reject(lambda c: c["auth_foreign_keys"].update({"account.userId": "user.id"}))

    def test_excess_jwks_update(self):
        self.reject(lambda c: c["tables"]["personai_auth.jwks"]["grants"][review.WEB].append("UPDATE"))

    def test_excess_workout_delete(self):
        self.reject(lambda c: c["tables"]["public.workout_records"]["grants"][review.API].append("DELETE"))

    def test_runtime_migration_version_access(self):
        self.reject(lambda c: c["tables"]["public.alembic_version"]["grants"].update({review.API: ["UPDATE"]}))

    def test_sequence_grant(self):
        self.reject(lambda c: c["sequences"].update({"personai_auth.id_seq": {review.WEB: ["USAGE"]}}))

    def test_future_runtime_grant(self):
        self.reject(lambda c: c["future_runtime_grants"].append("ALL TABLES"))

    def test_future_public_execute(self):
        self.reject(lambda c: c["future_public_grants"].append("EXECUTE"))

    def test_unapproved_role(self):
        self.reject(lambda c: c["roles"].update({"unexpected": {"superuser": False}}))

    def test_missing_revision(self):
        with self.assertRaises(review.Rejected):
            review.validate_chain({"0001": 'revision="0001"\ndown_revision=None'})

    def test_chain_and_wrong_parent(self):
        sources = {k: f'revision="{k}"\ndown_revision={v!r}' for k, v in review.CHAIN.items()}
        review.validate_chain(sources)
        sources["0004"] = 'revision="0004"\ndown_revision="0002"'
        with self.assertRaises(review.Rejected):
            review.validate_chain(sources)

    def test_duplicate_revision(self):
        with self.assertRaises(review.Rejected):
            review.validate_chain({str(i): 'revision="0001"\ndown_revision=None' for i in range(4)})

    def test_generated_auth_objects(self):
        raw = (review.INPUTS / "20-better-auth.generated.NOT_APPROVED.sql").read_text()
        review.validate_generated_auth(raw)
        for changed in [raw.replace('create table "jwks"', 'create table "keys"'), raw.replace('"userId" uuid', '"userId" text'), raw + 'DROP SCHEMA public;', raw.replace('create index "session_userId_idx"', 'create index "other"')]:
            with self.assertRaises(review.Rejected):
                review.validate_generated_auth(changed)

    def test_unexpected_sql_resources_and_secrets(self):
        files = {name: (review.INPUTS / name).read_bytes() for name in review.REVIEWED_FILES}
        for suffix in [b'\nGRANT ALL ON SCHEMA public TO PUBLIC;', b'\nALTER ROLE personai_demo_local_api SUPERUSER;', b'\n-- /Users/yincheng/development/personai-demo/pgdata', b"\n-- DATABASE_URL=postgresql://web:synthetic-exposed@127.0.0.1:55433/personai_demo_release", b'\nSELECT pg_sleep(1);']:
            changed = dict(files)
            changed["00-roles.sql"] += suffix
            with self.assertRaises(review.Rejected):
                review.validate_review_files(changed)

    def test_extra_sql_file(self):
        files = {name: (review.INPUTS / name).read_bytes() for name in review.REVIEWED_FILES}
        files["extra.sql"] = b"SELECT 1;"
        with self.assertRaises(review.Rejected):
            review.validate_review_files(files)

    def test_cli_failure_is_redacted_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text('{"SECRET": "synthetic-exposed-value"}')
            result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "demo_database_review.py"), "--catalog-fixture", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "FAIL E_DATABASE_REVIEW\n")
            self.assertEqual(result.stderr, "")

    def test_tools_have_no_database_or_network_imports(self):
        tree = ast.parse((SCRIPTS / "demo_database_review.py").read_text())
        modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        modules |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertFalse(modules & {"psycopg", "sqlalchemy", "socket", "httpx", "subprocess", "dotenv"})

    def test_alembic_candidate_fails_before_sql_without_authorization(self):
        import types
        path = SCRIPTS / "database_migration_review/env.py"
        # Stub imports so this test cannot import an engine or execute a migration.
        old = {name: sys.modules.get(name) for name in ("alembic", "sqlalchemy")}
        sys.modules["alembic"] = types.SimpleNamespace(context=types.SimpleNamespace(config=types.SimpleNamespace(attributes={})))
        sys.modules["sqlalchemy"] = types.SimpleNamespace(text=lambda s: self.fail("SQL reached"))
        try:
            with self.assertRaisesRegex(RuntimeError, "E_MIGRATION_NOT_AUTHORIZED"):
                exec(compile(path.read_text(), str(path), "exec"), {})
        finally:
            for name, value in old.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value

    def test_alembic_target_guard_with_synthetic_connection(self):
        import types
        path = SCRIPTS / "database_migration_review/env.py"
        old = {name: sys.modules.get(name) for name in ("alembic", "sqlalchemy")}
        expected = {"db": "personai_demo_release", "login": "personai_demo_local_migrator", "effective": review.OWNER, "host": "127.0.0.1", "port": 55433, "version": "170011", "path": "public, pg_catalog"}
        try:
            for key, value in [("db", "postgres"), ("login", review.API), ("effective", review.API), ("host", None), ("host", "127.0.0.1/32"), ("port", 55432), ("version", "170010"), ("path", "personai_auth")]:
                actual = dict(expected, **{key: value})
                connection = types.SimpleNamespace(dialect=types.SimpleNamespace(name="postgresql"), in_transaction=lambda: True,
                    execute=lambda _query: types.SimpleNamespace(mappings=lambda: types.SimpleNamespace(one=lambda: actual)))
                attributes = {"phase2c3b_authorized": True, "operation": "upgrade-to-0004", "reviewed_connection": connection, "verified_cluster_identity": {"system_identifier": "fixture-only"}}
                context = types.SimpleNamespace(config=types.SimpleNamespace(attributes=attributes), is_offline_mode=lambda: False, get_revision_argument=lambda: "0004", configure=lambda **_args: self.fail("migration configure reached"))
                sys.modules["alembic"] = types.SimpleNamespace(context=context)
                sys.modules["sqlalchemy"] = types.SimpleNamespace(text=lambda s: s)
                with self.subTest(field=key, value=value):
                    with self.assertRaisesRegex(RuntimeError, "E_MIGRATION_TARGET"):
                        exec(compile(path.read_text(), str(path), "exec"), {})
        finally:
            for name, value in old.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value


if __name__ == "__main__":
    unittest.main()
