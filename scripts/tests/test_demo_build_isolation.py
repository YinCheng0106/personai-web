"""Offline isolation controls, including real OS sandbox negative controls."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_build_isolation as isolation


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.root, self.token = isolation.create_workspace()
        # Tests own exactly this unique root; production cleanup has stricter
        # evidence guards and is separately exercised below.
        self.addCleanup(self.remove_fixture)
        self.cwd = self.root / 'fixture'
        self.cwd.mkdir()

    def remove_fixture(self):
        if self.root.exists():
            isolation.owned_workspace(self.root, self.token)
            import shutil
            shutil.rmtree(self.root)

    def reject(self, code, function, *args):
        with self.assertRaisesRegex(isolation.IsolationError, '^' + code + '$'):
            function(*args)

    def test_private_unique_workspace(self):
        isolation.owned_workspace(self.root, self.token)
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)

    def test_wrong_token_preserves_directory(self):
        self.reject('E_OWNERSHIP', isolation.owned_workspace, self.root, 'wrong')
        self.assertTrue(self.cwd.exists())

    def test_loose_permissions_rejected(self):
        self.root.chmod(0o755)
        self.reject('E_OWNERSHIP', isolation.owned_workspace, self.root, self.token)
        self.root.chmod(0o700)

    def test_symlink_root_rejected(self):
        link = self.root / 'alias'
        link.symlink_to(self.root, target_is_directory=True)
        self.reject('E_PATH', isolation.private_directory, link)

    def test_environment_does_not_inherit(self):
        with patch.dict(os.environ, {'DATABASE_URL': 'private', 'BETTER_AUTH_SECRET': 'private',
                                     'NODE_OPTIONS': '--require=private', 'NEXT_PUBLIC_OLD': 'private'}):
            env = isolation.build_environment(self.root, 'web')
        for key in ('DATABASE_URL', 'BETTER_AUTH_SECRET', 'NODE_OPTIONS', 'NEXT_PUBLIC_OLD'):
            self.assertNotIn(key, env)
        isolation.check_effective_environment(env, [])

    def test_api_packaging_requires_no_app_configuration(self):
        env = isolation.build_environment(self.root, 'api')
        self.assertFalse(set(env) & set(isolation.PUBLIC | isolation.AUTH))
        self.assertNotIn('DATABASE_URL', env)

    def test_effective_environment_rejects_dotenv(self):
        self.reject('E_DOTENV_LOADED', isolation.check_effective_environment,
                    isolation.build_environment(self.root, 'web'), ['.env.local'])

    def test_effective_environment_rejects_public_and_jwt_drift(self):
        for key in isolation.PUBLIC | isolation.AUTH:
            env = isolation.build_environment(self.root, 'web')
            env[key] = 'incorrect'
            self.reject('E_EFFECTIVE_ENV', isolation.check_effective_environment, env, [])

    def test_effective_environment_rejects_private_or_old_tunnel_inputs(self):
        for key in ('DATABASE_URL', 'BETTER_AUTH_SECRET', 'BETTER_AUTH_SECRETS', 'AUTH_SECRET',
                    'PGHOST', 'NEXT_PUBLIC_OLD', 'UNEXPECTED'):
            env = isolation.build_environment(self.root, 'web')
            env[key] = 'https://old.trycloudflare.com' if key == 'UNEXPECTED' else 'forbidden'
            with self.assertRaises(isolation.IsolationError):
                isolation.check_effective_environment(env, [])

    def repo(self):
        repo = self.root / 'synthetic-git'
        repo.mkdir()
        self.git(repo, 'init', '-q')
        self.git(repo, 'config', 'user.name', 'Synthetic fixture')
        self.git(repo, 'config', 'user.email', 'fixture@example.com')
        (repo / 'source.txt').write_text('committed bytes\n')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'test(fixture): add synthetic source')
        return repo

    def git(self, repo, *args):
        return subprocess.check_output(['/usr/bin/git', '-C', str(repo), *args], stderr=subprocess.DEVNULL)

    def export(self, repo):
        commit = self.git(repo, 'rev-parse', 'HEAD').decode().strip()
        return isolation.export_source(repo, commit, self.root / 'export')

    def test_export_committed_bytes_without_ignored_environment(self):
        repo = self.repo()
        (repo / '.git/info/exclude').write_text('.env.local\n.next/\n')
        (repo / '.env.local').write_text('PRIVATE=not-an-input')
        (repo / '.next').mkdir()
        self.assertEqual(set(self.export(repo)['files']), {'source.txt'})
        self.assertFalse((self.root / 'export/.env.local').exists())

    def test_dirty_source_rejected(self):
        repo = self.repo()
        (repo / 'source.txt').write_text('dirty')
        self.reject('E_SOURCE_DIRTY', self.export, repo)

    def test_export_ignore_cannot_silently_omit_source(self):
        repo = self.repo()
        (repo / '.gitattributes').write_text('source.txt export-ignore\n')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'test(fixture): exclude source from archive')
        self.reject('E_SOURCE_MANIFEST', self.export, repo)

    def test_tracked_active_dotenv_rejected(self):
        repo = self.repo()
        (repo / '.env.production').write_text('PRIVATE=forbidden')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'test(fixture): add forbidden dotenv')
        self.reject('E_DOTENV', self.export, repo)

    def test_tracked_symlink_rejected(self):
        repo = self.repo()
        (repo / 'alias').symlink_to('source.txt')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'test(fixture): add forbidden symlink')
        self.reject('E_SOURCE_TYPE', self.export, repo)

    def test_cleanup_requires_preserved_evidence(self):
        evidence = self.root / 'evidence'
        evidence.mkdir(mode=0o700)
        self.reject('E_EVIDENCE', isolation.cleanup_workspace, self.root, self.token, evidence)
        self.assertTrue(self.cwd.exists())

    def test_cleanup_verifies_evidence_bytes(self):
        with tempfile.TemporaryDirectory(prefix='personai-evidence-', dir='/private/tmp') as name:
            evidence = Path(name)
            (evidence / 'receipt.json').write_text('{}')
            record = {'workspace': str(self.root), 'token': self.token,
                      'files': {'receipt.json': isolation.digest(evidence / 'receipt.json')}}
            (evidence / 'preserved.json').write_text(json.dumps(record))
            (evidence / 'receipt.json').write_text('changed')
            self.reject('E_EVIDENCE', isolation.cleanup_workspace, self.root, self.token, evidence)
            record['files']['receipt.json'] = isolation.digest(evidence / 'receipt.json')
            (evidence / 'preserved.json').write_text(json.dumps(record))
            isolation.cleanup_workspace(self.root, self.token, evidence)
            self.assertFalse(self.root.exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox required')
    def test_real_sandbox_denies_network_and_external_writes(self):
        probe = self.cwd / 'probe.py'
        probe.write_text('''import socket, pathlib
for target in [('127.0.0.1', 55433), ('1.1.1.1', 443)]:
    s=socket.socket()
    try: s.connect(target)
    except PermissionError: pass
    else: raise AssertionError('network barrier failed')
    finally: s.close()
try: pathlib.Path('/private/tmp/personai-forbidden-write').write_text('forbidden')
except PermissionError: pass
else: raise AssertionError('write barrier failed')
pathlib.Path('allowed.txt').write_text('allowed')
''')
        code = isolation.run_sandbox(self.root, self.token, [sys.executable, '-B', str(probe)],
                                     self.cwd, isolation.build_environment(self.root, 'api'),
                                     self.root / 'probe.log')
        self.assertEqual(code, 0, (self.root / 'probe.log').read_text())
        self.assertEqual((self.cwd / 'allowed.txt').read_text(), 'allowed')

    def test_sandbox_denies_original_home_reads(self):
        profile = isolation.sandbox_profile(self.root, Path('/Users/yincheng'))
        self.assertIn('(deny network*)', profile)
        self.assertIn('(deny file-write*)', profile)
        self.assertIn('(deny file-read* (subpath "/Users/yincheng"))', profile)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox required')
    def test_preload_forwards_loader_arguments_and_preserves_module_cache(self):
        import shutil
        web = Path(__file__).resolve().parents[2]
        hook = self.root / 'observer.cjs'
        shutil.copyfile(web / 'scripts/demo_next_env_observer.cjs', hook)
        receipts = self.root / 'receipts'
        receipts.mkdir(mode=0o700)
        (self.cwd / 'fixture.cjs').write_text('global.initializations = (global.initializations || 0) + 1; module.exports = {}')
        # Capture this/parent/isMain below the hook. Requiring the hook twice must
        # not install a second wrapper; ordinary modules retain cache identity.
        script = """
const assert = require('node:assert/strict');
const Module = require('node:module');
const original = Module._load;
let calls = 0;
Module._load = function(request, parent, isMain) {
  if (request === './fixture.cjs') {
    assert.equal(this, Module); assert.equal(parent, module);
    assert.equal(isMain, false); calls++;
  }
  return original.apply(this, arguments);
};
require(process.argv[1]); const wrapper = Module._load;
require(process.argv[1]); assert.equal(Module._load, wrapper);
assert.equal(require('./fixture.cjs'), require('./fixture.cjs'));
assert.equal(global.initializations, 1); assert.equal(calls, 2);
assert.equal(Module._load, wrapper);
"""
        env = isolation.build_environment(self.root, 'web')
        env['PERSONAI_BUILD_ENV_RECEIPTS'] = str(receipts)
        code = isolation.run_sandbox(self.root, self.token,
            ['/opt/homebrew/bin/node', '-e', script, str(hook)], self.cwd, env,
            self.root / 'forwarding.log')
        self.assertEqual(code, 0, (self.root / 'forwarding.log').read_text())
        self.assertEqual(list(receipts.iterdir()), [])

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox required')
    def test_actual_next_loader_observer_accepts_and_rejects_inputs(self):
        import shutil
        web = Path(__file__).resolve().parents[2]
        loader = web / 'node_modules/@next/env/dist/index.js'
        self.assertTrue(loader.is_file(), 'installed Next env loader required')
        target = self.cwd / 'node_modules/@next/env/dist'
        target.mkdir(parents=True)
        shutil.copyfile(loader, target / 'index.js')
        shutil.copyfile(loader.parents[1] / 'package.json', target.parent / 'package.json')
        hook = self.root / 'observer.cjs'
        shutil.copyfile(web / 'scripts/demo_next_env_observer.cjs', hook)
        receipts = self.root / 'env-receipts'
        receipts.mkdir(mode=0o700)
        for case in ('valid', 'dotenv', 'secret', 'jwt', 'quick-tunnel'):
            with self.subTest(case=case):
                env = isolation.build_environment(self.root, 'web')
                env['NODE_OPTIONS'] = '--require=' + str(hook)
                env['PERSONAI_BUILD_ENV_RECEIPTS'] = str(receipts)
                if case == 'dotenv':
                    (self.cwd / '.env.production').write_text('UNEXPECTED=value\n')
                if case == 'secret':
                    env['BETTER_AUTH_SECRET'] = 'synthetic-rejection-fixture-only'
                if case == 'jwt':
                    env['AUTH_AUDIENCE'] = 'incorrect'
                if case == 'quick-tunnel':
                    env['OLD_ORIGIN'] = 'https://old.trycloudflare.com'
                code = isolation.run_sandbox(self.root, self.token,
                    ['/opt/homebrew/bin/node', '-e', "require('@next/env').loadEnvConfig(process.cwd(), false)"],
                    self.cwd, env, self.root / (case + '.log'))
                self.assertEqual(code == 0, case == 'valid', (self.root / (case + '.log')).read_text())
                if case == 'dotenv':
                    (self.cwd / '.env.production').unlink()
        records = [json.loads(p.read_text()) for p in receipts.iterdir()]
        self.assertEqual(sum(r['valid'] for r in records), 1)


if __name__ == '__main__':
    unittest.main()
