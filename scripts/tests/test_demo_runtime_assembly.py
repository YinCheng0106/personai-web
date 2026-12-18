"""Synthetic, offline assembly controls. No service or PersonAI import."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
import subprocess
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_runtime_assembly as web
import demo_api_runtime_lock as api


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir='/private/tmp')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root.chmod(0o700)
        self.path = self.root / 'archive.tar'
        self.files = {
            '.next/BUILD_ID': b'fixture\n',
            '.next/required-server-files.json': json.dumps({'version': 1,
                'config': {'distDir': '.next'}, 'files': ['.next/BUILD_ID']}).encode(),
            '.next/server/main.js.nft.json': json.dumps({'version': 1,
                'files': ['../../package.json', '../../node_modules/pkg/index.js']}).encode(),
        }
        self.outputs = {n: hashlib.sha256(b).hexdigest() for n, b in self.files.items()}

    def tar(self, special=None, duplicate=False, omit=None):
        with tarfile.open(self.path, 'w') as t:
            for n, raw in self.files.items():
                if n == omit:
                    continue
                m = tarfile.TarInfo('next/' + n.removeprefix('.next/'))
                m.mode = 0o644
                m.size = len(raw)
                t.addfile(m, io.BytesIO(raw))
                if duplicate:
                    t.addfile(m, io.BytesIO(raw))
            if special:
                t.addfile(special)

    def reject(self, code, func, *args):
        with self.assertRaises(web.Invalid) as result:
            func(*args)
        self.assertEqual(result.exception.code, code)

    def test_correct_archive_and_nft(self):
        self.tar()
        self.assertEqual(web.archive_plan(self.path, self.outputs, 'fixture'), self.files)
        refs, traces = web.nft(self.files)
        self.assertEqual(traces, 1)
        self.assertEqual(refs, {'package.json', 'node_modules/pkg/index.js'})

    def test_wrong_build_id(self):
        self.tar()
        self.reject('E_BUILD_ID', web.archive_plan, self.path, self.outputs, 'wrong')

    def test_duplicate_archive(self):
        self.tar(duplicate=True)
        self.reject('E_ARCHIVE_DUPLICATE', web.archive_plan, self.path, self.outputs, 'fixture')

    def test_incomplete_manifest(self):
        self.tar(omit='.next/BUILD_ID')
        self.reject('E_OUTPUT_MANIFEST', web.archive_plan, self.path, self.outputs, 'fixture')

    def test_unrecognized_archive_file(self):
        m = tarfile.TarInfo('next/unknown');m.mode = 0o644
        self.tar(special=m)
        self.reject('E_ARCHIVE_UNEXPECTED', web.archive_plan, self.path, self.outputs, 'fixture')

    def test_archive_symlink_and_hardlink(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            with self.subTest(kind=kind):
                m = tarfile.TarInfo('next/link');m.type = kind;m.linkname = '/etc/passwd'
                self.tar(special=m)
                self.reject('E_ARCHIVE_TYPE_MODE', web.archive_plan, self.path, self.outputs, 'fixture')

    def test_absolute_and_traversal_archive(self):
        for name in ('/next/escape', 'next/../escape', 'next//escape'):
            with self.subTest(name=name):
                m = tarfile.TarInfo(name);m.mode = 0o644
                self.tar(special=m)
                self.reject('E_PATH', web.archive_plan, self.path, self.outputs, 'fixture')

    def test_invalid_archive_mode(self):
        m = tarfile.TarInfo('next/bad');m.mode = 0o4755
        self.tar(special=m)
        self.reject('E_ARCHIVE_TYPE_MODE', web.archive_plan, self.path, self.outputs, 'fixture')

    def test_archive_file_digest(self):
        self.tar()
        self.reject('E_OUTPUT_DIGEST', web.archive_plan, self.path,
                    self.outputs | {'.next/BUILD_ID': '0' * 64}, 'fixture')

    def test_nft_escape(self):
        files = self.files | {'.next/server/main.js.nft.json':
            b'{"version":1,"files":["../../../escape"]}'}
        self.reject('E_PATH', web.nft, files)

    def test_nft_missing_required_output(self):
        files = self.files.copy();del files['.next/BUILD_ID']
        self.reject('E_NFT', web.nft, files)

    def test_standalone_rejected(self):
        files = self.files | {'.next/required-server-files.json': json.dumps({'version': 1,
            'config': {'distDir': '.next', 'output': 'standalone'}, 'files': []}).encode()}
        self.reject('E_LAUNCH_CONTRACT', web.nft, files)

    def make_assembly(self):
        root = self.root / 'assembly';web.mkdir(root)
        web.put(root, 'public/logo.png', b'public')
        web.put(root, 'src/lib/auth.ts', b'fixture source')
        return root, web.inventory(root)

    def test_correct_inventory(self):
        root, expected = self.make_assembly()
        self.assertEqual(web.check_files(root, expected, set(expected)), expected)

    def test_modified_source_supplement(self):
        root, expected = self.make_assembly()
        (root / 'src/lib/auth.ts').write_bytes(b'changed')
        self.reject('E_ASSEMBLY_FILES', web.check_files, root, expected, set())

    def test_corrupted_public(self):
        root, expected = self.make_assembly()
        (root / 'public/logo.png').write_bytes(b'corrupt')
        self.reject('E_ASSEMBLY_FILES', web.check_files, root, expected, set())

    def test_missing_public(self):
        root, expected = self.make_assembly()
        (root / 'public/logo.png').unlink()
        self.reject('E_ASSEMBLY_FILES', web.check_files, root, expected, set())

    def test_nft_coverage_gap(self):
        root, expected = self.make_assembly()
        self.reject('E_NFT_COVERAGE', web.check_files, root, expected, {'missing.js'})

    def test_unexpected_runtime_file(self):
        root, expected = self.make_assembly()
        web.put(root, 'unexpected', b'extra')
        self.reject('E_ASSEMBLY_FILES', web.check_files, root, expected, set())

    def test_symlink_and_hardlink_runtime_files(self):
        for symlink in (True, False):
            with self.subTest(symlink=symlink):
                root = self.root / ('symbolic' if symlink else 'hard');web.mkdir(root)
                p = root / 'payload';web.put(root, 'payload', b'data')
                (root / 'link').symlink_to(p) if symlink else os.link(p, root / 'link')
                self.reject('E_FILE_TYPE' if symlink else 'E_FILE_TYPE_MODE', web.inventory, root)

    def test_secret_filename(self):
        root = self.root / 'secret';web.mkdir(root);web.put(root, '.env', b'never emit')
        self.reject('E_SECRET_FILE', web.inventory, root)

    def test_secret_content(self):
        root = self.root / 'secret';web.mkdir(root)
        web.put(root, 'config.json', b'{"url":"postgres://user:synthetic-secret@localhost/db"}')
        self.reject('E_SECRET_CONTENT', web.inventory, root)

    def test_dependency_alias(self):
        rows = {'node_modules/pkg/bin.js': 'a' * 64,
                'node_modules/.bin/pkg': {'link': '../pkg/bin.js'}}
        self.assertEqual(web.dependency_files(rows)['node_modules/.bin/pkg'], 'a' * 64)

    def test_dependency_alias_escape(self):
        self.reject('E_PATH', web.dependency_files,
                    {'node_modules/.bin/pkg': {'link': '../../../escape'}})

    def test_unapproved_alias_target(self):
        self.reject('E_DEPENDENCY_LINK', web.dependency_files,
                    {'node_modules/.bin/pkg': {'link': '../pkg/bin.js'}})

    def test_owned_temporary_alias_materialization(self):
        with patch.object(web, 'ROOT', self.root):
            install = self.root / 'tmp/run/install';web.mkdir(install)
            web.put(install, 'node_modules/pkg/bin.js', b'payload')
            web.mkdir(install / 'node_modules/.bin')
            link = install / 'node_modules/.bin/pkg';link.symlink_to('../pkg/bin.js')
            deps = {'node_modules/pkg/bin.js': hashlib.sha256(b'payload').hexdigest(),
                'node_modules/.bin/pkg': {'link': '../pkg/bin.js'}}
            self.assertEqual(web.materialize_temporary_aliases(install, deps), ['node_modules/.bin/pkg'])
            self.assertFalse(link.is_symlink())
            self.assertEqual(link.read_bytes(), b'payload')

    def test_temporary_alias_rejects_unowned_scope(self):
        self.reject('E_PATH', web.materialize_temporary_aliases, self.root, {})

    def observed(self):
        return {'os': 'darwin', 'arch': 'arm64', 'node': 'v26.12.1', 'bun': '1.4.4',
                'next': '16.1.7', 'sharp': '0.34.5', 'vips': '8.17.3', 'swc': '16.1.7',
                'swc_target': 'aarch64-apple-darwin', 'sharp_png': True}

    def test_wrong_target_architecture(self):
        self.reject('E_TARGET', web.target, self.observed() | {'arch': 'x64'})

    def test_native_dependency_mismatch(self):
        for key, value in [('sharp', '0.0.0'), ('vips', '0.0'), ('swc', '0.0.0'),
                           ('swc_target', 'x86_64-apple-darwin'), ('sharp_png', False)]:
            with self.subTest(key=key):
                self.reject('E_NATIVE_IDENTITY', web.target, self.observed() | {key: value})

    def test_manifest_tampering_and_self_authorization(self):
        args = ({'public/logo.png': 'a' * 64}, self.observed(), {'public/logo.png'}, 1, {})
        doc = web.manifest(*args)
        web.verify_manifest(doc, *args)
        doc['inventory']['public/logo.png'] = 'b' * 64
        body = {k: v for k, v in doc.items() if k not in ('assembly_id', 'assembly_digest')}
        doc['assembly_digest'] = web.identity(body)
        doc['assembly_id'] = 'web-demo-local-' + doc['assembly_digest'][:24]
        self.reject('E_MANIFEST', web.verify_manifest, doc,
            {'public/logo.png': 'a' * 64}, *args[1:])

    def test_wrong_admission_reference(self):
        p = self.root
        web.save(p, 'local-candidate.v4.json', {'secret': 'synthetic-sensitive-value'})
        web.save(p, 'local-approval.v4.json', {})
        self.reject('E_ADMISSION_REFERENCE', web.preflight, p, p, p, p, p)

    def test_cli_failure_exit_and_redaction(self):
        out = io.StringIO()
        with patch('sys.stderr', out):
            code = web.main(['assemble', '--web-repo', str(self.root), '--api-repo', str(self.root),
                '--evidence', str(self.root), '--api-evidence', str(self.root),
                '--public-evidence', str(self.root), '--run-id', '../synthetic-secret'])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), 'FAIL E_RUN_ID\n')

    def test_real_cli_failure_exit_and_redaction(self):
        p = subprocess.run([sys.executable, '-B', str(Path(web.__file__)), 'verify',
            '--web-repo', str(self.root), '--api-repo', str(self.root),
            '--evidence', str(self.root), '--api-evidence', str(self.root),
            '--public-evidence', str(self.root), '--run-id', '../synthetic-sensitive-value'],
            capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, '')
        self.assertEqual(p.stderr, 'FAIL E_RUN_ID\n')


class LockTests(unittest.TestCase):
    def lock(self):
        env = api.default_environment() | {'python_version': '3.12', 'python_full_version': '3.12.13',
            'platform_machine': 'arm64', 'sys_platform': 'darwin', 'platform_system': 'Darwin'}
        def node(name, requirements):
            return {'name': name, 'version': '1.0', 'requires_python': '>=3.11',
                'requires_dist': requirements, 'wheel': {'filename': name.replace('-', '_') + '-1.0-py3-none-any.whl',
                'sha256': 'a' * 64, 'tags': ['py3-none-any']}}
        nodes = [node('personai-api', ['child[feature]>=1']), node('child', ['leaf==1.0; extra == "feature"']),
                 node('leaf', [])]
        _, edges = api.closure({n['name']: n for n in nodes}, 'personai-api', env)
        return {'schema_version': 1, 'target': {'version': '3.12.13', 'machine': 'arm64', 'system': 'Darwin'},
                'marker_environment': env, 'packages': nodes, 'relationships': edges}

    def reject(self, code, func, *args):
        with self.assertRaises(web.Invalid) as result:
            func(*args)
        self.assertEqual(result.exception.code, code)

    def test_complete_lock_and_extras_closure(self):
        self.assertTrue(api.validate_lock(self.lock(), ['py3-none-any']))

    def test_unpinned_transitive(self):
        lock = self.lock();lock['packages'][1]['version'] = '*'
        self.reject('E_UNPINNED', api.validate_lock, lock, ['py3-none-any'])

    def test_missing_transitive(self):
        lock = self.lock();lock['packages'].pop()
        self.reject('E_METADATA_MISSING', api.validate_lock, lock, ['py3-none-any'])

    def test_dependency_relation_tamper(self):
        lock = self.lock();lock['relationships'].pop()
        self.reject('E_UNPINNED', api.validate_lock, lock, ['py3-none-any'])

    def test_wrong_wheel_tag(self):
        self.reject('E_WHEEL_TAG', api.validate_lock, self.lock(), ['cp312-cp312-macosx_11_0_arm64'])

    def test_incomplete_wheelhouse(self):
        with tempfile.TemporaryDirectory(dir='/private/tmp') as root:
            self.reject('E_WHEELHOUSE_INCOMPLETE', api.verify_wheelhouse,
                        self.lock(), Path(root), ['py3-none-any'])

    def test_wrong_wheel_hash(self):
        with tempfile.TemporaryDirectory(dir='/private/tmp') as root:
            p = Path(root);n = self.lock()['packages'][0]
            (p / n['wheel']['filename']).write_bytes(b'corrupt')
            self.reject('E_WHEEL_HASH', api.verify_wheelhouse, self.lock(), p, ['py3-none-any'])

    def test_sdist_and_native_compilation_rejected(self):
        lock = self.lock();lock['packages'][0]['wheel']['filename'] = 'personai-api-1.0.tar.gz'
        with self.assertRaises(ValueError):
            api.validate_lock(lock, ['py3-none-any'])


if __name__ == '__main__':
    unittest.main()
