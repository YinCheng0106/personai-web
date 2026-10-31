"""Synthetic offline runtime contract controls; no sockets, services or databases."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import demo_runtime_contract as runtime
import demo_provenance as provenance


class ContractTests(unittest.TestCase):
    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        path.chmod(0o600)
        return {'file': name, 'sha256': runtime.digest(path)}

    def archive(self, build_id='synthetic-local-build', extra=None):
        members = {'next/BUILD_ID': build_id.encode(),
            'next/required-server-files.json': json.dumps({'files': ['.next/BUILD_ID']}).encode(),
            'next/next-server.js.nft.json': json.dumps({'files': ['../node_modules/pg/index.js']}).encode()}
        members.update(extra or {})
        with tarfile.open(self.root / 'web.tar.gz', 'w:gz') as archive:
            for name, raw in members.items():
                member = tarfile.TarInfo(name)
                member.size = len(raw)
                archive.addfile(member, io.BytesIO(raw))
        return runtime.digest(self.root / 'web.tar.gz')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.root.chmod(0o700)
        api = self.write('api.whl', b'synthetic immutable wheel fixture')
        mocked = patch.object(runtime, 'API_DIGEST', api['sha256'])
        mocked.start()
        self.addCleanup(mocked.stop)
        origin, api_origin, ws_origin = runtime.ORIGINS['demo-local']
        public = dict(zip(runtime.PUBLIC_KEYS, (origin, api_origin, ws_origin)))
        # Intentionally synthetic non-usable fixture credentials; never provisioned.
        self.web_env = public | {'NODE_ENV': 'production', 'DATABASE_URL':
            'postgresql://personai_demo_local_web:' + 'w' * 43 + '@127.0.0.1:55433/personai_demo_release',
            'BETTER_AUTH_SECRET': 'synthetic-fixture-0123456789-ABCDEF-NOT-A-SECRET', 'BETTER_AUTH_URL': origin,
            'BETTER_AUTH_TRUSTED_ORIGINS': origin, 'AUTH_ISSUER': origin, 'AUTH_AUDIENCE': 'personai-api'}
        self.api_env = {'DATABASE_URL': 'postgresql+psycopg://personai_demo_local_api:' + 'a' * 43
            + '@127.0.0.1:55433/personai_demo_release', 'AUTH_ISSUER': origin,
            'AUTH_AUDIENCE': 'personai-api', 'AUTH_JWKS_URL': origin + '/api/auth/jwks',
            'CORS_ORIGINS': origin, 'PYTHON_DOTENV_DISABLED': '1'}
        self.write('secrets/web.json', self.web_env)
        self.write('secrets/api.json', self.api_env)
        files = {}
        for name in ('node_modules/pg/index.js', 'node_modules/next/dist/bin/next', 'next.config.mjs',
            'scripts/verify_local_fonts.mjs', 'public/logo.png', 'public/fonts/geist/manifest.json',
            'public/fonts/geist/Geist-Variable.woff2', 'public/fonts/geist/GeistMono-Variable.woff2',
            'public/fonts/geist/LICENSE.txt', 'public/fonts/geist/OFL.txt', 'python-runtime.lock'):
            files[name] = self.write(name, b'synthetic dependency fixture')['sha256']
        self.python = {'python': '3.12.13', 'platform': 'darwin-arm64',
            'requirements_lock_sha256': files['python-runtime.lock'],
            'packages': dict.fromkeys(('personai-api', 'fastapi', 'uvicorn', 'starlette', 'pydantic',
                'pydantic-core', 'websockets', 'numpy', 'pandas', 'sqlalchemy', 'greenlet', 'psycopg',
                'psycopg-binary', 'python-dotenv', 'pyjwt', 'cryptography', 'alembic'), 'fixture-1')}
        files['python-runtime.inventory.json'] = self.write('python-runtime.inventory.json', self.python)['sha256']
        self.dependencies = {'files': files, 'python_lock_sha256': files['python-runtime.lock'],
            'node_version': 'v26.12.1', 'python_version': '3.12.13'}
        self.migration = {'api_source': runtime.API_SOURCE, 'revision': '0004',
            'auth_schema_sha256': 'f' * 64, 'api_rls_policy': 'demo-api-role-v1',
            'instance_id': 'personai-release-demo-local-v1', 'data_dir': str(self.root / 'postgres/data'),
            'profile': 'demo-local', 'database': '127.0.0.1:55433/personai_demo_release'}
        self.contract = {'version': 1, 'profile': 'demo-local', 'root': str(self.root),
            'public_config': public, 'web': {'file': 'web.tar.gz', 'sha256': self.archive(),
                'build_id': 'synthetic-local-build', 'public_config_fingerprint': provenance.fingerprint(public)},
            'api': api, 'web_env': 'secrets/web.json', 'api_env': 'secrets/api.json',
            'dependencies': self.write('dependencies.json', self.dependencies),
            'migration': self.write('migration.json', self.migration),
            'observation': {'ports': runtime.PORTS.copy(), 'listeners': [], 'existing_processes': []}}

    def rejects(self, code):
        with self.assertRaises(runtime.Invalid) as error:
            runtime.validate_contract(self.contract)
        self.assertEqual(error.exception.code, code)

    def test_consistent_fixture_is_not_runtime_or_admission_pass(self):
        statuses = runtime.validate_contract(self.contract)
        self.assertIn('RUNTIME NOT VERIFIED', statuses)
        self.assertIn('BUILD ADMISSION REQUIRED SEPARATELY; NO START AUTHORIZATION', statuses)

    def test_missing_artifact(self):
        (self.root / 'web.tar.gz').unlink()
        with self.assertRaises(OSError):
            runtime.validate_contract(self.contract)

    def test_tampered_artifact(self):
        (self.root / 'web.tar.gz').write_bytes(b'tampered')
        self.rejects('E_ARTIFACT_DIGEST')

    def test_wrong_build_identity(self):
        self.contract['web']['build_id'] = 'wrong'
        self.rejects('E_BUILD_ID')

    def test_public_artifact_cannot_be_local(self):
        self.contract['web']['sha256'] = runtime.WEB_DIGEST
        self.contract['web']['build_id'] = runtime.BUILD_ID
        self.rejects('E_LOCAL_CANDIDATE')

    def test_wrong_public_profile(self):
        self.contract['profile'] = 'demo-public'
        self.rejects('E_PROFILE')

    def test_wrong_build_fingerprint(self):
        self.contract['web']['public_config_fingerprint'] = 'sha256:' + 'a' * 64
        self.rejects('E_PROFILE')

    def test_missing_secret(self):
        self.web_env['BETTER_AUTH_SECRET'] = ''
        self.write('secrets/web.json', self.web_env)
        self.rejects('E_RUNTIME_SECRET')

    def test_missing_environment_key(self):
        del self.api_env['DATABASE_URL']
        self.write('secrets/api.json', self.api_env)
        self.rejects('E_RUNTIME_ENV')

    def test_reused_credentials_within_profile(self):
        self.api_env['DATABASE_URL'] = self.api_env['DATABASE_URL'].replace('a' * 43, 'w' * 43)
        self.write('secrets/api.json', self.api_env)
        self.rejects('E_RUNTIME_SECRET')

    def test_environment_permissions(self):
        (self.root / 'secrets/web.json').chmod(0o644)
        self.rejects('E_SECRET_PERMISSIONS')

    def test_private_directory_permissions(self):
        (self.root / 'secrets').chmod(0o755)
        self.rejects('E_SECRET_PERMISSIONS')

    def test_unsafe_database_variants(self):
        original = self.api_env['DATABASE_URL']
        for value in (original.replace('127.0.0.1', 'localhost'), original.replace('55433', '5432'),
                      original.replace('personai_demo_release', 'postgres'),
                      original + '?host=remote.example', 'sqlite:///./personai.db'):
            with self.subTest(target=value):
                self.api_env['DATABASE_URL'] = value
                self.write('secrets/api.json', self.api_env)
                self.rejects('E_DATABASE_TARGET')

    def test_wrong_jwks_cors_and_dotenv(self):
        for key, value in (('AUTH_JWKS_URL', 'https://api-demo.yincheng.app/api/auth/jwks'),
                           ('CORS_ORIGINS', '*'), ('PYTHON_DOTENV_DISABLED', '0')):
            with self.subTest(key=key):
                env = self.api_env | {key: value}
                self.write('secrets/api.json', env)
                self.rejects('E_PROFILE')

    def test_port_conflict(self):
        self.contract['observation']['listeners'] = [{'pid': 42, 'port': 55433}]
        self.rejects('E_PORT_CONFLICT')

    def test_missing_port_observation(self):
        del self.contract['observation']['ports']['api']
        self.rejects('E_PORT_OBSERVATION')

    def test_unexpected_existing_process(self):
        self.contract['observation']['existing_processes'] = [{'pid': 42}]
        self.rejects('E_PROCESS_OWNERSHIP')

    def test_process_pid_reuse_and_identity_changes(self):
        expected = {'pid': 42, 'start': 'synthetic-start', 'executable': '/fixture/node',
            'uid': os.getuid(), 'cwd': '/fixture', 'run_id': 'fixture-run',
            'artifact_sha256': 'a' * 64, 'build_id': 'fixture-build'}
        runtime.process_identity(expected, expected.copy())
        for key in expected:
            with self.subTest(key=key), self.assertRaises(runtime.Invalid):
                runtime.process_identity(expected, expected | {key: 'changed'})

    def test_missing_traced_dependency(self):
        del self.dependencies['files']['node_modules/pg/index.js']
        self.contract['dependencies'] = self.write('dependencies.json', self.dependencies)
        self.rejects('E_DEPENDENCIES')

    def test_tampered_dependency(self):
        (self.root / 'node_modules/pg/index.js').write_bytes(b'wrong')
        self.rejects('E_DEPENDENCIES')

    def test_missing_python_runtime_dependency(self):
        del self.python['packages']['psycopg-binary']
        self.dependencies['files']['python-runtime.inventory.json'] = self.write('python-runtime.inventory.json', self.python)['sha256']
        self.contract['dependencies'] = self.write('dependencies.json', self.dependencies)
        self.rejects('E_DEPENDENCIES')

    def test_wrong_or_missing_migration_metadata(self):
        for key, value in (('revision', '0003'), ('revision', None), ('auth_schema_sha256', None),
                           ('api_source', '0' * 40), ('api_rls_policy', 'unknown')):
            with self.subTest(key=key, value=value):
                self.contract['migration'] = self.write('migration.json', self.migration | {key: value})
                self.rejects('E_MIGRATION_METADATA')

    def test_wrong_instance(self):
        self.contract['migration'] = self.write('migration.json', self.migration | {'instance_id': 'existing-dev'})
        self.rejects('E_DATABASE_TARGET')

    def test_emergency_resource_rejected_before_any_file_read(self):
        self.contract['root'] = '/Users/yincheng/development/personai-demo'
        with patch.object(runtime, 'digest', side_effect=AssertionError('must not read')):
            self.rejects('E_PROTECTED_RESOURCE')

    def test_supabase_target_rejected(self):
        self.api_env['DATABASE_URL'] = 'postgresql://fixture:fixture@project.supabase.co/postgres'
        self.write('secrets/api.json', self.api_env)
        self.rejects('E_PROTECTED_RESOURCE')

    def test_symlink_and_path_escape_rejected(self):
        (self.root / 'alias').symlink_to(self.root / 'secrets', target_is_directory=True)
        self.contract['web_env'] = 'alias/web.json'
        self.rejects('E_PATH')
        self.contract['web_env'] = '../outside.json'
        self.rejects('E_PATH')

    def test_archive_traversal_rejected(self):
        self.contract['web']['sha256'] = self.archive(extra={'next/../../outside': b'fixture'})
        self.rejects('E_ARTIFACT_PATH')

    def test_cli_missing_secret_has_nonzero_redacted_output(self):
        self.web_env['BETTER_AUTH_SECRET'] = ''
        self.write('secrets/web.json', self.web_env)
        path = self.root / 'contract.json'
        self.write('contract.json', self.contract)
        # Only this subprocess harness substitutes the synthetic wheel pin; the
        # installed CLI has no identity override switch or environment bypass.
        harness = ('import sys; sys.path.insert(0, sys.argv[1]); '
            'import demo_runtime_contract as r; r.API_DIGEST = sys.argv[2]; '
            'raise SystemExit(r.main(sys.argv[3:]))')
        result = subprocess.run([sys.executable, '-B', '-c', harness, str(SCRIPTS),
            self.contract['api']['sha256'], 'check', '--contract', str(path)],
            capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertEqual(result.stderr, 'FAIL E_RUNTIME_SECRET\n')
        self.assertNotIn(str(self.root), result.stderr)

    def test_release_cli_rejects_missing_and_wrong_candidate(self):
        args = ['release', '--candidate', str(self.root / 'absent.json'), '--approval', str(self.root / 'approval.json')]
        for flag in ('--web-evidence-root', '--api-evidence-root', '--web-repo', '--api-repo'):
            args.extend([flag, str(self.root)])
        for exists in (False, True):
            if exists:
                self.write('absent.json', {'fixture': 'tampered'})
            result = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'demo_runtime_contract.py'), *args],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, '')
            self.assertIn(result.stderr, ('FAIL E_INPUT\n', 'FAIL E_CANDIDATE_DIGEST\n'))


if __name__ == '__main__':
    unittest.main()
