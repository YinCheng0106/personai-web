#!/usr/bin/env python3
"""Fresh, offline v4 Web build collector. Never assemble or start a runtime.

Run only from clean committed primary source. Evidence stays private and separate.
"""
from __future__ import annotations
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import demo_build_isolation as iso
import demo_build_profile as profiles
import demo_provenance as v1
import demo_release_admission as v3


def snapshot(path):
    if not path.exists() and not path.is_symlink():
        return {'absent': True}
    metadata = path.lstat()
    row = {k: getattr(metadata, k) for k in
           ('st_mode', 'st_uid', 'st_gid', 'st_size', 'st_mtime_ns', 'st_ctime_ns')}
    if path.is_symlink():
        row['link'] = os.readlink(path)
    elif path.is_file():
        row['sha256'] = iso.digest(path)
    return row


def collect(repo, commit, tooling, profile, evidence):
    repo = repo.resolve()
    iso.private_directory(evidence)
    iso.require(not any(evidence.iterdir()), 'E_EVIDENCE_NOT_EMPTY')
    iso.require(evidence != repo and repo not in evidence.parents, 'E_EVIDENCE')
    # Loaded collector and profile must match separately selected tooling revision.
    import demo_release_admission_v4 as v4
    for name in v4.TOOL_FILES:
        iso.require((Path(__file__).parent / name).read_bytes() == iso.git(
            repo, 'show', tooling + ':scripts/' + name), 'E_TOOLING_REVISION')
    iso.require(profiles.CONFIG.read_bytes() == iso.git(repo, 'show',
                tooling + ':config/demo-build-profiles.v4.json'), 'E_TOOLING_REVISION')
    selected = profiles.contract(profile)
    tracked = iso.git(repo, 'ls-files', '-z').decode().strip('\0').split('\0')
    protected = set(tracked) | {'next-env.d.ts', 'tsconfig.json', '.next'}
    protected.update(str(p.relative_to(repo)) for p in (repo / '.next').rglob('*'))
    before = {n: snapshot(repo / n) for n in sorted(protected)}

    def save(name, data):
        path = evidence / name
        path.write_text(json.dumps(data, indent=2) + '\n')
        path.chmod(0o600)

    def copy(path, name=None):
        dest = evidence / (name or path.name)
        shutil.copyfile(path, dest)
        dest.chmod(0o600)

    root, token = iso.create_workspace()
    save('workspace.private.json', {'root': str(root), 'token': token})
    save('original.before.private.json', before)
    source = root / 'source'
    receipt = {'source_commit': commit, 'tooling_revision': tooling, 'profile': profile,
        'command': v3.COMMANDS['web-webpack'], 'exit_code': None, 'admissible': False,
        'collector_status': 'incomplete', 'runtime_verification': 'NOT VERIFIED',
        'e2e_verification': 'NOT VERIFIED', 'security_bypasses': 'NONE',
        'network': 'DENIED for entire process tree; no localhost exception'}
    save('web.receipt.json', receipt)
    try:
        manifest = iso.export_source(repo, commit, source)
        save('web.source.json', manifest)
        # The source-exported observer/config must match loaded tooling exactly.
        for name in ('scripts/demo_next_env_observer_v4.cjs', 'config/demo-build-profiles.v4.json'):
            iso.require((source / name).read_bytes() == iso.git(repo, 'show', tooling + ':' + name),
                        'E_TOOLING_REVISION')
        env = profiles.build_environment(root, profile)
        receipt['environment'] = profiles.check_effective_environment(profile, env, [])
        receipt['source_clean_before'] = True
        receipt['fresh_next'] = not (source / '.next').exists()
        iso.require(receipt['fresh_next'], 'E_PREVIOUS_OUTPUT')
        install_code = iso.run_sandbox(root, token, v3.INSTALL, source, env, root / 'install.log')
        copy(root / 'install.log', 'web-install.log')
        save('install.receipt.json', {'command': v3.INSTALL, 'exit_code': install_code,
            'network': 'DENIED', 'bun_lock_before': manifest['files']['bun.lock'],
            'bun_lock_after': iso.digest(source / 'bun.lock')})
        receipt['install_exit_code'] = install_code
        iso.require(install_code == 0 and iso.digest(source / 'bun.lock')
                    == manifest['files']['bun.lock'], 'E_INSTALL')
        inventory = {}
        for path in sorted((source / 'node_modules').rglob('*')):
            if path.is_symlink():
                iso.require(source / 'node_modules' in path.resolve().parents, 'E_DEPENDENCY_LINK')
                inventory[str(path.relative_to(source))] = {'link': os.readlink(path)}
            elif path.is_file():
                inventory[str(path.relative_to(source))] = iso.digest(path)
        save('web.dependencies.files.json', inventory)
        save('web.dependencies.receipt.json', {'file_entries': len(inventory),
            'inventory_sha256': iso.digest(evidence / 'web.dependencies.files.json'),
            'node': subprocess.check_output(['/opt/homebrew/bin/node', '--version'], env=env).decode().strip(),
            'bun': subprocess.check_output(['/Users/yincheng/.bun/bin/bun', '--version'], env=env).decode().strip(),
            'packages': {n: json.loads((source / 'node_modules' / n / 'package.json').read_text())['version']
                for n in ('next', 'typescript', 'better-auth', 'react', 'pg')}})
        receipts = root / 'receipts'
        receipts.mkdir(mode=0o700)
        env.update(NODE_OPTIONS='--require=' + str(source / 'scripts/demo_next_env_observer_v4.cjs'),
            PERSONAI_BUILD_ENV_RECEIPTS=str(receipts), PERSONAI_BUILD_PROFILE=profile)
        receipt['started_at_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        code = iso.run_sandbox(root, token, v3.COMMANDS['web-webpack'], source, env,
                               root / 'build.log', timeout=360)
        receipt['ended_at_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        receipt['exit_code'] = code
        copy(root / 'build.log', 'web-build.log')
        copy(root / 'sandbox.sb')
        save('web.receipt.json', receipt)  # Preserve failures before output assertions.
        observations = []
        for path in sorted(receipts.glob('*.jsonl')):
            copy(path)
            observations.extend(json.loads(line) for line in path.read_text().splitlines())
        receipt['environment_observation_count'] = len(observations)
        receipt['all_env_observations_valid'] = bool(observations) and all(
            o['valid'] and o['profile'] == profile and o['publicAndAuth']
            == selected['public_config'] | selected['server_contract'] for o in observations)
        save('web.receipt.json', receipt)
        iso.require(code == 0, 'E_BUILD_FAILED')
        iso.require(receipt['all_env_observations_valid'], 'E_EFFECTIVE_ENV')
        changes = [n for n, sha in manifest['files'].items()
                   if not (source / n).is_file() or iso.digest(source / n) != sha]
        receipt['exported_tracked_changes_after'] = changes
        iso.require(not changes, 'E_SOURCE_BYTES')
        build_id = (source / '.next/BUILD_ID').read_text().strip()
        iso.require(v1.BUILD_ID.fullmatch(build_id) and
                    (profile != 'demo-local' or build_id != 'Ep8oiZ87kpf2OwMzBaHxL'), 'E_BUILD_ID')
        fonts = json.loads((source / 'public/fonts/geist/manifest.json').read_text())
        actual_fonts = {}
        for name, row in fonts['files'].items():
            iso.require(iso.digest(source / 'public/fonts/geist' / name) == row['sha256'], 'E_FONT')
            if name.endswith('.woff2'):
                matches = [str(p.relative_to(source)) for p in (source / '.next/static/media').glob('*.woff2')
                           if iso.digest(p) == row['sha256']]
                iso.require(matches, 'E_FONT')
                actual_fonts[name] = {'sha256': row['sha256'], 'emitted_matches': matches}
        save('actual-fonts.json', actual_fonts)
        outputs = {}
        for path in sorted((source / '.next').rglob('*')):
            iso.require(not path.is_symlink(), 'E_OUTPUT_LINK')
            if path.is_file():
                outputs[str(path.relative_to(source))] = iso.digest(path)
        save('web-output-digests.json', outputs)
        with tarfile.open(evidence / 'web-next-output.tar.gz', 'w:gz') as archive:
            archive.add(source / '.next', arcname='next')
        (evidence / 'web-next-output.tar.gz').chmod(0o600)
        receipt.update(build_id=build_id, artifact='web-next-output.tar.gz',
            artifact_sha256=iso.digest(evidence / 'web-next-output.tar.gz'),
            output_digest_manifest_sha256=iso.digest(evidence / 'web-output-digests.json'))
        receipt['source_clean_after'] = (iso.git(repo, 'rev-parse', 'HEAD').decode().strip() == commit
            and not iso.git(repo, 'status', '--porcelain', '--untracked-files=all'))
        iso.require(receipt['source_clean_after'], 'E_SOURCE_CHANGED')
        receipt.update(admissible=True, collector_status='complete')
    finally:
        after = {n: snapshot(repo / n) for n in before}
        save('original.after.private.json', after)
        receipt['original_tracked_bytes_and_metadata_unchanged'] = before == after
        if before != after:
            receipt.update(admissible=False, collector_status='preservation failed')
        save('web.receipt.json', receipt)
    iso.require(receipt['admissible'], 'E_INCOMPLETE')
    return receipt


def main(argv=None):
    parser = v1.SafeParser(description=__doc__)
    for name in ('repo', 'evidence-root'):
        parser.add_argument('--' + name, type=Path, required=True)
    for name in ('source', 'tooling-revision', 'profile'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args(argv)
    try:
        collect(args.repo, args.source, args.tooling_revision, args.profile, args.evidence_root)
        print('WEB BUILD COLLECTED; RUNTIME NOT VERIFIED; END-TO-END NOT VERIFIED')
        return 0
    except (iso.IsolationError, v1.Invalid):
        print('FAIL E_BUILD_COLLECTION', file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, tarfile.TarError):
        print('FAIL E_INPUT', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
