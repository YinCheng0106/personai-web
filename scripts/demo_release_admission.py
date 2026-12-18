#!/usr/bin/env python3
"""v3 offline admission of independently observed builds; never launch a service.

The separately reviewed approval pins the complete candidate bytes. All inputs
remain unsigned local observations, not cryptographic builder attestation.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

import demo_build_evidence as v2
import demo_build_isolation as isolation
import demo_provenance as v1

SCHEMA = Path(__file__).with_name('demo_release_admission.schema.v3.json')
LIMITATION = v2.LIMITATION
# Exact argv, including executable: no shell, basename normalization or extra flags.
COMMANDS = {
    'web-next': ['/opt/homebrew/bin/node', 'node_modules/next/dist/bin/next', 'build'],
    'web-webpack': ['/opt/homebrew/bin/node', 'node_modules/next/dist/bin/next', 'build', '--webpack'],
    'api-wheel': ['/Users/yincheng/.local/pipx/venvs/hatch/bin/python', '-B', '-m', 'hatchling', 'build', '-t', 'wheel'],
}
INSTALL = ['/Users/yincheng/.bun/bin/bun', 'install', '--frozen-lockfile', '--offline',
           '--ignore-scripts', '--backend=copyfile', '--no-env-file',
           '--cache-dir=/Users/yincheng/.bun/install/cache']
TOOL_FILES = ('demo_release_admission.py', 'demo_release_admission.schema.v3.json',
              'demo_build_evidence.py', 'demo_provenance.py', 'demo_doctor.py',
              'demo_build_isolation.py')
require = v2.require


def sha(path):
    return v1.artifact_digest(path)


def checked(root, name, expected):
    path = v2.explicit_file(root, name)
    require(sha(path) == expected, 'E_EVIDENCE_DIGEST')
    return path


def git(repo, *args):
    try:
        return isolation.git(repo, *args)
    except subprocess.SubprocessError:
        raise v1.Invalid('E_SOURCE_GIT') from None


def source_manifest(path, repo, commit):
    data = v1.read_json(path)
    require(type(data) is dict and set(data) == {'commit', 'dirty', 'files'}
            and data['commit'] == commit and data['dirty'] is False
            and type(data['files']) is dict and bool(data['files']), 'E_SOURCE_CHANGED')
    entries = git(repo, 'ls-tree', '-rz', '--full-tree', commit).split(b'\0')
    expected = {}
    for entry in filter(None, entries):
        meta, name = entry.split(b'\t', 1)
        mode, kind, oid = meta.decode().split()
        require(mode in ('100644', '100755') and kind == 'blob', 'E_SOURCE_TYPE')
        expected[name.decode()] = hashlib.sha256(git(repo, 'cat-file', 'blob', oid)).hexdigest()
    require(data['files'] == expected, 'E_SOURCE_MANIFEST')
    return data['files']


def wheel_contents(path, version, files):
    """Check every RECORD hash/size and every packaged Python source against Git."""
    v2.wheel_identity(path, version)
    prefix = f'personai_api-{version}.dist-info/'
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        rows = list(csv.reader(io.StringIO(archive.read(prefix + 'RECORD').decode())))
        require(all(len(row) == 3 for row in rows)
                and len({row[0] for row in rows}) == len(rows)
                and set(row[0] for row in rows) == set(names), 'E_WHEEL_RECORD')
        for name, digest, size in rows:
            if name == prefix + 'RECORD':
                require(digest == size == '', 'E_WHEEL_RECORD')
                continue
            raw = archive.read(name)
            wanted = 'sha256=' + base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip('=')
            require(digest == wanted and size == str(len(raw)), 'E_WHEEL_RECORD')
        expected = {n.removeprefix('src/'): h for n, h in files.items()
                    if n.startswith('src/personai_api/') and n.endswith('.py')}
        actual = {n: hashlib.sha256(archive.read(n)).hexdigest() for n in names
                  if n.startswith('personai_api/') and n.endswith('.py')}
        require(bool(expected) and actual == expected, 'E_SOURCE_ARTIFACT')


def web_contents(path, build_id, output_path):
    v2.web_identity(path, build_id)
    expected = v1.read_json(output_path)
    require(type(expected) is dict and bool(expected), 'E_OUTPUT_MANIFEST')
    with tarfile.open(path, 'r:*') as archive:
        actual = {}
        for member in archive.getmembers():
            if member.isfile():
                require(member.name.startswith('next/'), 'E_ARTIFACT_PATH')
                with archive.extractfile(member) as stream:
                    actual['.next/' + member.name.removeprefix('next/')] = hashlib.file_digest(stream, 'sha256').hexdigest()
    require(actual == expected, 'E_OUTPUT_MANIFEST')


def verify(candidate_path, approval_path, roots, repos, tool_repo=None):
    approval = v1.read_json(approval_path)
    schema = v1.read_json(SCHEMA)
    v2.shape(approval, schema['x-approval'])
    require(sha(candidate_path) == approval['candidate_sha256'], 'E_CANDIDATE_DIGEST')
    candidate = v1.read_json(candidate_path)
    v2.shape(candidate, schema)
    require(candidate['gate'] == 'COMPLETE', 'E_PARTIAL_CANDIDATE')
    require(candidate['tooling_revision'] == approval['tooling_revision'], 'E_TOOLING_REVISION')
    for name in TOOL_FILES:
        require((Path(__file__).parent / name).read_bytes() == git(
            tool_repo or Path(__file__).resolve().parents[1], 'show',
            approval['tooling_revision'] + ':scripts/' + name), 'E_TOOLING_REVISION')
    v2.public_config(candidate['public_config'], approval['public_config'])
    require(candidate['public_config_fingerprint'] == v1.fingerprint(approval['public_config']),
            'E_CONFIG_FINGERPRINT')
    require(candidate['sources'] == approval['sources'], 'E_SOURCE_CHANGED')
    for role in ('web', 'api'):
        build = candidate['builds'][role]
        root = roots[role]
        command_id = build['command_id']
        require(command_id in approval['approved_commands']
                and command_id in COMMANDS and command_id.startswith(role + '-'), 'E_BUILD_COMMAND')
        receipt = v1.read_json(checked(root, build['receipt'], build['receipt_sha256']))
        require(receipt.get('command') == COMMANDS[command_id]
                and type(receipt.get('exit_code')) is int and receipt['exit_code'] == 0, 'E_BUILD_COMMAND')
        commit = candidate['sources'][role]
        require(receipt.get('source_commit' if role == 'web' else 'source') == commit, 'E_SOURCE_CHANGED')
        files = source_manifest(checked(root, build['source_manifest'], build['source_manifest_sha256']),
                                repos[role], commit)
        support = {item['file']: item['sha256'] for item in build['supporting_evidence']}
        require(len(support) == len(build['supporting_evidence']), 'E_EVIDENCE_DUPLICATE')
        for name, digest in support.items():
            checked(root, name, digest)
        required = ({'web.dependencies.receipt.json', 'web.dependencies.files.json',
                     'install.receipt.json', 'sandbox.sb', 'web-build.log'} if role == 'web'
                    else {'api.dependencies.json', 'api.builder-files.json', 'toolchain.json', 'api-build.log'})
        require(required <= support.keys(), 'E_EVIDENCE_MISSING')
        require(receipt.get('artifact') == build['artifact']
                and receipt.get('artifact_sha256' if role == 'web' else 'sha256')
                == build['artifact_sha256'].removeprefix('sha256:'), 'E_SOURCE_ARTIFACT')
        artifact = v2.explicit_file(root, build['artifact'])
        require(sha(artifact) == build['artifact_sha256'], 'E_ARTIFACT_DIGEST')
        if role == 'web':
            dependencies = v1.read_json(v2.explicit_file(root, 'web.dependencies.receipt.json'))
            require(support['web.dependencies.files.json'] == 'sha256:' + dependencies.get('inventory_sha256', '')
                    and dependencies.get('file_entries', 0) > 0, 'E_DEPENDENCY_EVIDENCE')
            install = v1.read_json(v2.explicit_file(root, 'install.receipt.json'))
            require(install.get('command') == INSTALL and install.get('exit_code') == 0
                    and install.get('network') == 'DENIED'
                    and install.get('bun_lock_before') == install.get('bun_lock_after') == files.get('bun.lock'),
                    'E_INSTALL_EVIDENCE')
            require(build['receipt_format'] == 'web-2b1h'
                    and receipt.get('source_clean_before') is True
                    and receipt.get('source_clean_after') is True
                    and receipt.get('original_tracked_bytes_and_metadata_unchanged') is True
                    and receipt.get('exported_tracked_changes_after') == []
                    and receipt.get('admissible') is True
                    and receipt.get('collector_status') == 'complete'
                    and receipt.get('install_exit_code') == 0 and receipt.get('fresh_next') is True
                    and receipt.get('network') == 'DENIED for entire process tree; no localhost exception'
                    and receipt.get('security_bypasses') == 'NONE'
                    and receipt.get('all_env_observations_valid') is True
                    and receipt.get('environment_observation_count', 0) > 0
                    and receipt.get('runtime_verification') == receipt.get('e2e_verification') == 'NOT VERIFIED',
                    'E_BUILD_RECEIPT')
            require(receipt.get('environment') == isolation.check_effective_environment(
                isolation.PUBLIC | isolation.AUTH, []), 'E_EFFECTIVE_ENV')
            v2.public_config(receipt['environment']['public'], approval['public_config'])
            require(build['next_build_id'] == receipt.get('build_id'), 'E_BUILD_ID')
            output = checked(root, build['output_manifest'], build['output_manifest_sha256'])
            require(build['output_manifest_sha256'] == 'sha256:' + receipt.get('output_digest_manifest_sha256', ''),
                    'E_OUTPUT_MANIFEST')
            # Require and inspect all pinned actual loader observations, not only the summary flags.
            observations = []
            for name, digest in support.items():
                if name.startswith('next-env.') and name.endswith('.jsonl'):
                    raw = checked(root, name, digest).read_bytes()
                    require(len(raw) <= v1.MAX_JSON_BYTES, 'E_FILE')
                    observations.extend(json.loads(line, object_pairs_hook=v1.unique_object) for line in raw.splitlines())
            require(len(observations) == receipt['environment_observation_count']
                    and all(o.get('valid') is True and o.get('dotenvFilesLoaded') == 0
                            and o.get('privateInputsAbsent') is True and o.get('nodeEnv') == 'production'
                            and o.get('publicAndAuth') == isolation.PUBLIC | isolation.AUTH for o in observations),
                    'E_EFFECTIVE_ENV')
            web_contents(artifact, build['next_build_id'], output)
        else:
            toolchain = v1.read_json(v2.explicit_file(root, 'toolchain.json'))
            require(support['api.builder-files.json'] == 'sha256:' + toolchain.get('builder_files_sha256', ''),
                    'E_DEPENDENCY_EVIDENCE')
            dependencies = v1.read_json(v2.explicit_file(root, 'api.dependencies.json'))
            require(bool(dependencies.get('installed_builder_environment', {}).get('hatchling')),
                    'E_DEPENDENCY_EVIDENCE')
            require(build['receipt_format'] == 'api-2b1r' and receipt.get('source_clean') is True
                    and receipt.get('network') == 'DENIED' and receipt.get('database') == 'ABSENT; not provisioned',
                    'E_BUILD_RECEIPT')
            env = receipt.get('environment')
            require(type(env) is dict and set(env) == {'PATH', 'HOME', 'TMPDIR', 'XDG_CACHE_HOME',
                    'PYTHONDONTWRITEBYTECODE', 'PYTHONNOUSERSITE', 'SOURCE_DATE_EPOCH'}
                    and env['PATH'] == '/usr/bin:/bin' and env['PYTHONDONTWRITEBYTECODE'] == '1'
                    and env['PYTHONNOUSERSITE'] == '1' and env['SOURCE_DATE_EPOCH'] == '1700000000', 'E_EFFECTIVE_ENV')
            wheel_contents(artifact, build['package_version'], files)
    return ['SOURCE PROVENANCE PASS (local observations)', 'COMBINED ADMISSION PASS (build only)',
            'RUNTIME NOT VERIFIED', 'END-TO-END NOT VERIFIED', 'LIMITATION: ' + LIMITATION]


def main(argv=None):
    parser = v1.SafeParser(description=__doc__)
    for name in ('candidate', 'approval', 'web-evidence-root', 'api-evidence-root', 'web-repo', 'api-repo'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        statuses = verify(args.candidate, args.approval,
                          {'web': args.web_evidence_root, 'api': args.api_evidence_root},
                          {'web': args.web_repo, 'api': args.api_repo})
        print('\n'.join(statuses))
        return 0
    except v1.Invalid as error:
        print('FAIL ' + error.code, file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError,
            tarfile.TarError, zipfile.BadZipFile, UnicodeError, csv.Error):
        # Never include paths, argv, input values, secrets or exception payloads.
        print('FAIL E_INPUT', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
