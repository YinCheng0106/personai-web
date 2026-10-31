"""Synthetic offline v4 explicit-profile acceptance/rejection tests; no application services."""
import base64
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import demo_release_admission_v4 as admission
import demo_build_profile as profiles
import demo_build_isolation as isolation
import demo_provenance as v1


class AdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools_temp = tempfile.TemporaryDirectory(dir='/private/tmp')
        cls.tools = Path(cls.tools_temp.name)
        (cls.tools / 'scripts').mkdir()
        for p in SCRIPTS.iterdir():
            if p.suffix in ('.py', '.json', '.cjs'):
                shutil.copyfile(p, cls.tools / 'scripts' / p.name)
        (cls.tools / 'config').mkdir()
        shutil.copyfile(profiles.CONFIG, cls.tools / 'config' / profiles.CONFIG.name)
        cls.tool_revision = cls.commit(cls.tools)

    @classmethod
    def tearDownClass(cls):
        cls.tools_temp.cleanup()

    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.DEVNULL)

    @classmethod
    def commit(cls, repo):
        cls.git(repo, 'init', '-q')
        cls.git(repo, 'add', '.')
        cls.git(repo, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.com',
                'commit', '-qm', 'test(fixture): add synthetic inputs')
        return cls.git(repo, 'rev-parse', 'HEAD').decode().strip()

    def save(self, path, data):
        path.write_text(json.dumps(data, indent=None if path.suffix == '.jsonl' else 2) + '\n')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir='/private/tmp')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.roots = {}; self.repos = {}; self.sources = {}; self.builds = {}
        for role in ('web', 'api'):
            root = self.root / role; root.mkdir(); self.roots[role] = root
            repo = self.root / (role + '-repo'); repo.mkdir(); self.repos[role] = repo
            name = 'app.js' if role == 'web' else 'src/personai_api/__about__.py'
            p = repo / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text('synthetic source\n')
            if role == 'web': (repo / 'bun.lock').write_text('synthetic lock\n')
            self.sources[role] = self.commit(repo)
            self.save(root / 'source.json', {'commit': self.sources[role], 'dirty': False,
                      'files': {str(f.relative_to(repo)): hashlib.sha256(f.read_bytes()).hexdigest() for f in repo.rglob('*') if f.is_file() and '.git' not in f.parts}})
            self.save(root / 'dependencies.json', {'fixture': '1.0'})
            self.builds[role] = {'receipt_format': 'web-2c1' if role == 'web' else 'api-2b1r',
                'command_id': 'web-webpack' if role == 'web' else 'api-wheel',
                'receipt': 'receipt.json', 'receipt_sha256': '', 'source_manifest': 'source.json',
                'source_manifest_sha256': admission.sha(root / 'source.json'),
                'artifact': 'web.tar.gz' if role == 'web' else 'api.whl', 'artifact_sha256': '',
                'supporting_evidence': [{'file': 'dependencies.json', 'sha256': admission.sha(root / 'dependencies.json')}]}
        web = self.roots['web']; api = self.roots['api']
        self.output = {'next/BUILD_ID': b'fixture-build\n', 'next/required-server-files.json': b'{}',
                       'next/server/main.js': b'server', 'next/static/main.js': b'static'}
        self.tar()
        self.save(web / 'outputs.json', {'.next/' + n.removeprefix('next/'): hashlib.sha256(raw).hexdigest()
                                        for n, raw in self.output.items()})
        self.builds['web'].update(next_build_id='fixture-build', output_manifest='outputs.json',
                                 output_manifest_sha256=admission.sha(web / 'outputs.json'))
        self.save(web / 'next-env.fixture.jsonl', {'valid': True, 'profile': 'demo-local', 'dotenvFilesLoaded': 0,
            'privateInputsAbsent': True, 'nodeEnv': 'production', 'publicAndAuth': profiles.contract('demo-local')['public_config'] | profiles.contract('demo-local')['server_contract']})
        self.builds['web']['supporting_evidence'].append({'file': 'next-env.fixture.jsonl',
                        'sha256': admission.sha(web / 'next-env.fixture.jsonl')})
        self.wheel()
        self.builds['api']['package_version'] = '0.0.1'
        self.receipts = {
            'web': {'command': admission.COMMANDS['web-webpack'], 'source_commit': self.sources['web'],
                'exit_code': 0, 'source_clean_before': True, 'source_clean_after': True,
                'original_tracked_bytes_and_metadata_unchanged': True, 'exported_tracked_changes_after': [],
                'admissible': True, 'collector_status': 'complete', 'install_exit_code': 0, 'fresh_next': True,
                'network': 'DENIED for entire process tree; no localhost exception', 'security_bypasses': 'NONE',
                'all_env_observations_valid': True, 'environment_observation_count': 1,
                'runtime_verification': 'NOT VERIFIED', 'e2e_verification': 'NOT VERIFIED',
                'profile': 'demo-local', 'tooling_revision': self.tool_revision,
                'environment': profiles.check_effective_environment('demo-local', profiles.contract('demo-local')['public_config'] | profiles.contract('demo-local')['server_contract'], []),
                'build_id': 'fixture-build', 'output_digest_manifest_sha256': admission.sha(web / 'outputs.json')[7:]},
            'api': {'command': admission.COMMANDS['api-wheel'], 'source': self.sources['api'], 'exit_code': 0,
                'source_clean': True, 'network': 'DENIED', 'database': 'ABSENT; not provisioned',
                'environment': isolation.build_environment(Path('/private/tmp/separate-api-invocation'), 'api')},
        }
        self.candidate = {'schema_version': 4, 'profile': 'demo-local', **{k: v for k, v in profiles.contract('demo-local').items() if k != 'public_config'}, 'tooling_revision': self.tool_revision, 'sources': self.sources,
            'public_config': profiles.contract('demo-local')['public_config'], 'public_config_fingerprint': v1.fingerprint(profiles.contract('demo-local')['public_config']),
            'gate': 'COMPLETE', 'trust_boundary': admission.LIMITATION, 'runtime_verification': 'NOT VERIFIED',
            'end_to_end_verification': 'NOT VERIFIED', 'builds': self.builds}
        self.approval = {'schema_version': 4, 'profile': 'demo-local', **{k: v for k, v in profiles.contract('demo-local').items() if k != 'public_config'}, 'tooling_revision': self.tool_revision, 'sources': copy.deepcopy(self.sources),
            'public_config': profiles.contract('demo-local')['public_config'], 'approved_commands': ['web-webpack', 'api-wheel'], 'candidate_sha256': ''}
        self.cp = self.root / 'candidate.json'; self.ap = self.root / 'approval.json'
        self.supporting_fixtures()
        self.refresh_receipts()

    def supporting_fixtures(self):
        web = self.roots['web']; api = self.roots['api']
        self.save(web / 'web.dependencies.files.json', {'fixture': 'a'*64})
        self.save(web / 'web.dependencies.receipt.json', {'file_entries': 1, 'inventory_sha256': admission.sha(web / 'web.dependencies.files.json')[7:]})
        lock = hashlib.sha256((self.repos['web'] / 'bun.lock').read_bytes()).hexdigest()
        self.save(web / 'install.receipt.json', {'command': admission.INSTALL, 'exit_code': 0, 'network': 'DENIED', 'bun_lock_before': lock, 'bun_lock_after': lock})
        (web / 'sandbox.sb').write_text('synthetic policy')
        (web / 'web-build.log').write_text('synthetic build')
        self.save(api / 'api.builder-files.json', {'fixture': 'b'*64})
        self.save(api / 'toolchain.json', {'builder_files_sha256': admission.sha(api / 'api.builder-files.json')[7:]})
        self.save(api / 'api.dependencies.json', {'installed_builder_environment': {'hatchling': '1.29.0'}})
        (api / 'api-build.log').write_text('synthetic wheel build')
        for role, names in [('web', ['web.dependencies.files.json', 'web.dependencies.receipt.json', 'install.receipt.json', 'sandbox.sb', 'web-build.log']), ('api', ['api.builder-files.json', 'toolchain.json', 'api.dependencies.json', 'api-build.log'])]:
            self.builds[role]['supporting_evidence'] += [{'file': n, 'sha256': admission.sha(self.roots[role] / n)} for n in names]

    def tar(self):
        with tarfile.open(self.roots['web'] / 'web.tar.gz', 'w:gz') as archive:
            for name, raw in self.output.items():
                info = tarfile.TarInfo(name); info.size = len(raw); archive.addfile(info, io.BytesIO(raw))

    def wheel(self, source=b'synthetic source\n', bad_record=False):
        prefix = 'personai_api-0.0.1.dist-info/'
        files = {'personai_api/__about__.py': source, prefix + 'METADATA': b'Name: personai-api\nVersion: 0.0.1\n',
                 prefix + 'WHEEL': b'Wheel-Version: 1.0\n'}
        out = io.StringIO(); writer = csv.writer(out)
        for name, raw in files.items():
            h = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip('=')
            writer.writerow([name, 'sha256=' + ('invalid' if bad_record else h), str(len(raw))])
        writer.writerow([prefix + 'RECORD', '', '']); files[prefix + 'RECORD'] = out.getvalue().encode()
        with zipfile.ZipFile(self.roots['api'] / 'api.whl', 'w') as archive:
            for name, raw in files.items(): archive.writestr(name, raw)

    def refresh_receipts(self):
        for role in ('web', 'api'):
            build = self.builds[role]; root = self.roots[role]
            build['artifact_sha256'] = admission.sha(root / build['artifact'])
            self.receipts[role]['artifact'] = build['artifact']
            self.receipts[role]['artifact_sha256' if role == 'web' else 'sha256'] = build['artifact_sha256'][7:]
            self.save(root / 'receipt.json', self.receipts[role])
            build['receipt_sha256'] = admission.sha(root / 'receipt.json')
        self.write_candidate()

    def write_candidate(self):
        self.save(self.cp, self.candidate)
        self.approval['candidate_sha256'] = admission.sha(self.cp)
        self.save(self.ap, self.approval)

    def verify(self):
        return admission.verify(self.cp, self.ap, self.roots, self.repos, 'demo-local', self.tools)

    def reject(self, code=None):
        with self.assertRaises(v1.Invalid) as result: self.verify()
        if code: self.assertEqual(result.exception.code, code)

    def test_correct_pair_and_independent_invocations(self):
        self.assertIn('COMBINED ADMISSION PASS (build only)', self.verify())
        self.assertNotEqual(self.receipts['api']['environment']['HOME'], self.roots['web'])

    def test_default_command_needs_explicit_approval(self):
        self.receipts['web']['command'] = admission.COMMANDS['web-next']; self.builds['web']['command_id'] = 'web-next'
        self.refresh_receipts(); self.reject('E_BUILD_COMMAND')
        self.approval['approved_commands'].append('web-next'); self.write_candidate(); self.verify()

    def test_webpack_requires_explicit_approval(self):
        self.approval['approved_commands'] = ['web-next', 'api-wheel']; self.write_candidate(); self.reject('E_BUILD_COMMAND')

    def test_unexpected_commands(self):
        for argv in (['next', 'build', '--webpack'], admission.COMMANDS['web-webpack'] + ['--no-lint'],
                     ['sh', '-c', 'next build --webpack'], admission.COMMANDS['api-wheel']):
            with self.subTest(argv=argv):
                self.receipts['web']['command'] = argv; self.refresh_receipts(); self.reject('E_BUILD_COMMAND')

    def test_wrong_build_id_in_archive(self):
        self.output['next/BUILD_ID'] = b'other-build'; self.tar(); self.refresh_receipts(); self.reject('E_BUILD_ID')

    def test_wrong_build_id_in_candidate(self):
        self.builds['web']['next_build_id'] = 'other-build'; self.write_candidate(); self.reject('E_BUILD_ID')

    def test_artifact_digest_mismatch(self):
        with (self.roots['web'] / 'web.tar.gz').open('ab') as f: f.write(b'tampered')
        self.reject('E_ARTIFACT_DIGEST')

    def test_swapped_sources(self):
        self.candidate['sources'] = {'web': self.sources['api'], 'api': self.sources['web']}
        self.write_candidate(); self.reject('E_SOURCE_CHANGED')

    def test_reapproved_wrong_source_cannot_relabel_receipt(self):
        self.candidate['sources'] = {'web': self.sources['api'], 'api': self.sources['web']}
        self.approval['sources'] = self.candidate['sources']; self.write_candidate(); self.reject('E_SOURCE_CHANGED')

    def test_missing_artifact(self):
        (self.roots['api'] / 'api.whl').unlink(); self.reject('E_ARTIFACT_MISSING')

    def test_partial_candidate(self):
        self.candidate['gate'] = 'PARTIAL'; self.write_candidate(); self.reject('E_PARTIAL_CANDIDATE')

    def test_missing_role(self):
        del self.candidate['builds']['api']; self.write_candidate(); self.reject('E_FIELDS')

    def test_changed_public_configuration(self):
        self.candidate['public_config'] = profiles.contract('demo-local')['public_config'] | {'NEXT_PUBLIC_API_BASE': 'https://different.example.com'}
        self.write_candidate(); self.reject('E_CONFIG_APPROVAL')

    def test_changed_fingerprint(self):
        self.candidate['public_config_fingerprint'] = 'sha256:' + 'a'*64; self.write_candidate(); self.reject('E_CONFIG_FINGERPRINT')

    def test_unsupported_schema(self):
        for version in (1, 2, 3, 5):
            self.candidate['schema_version'] = version; self.write_candidate(); self.reject('E_SCHEMA_VERSION')

    def test_tampered_receipt(self):
        (self.roots['web'] / 'receipt.json').write_text('{}'); self.reject('E_EVIDENCE_DIGEST')

    def test_missing_receipt(self):
        (self.roots['api'] / 'receipt.json').unlink(); self.reject('E_ARTIFACT_MISSING')

    def test_substituted_receipt(self):
        shutil.copyfile(self.roots['api'] / 'receipt.json', self.roots['web'] / 'receipt.json')
        self.reject('E_EVIDENCE_DIGEST')

    def test_reapproved_substituted_receipt_still_rejected(self):
        shutil.copyfile(self.roots['api'] / 'receipt.json', self.roots['web'] / 'receipt.json')
        self.builds['web']['receipt_sha256'] = admission.sha(self.roots['web'] / 'receipt.json')
        self.write_candidate(); self.reject('E_BUILD_COMMAND')

    def test_stale_candidate_approval(self):
        self.candidate['tooling_revision'] = 'a'*40; self.save(self.cp, self.candidate); self.reject('E_CANDIDATE_DIGEST')

    def test_stale_receipt_after_source_approval_changes(self):
        repo = self.repos['web']; (repo / 'app.js').write_text('new source revision\n')
        revision = self.commit(repo)
        self.candidate['sources'] = self.sources | {'web': revision}
        self.approval['sources'] = self.candidate['sources']
        self.write_candidate(); self.reject('E_SOURCE_CHANGED')

    def test_missing_supporting_evidence_and_duplicate_references(self):
        original = copy.deepcopy(self.builds['web']['supporting_evidence'])
        self.builds['web']['supporting_evidence'] = [original[1]]
        self.write_candidate(); self.reject('E_EVIDENCE_MISSING')
        self.builds['web']['supporting_evidence'] = original + [original[0]]
        self.write_candidate(); self.reject('E_EVIDENCE_DUPLICATE')

    def test_tampered_tooling_revision(self):
        self.candidate['tooling_revision'] = self.sources['web']
        self.approval['tooling_revision'] = self.sources['web']
        self.write_candidate(); self.reject('E_SOURCE_GIT')

    def test_source_manifest_tamper_even_when_reapproved(self):
        path = self.roots['web'] / 'source.json'; data = json.loads(path.read_text()); data['files']['app.js'] = '0'*64
        self.save(path, data); self.builds['web']['source_manifest_sha256'] = admission.sha(path)
        self.write_candidate(); self.reject('E_SOURCE_MANIFEST')

    def test_api_source_artifact_mismatch(self):
        self.wheel(source=b'substituted source'); self.refresh_receipts(); self.reject('E_SOURCE_ARTIFACT')

    def test_bad_wheel_record(self):
        self.wheel(bad_record=True); self.refresh_receipts(); self.reject('E_WHEEL_RECORD')

    def test_tampered_output_manifest(self):
        self.save(self.roots['web'] / 'outputs.json', {}); self.reject('E_EVIDENCE_DIGEST')

    def test_invalid_env_summary_and_actual_observations(self):
        self.receipts['web']['all_env_observations_valid'] = False; self.refresh_receipts(); self.reject('E_BUILD_RECEIPT')
        self.receipts['web']['all_env_observations_valid'] = True
        path = self.roots['web'] / 'next-env.fixture.jsonl'; data = json.loads(path.read_text()); data['valid'] = False
        self.save(path, data); self.builds['web']['supporting_evidence'][1]['sha256'] = admission.sha(path)
        self.refresh_receipts(); self.reject('E_EFFECTIVE_ENV')

    def test_no_runtime_attestation_upgrade(self):
        self.candidate['runtime_verification'] = 'PASS'; self.write_candidate(); self.reject()

    def cli(self, candidate=None):
        command = [sys.executable, '-B', str(self.tools / 'scripts/demo_release_admission_v4.py'),
                   '--profile', 'demo-local', '--candidate', str(candidate or self.cp), '--approval', str(self.ap)]
        for role in ('web', 'api'):
            command += ['--' + role + '-evidence-root', str(self.roots[role]), '--' + role + '-repo', str(self.repos[role])]
        return subprocess.run(command, capture_output=True, text=True, timeout=20)

    def test_cli_success_and_rejection_exit(self):
        result = self.cli(); self.assertEqual(result.returncode, 0, result.stderr)
        (self.roots['api'] / 'api.whl').unlink(); result = self.cli()
        self.assertEqual(result.returncode, 1); self.assertEqual(result.stderr, 'FAIL E_ARTIFACT_MISSING\n')
        self.assertNotIn('PASS', result.stdout)

    def test_secret_redaction_all_output_boundaries(self):
        secret = 'SYNTHETIC_SECRET_DO_NOT_PRINT'
        self.receipts['web']['command'] = [secret]; self.refresh_receipts()
        result = self.cli(); self.assertEqual(result.returncode, 1)
        self.assertNotIn(secret, result.stdout + result.stderr)
        result = self.cli(self.root / secret); self.assertEqual(result.returncode, 1)
        self.assertNotIn(secret, result.stdout + result.stderr)
        result = subprocess.run([sys.executable, str(self.tools / 'scripts/demo_release_admission_v4.py'), '--' + secret],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0); self.assertNotIn(secret, result.stdout + result.stderr)


    def test_correct_explicit_public_profile(self):
        selected = profiles.contract('demo-public')
        for data in (self.candidate, self.approval):
            data['profile'] = 'demo-public'
            data.update(selected)
        self.candidate['public_config_fingerprint'] = v1.fingerprint(selected['public_config'])
        self.receipts['web']['profile'] = 'demo-public'
        self.receipts['web']['environment'] = profiles.check_effective_environment(
            'demo-public', selected['public_config'] | selected['server_contract'], [])
        path = self.roots['web'] / 'next-env.fixture.jsonl'
        data = json.loads(path.read_text())
        data.update(profile='demo-public', publicAndAuth=selected['public_config'] | selected['server_contract'])
        self.save(path, data)
        self.builds['web']['supporting_evidence'][1]['sha256'] = admission.sha(path)
        self.refresh_receipts()
        self.assertIn('COMBINED ADMISSION PASS (build only)', admission.verify(
            self.cp, self.ap, self.roots, self.repos, 'demo-public', self.tools))

    def test_public_candidate_as_local_and_local_as_public(self):
        self.candidate['profile'] = 'demo-public'
        self.approval['profile'] = 'demo-public'
        self.write_candidate(); self.reject('E_PROFILE')
        self.candidate['profile'] = self.approval['profile'] = 'demo-local'
        self.write_candidate()
        with self.assertRaises(v1.Invalid) as result:
            admission.verify(self.cp, self.ap, self.roots, self.repos, 'demo-public', self.tools)
        self.assertEqual(result.exception.code, 'E_PROFILE')

    def test_wrong_origin_port_scheme_and_http_ws_pair(self):
        original = self.candidate['public_config']
        for key, value in (
            ('NEXT_PUBLIC_BETTER_AUTH_URL', 'http://127.0.0.1:3000'),
            ('NEXT_PUBLIC_API_BASE', 'http://localhost:8100'),
            ('NEXT_PUBLIC_API_BASE', 'https://127.0.0.1:8100'),
            ('NEXT_PUBLIC_WS_BASE', 'wss://127.0.0.1:8100'),
            ('NEXT_PUBLIC_WS_BASE', 'ws://127.0.0.1:8101'),
            ('NEXT_PUBLIC_API_BASE', 'https://stale.trycloudflare.com')):
            with self.subTest(key=key, value=value):
                self.candidate['public_config'] = original | {key: value}
                self.approval['public_config'] = self.candidate['public_config']
                self.candidate['public_config_fingerprint'] = v1.fingerprint(self.candidate['public_config'])
                self.write_candidate(); self.reject('E_CONFIG_APPROVAL')

    def test_public_fingerprint_cannot_admit_local(self):
        self.candidate['public_config_fingerprint'] = v1.fingerprint(isolation.PUBLIC)
        self.write_candidate(); self.reject('E_CONFIG_FINGERPRINT')

    def test_wrong_jwt_issuer_contract(self):
        self.candidate['server_contract'] = self.candidate['server_contract'] | {'AUTH_ISSUER': 'https://demo.yincheng.app'}
        self.approval['server_contract'] = self.candidate['server_contract']
        self.write_candidate(); self.reject('E_PROFILE_CONTRACT')

    def test_wrong_actual_jwt_issuer(self):
        self.receipts['web']['environment']['auth']['AUTH_ISSUER'] = 'http://127.0.0.1:3000'
        self.refresh_receipts(); self.reject('E_EFFECTIVE_ENV')

    def test_wrong_observation_profile(self):
        path = self.roots['web'] / 'next-env.fixture.jsonl'
        data = json.loads(path.read_text()); data['profile'] = 'demo-public'
        self.save(path, data)
        self.builds['web']['supporting_evidence'][1]['sha256'] = admission.sha(path)
        self.write_candidate(); self.reject('E_EFFECTIVE_ENV')

    def test_unknown_profile(self):
        with self.assertRaises(v1.Invalid) as result:
            admission.verify(self.cp, self.ap, self.roots, self.repos, 'unknown', self.tools)
        self.assertEqual(result.exception.code, 'E_PROFILE')

    def test_missing_approval(self):
        self.ap.unlink()
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertEqual(result.stderr, 'FAIL E_FILE\n')

    def test_cli_requires_explicit_profile(self):
        result = subprocess.run([sys.executable, '-B', str(self.tools / 'scripts/demo_release_admission_v4.py')], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('PASS', result.stdout)

    def test_wrong_receipt_tooling(self):
        self.receipts['web']['tooling_revision'] = 'a' * 40
        self.refresh_receipts(); self.reject('E_PROFILE')

    def test_local_cannot_reuse_public_build_id(self):
        self.builds['web']['next_build_id'] = self.receipts['web']['build_id'] = 'Ep8oiZ87kpf2OwMzBaHxL'
        self.refresh_receipts(); self.reject('E_LOCAL_CANDIDATE')


if __name__ == '__main__':
    unittest.main()
