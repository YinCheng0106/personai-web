#!/usr/bin/env python3
"""Offline Phase 2C-0 contracts. No service, database, install or secret creation.

`release` rechecks the approved public build. `check` checks an explicitly
reviewed assembly contract and supplied observations, NOT live readiness or
build admission. Never use this module as a start/stop authorization gate alone.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import sys
import tarfile
import zipfile
from urllib.parse import urlsplit

import demo_provenance as provenance
import demo_release_admission as admission

WEB_SOURCE = '755ed2560a4be889dae769fc279975ca3d7f5d29'
API_SOURCE = '3e88c665a045aafd37036e5cccdce7230bc056e6'
WEB_DIGEST = '734991f733b2fac8b903900228444990d900a53b3421b210c8bf70a3f6f71c33'
API_DIGEST = 'aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f'
BUILD_ID = 'Ep8oiZ87kpf2OwMzBaHxL'
CANDIDATE_DIGEST = '3e1f0a6d984556d1c2be2636557bf553a8a69c712cccfd615d13c07f6d34e9d9'
APPROVAL_DIGEST = 'e97ca032a912786fe408d2c33990aa8f1b1730a250d9c67a6ba060cd6a508d0b'
PORTS = {'web': 3100, 'api': 8100, 'database': 55433}
ORIGINS = {
    'demo-local': ('http://127.0.0.1:3100', 'http://127.0.0.1:8100', 'ws://127.0.0.1:8100'),
    'demo-public': ('https://demo.yincheng.app', 'https://api-demo.yincheng.app', 'wss://api-demo.yincheng.app'),
}
PUBLIC_KEYS = ('NEXT_PUBLIC_BETTER_AUTH_URL', 'NEXT_PUBLIC_API_BASE', 'NEXT_PUBLIC_WS_BASE')
HEX = re.compile(r'[a-f0-9]{64}\Z')
CREDENTIAL = re.compile(r'[A-Za-z0-9_-]{43,128}\Z')
require = admission.require
Invalid = provenance.Invalid


def reject_protected(value):
    """Run before opening any input path, including contracts and evidence roots."""
    if isinstance(value, dict):
        for key, item in value.items():
            reject_protected(key)
            reject_protected(item)
    elif isinstance(value, list):
        for item in value:
            reject_protected(item)
    elif isinstance(value, (str, Path)):
        text = str(value).lower()
        require('personai-demo' not in text and 'supabase' not in text, 'E_PROTECTED_RESOURCE')


def safe_path(value):
    reject_protected(value)
    path = Path(value)
    require(path.is_absolute() and path == path.resolve(), 'E_PATH')
    return path


def child(root, name):
    require(isinstance(name, str) and name and not PurePosixPath(name).is_absolute()
            and '..' not in PurePosixPath(name).parts, 'E_PATH')
    path = safe_path(str(root / name))
    require(path.is_relative_to(root), 'E_PATH')
    return path


def digest(path):
    with provenance.regular_reader(path) as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_inventory(path):
    with provenance.regular_reader(path) as stream:
        raw = stream.read(16 * 1024 * 1024 + 1)
    require(len(raw) <= 16 * 1024 * 1024, 'E_DEPENDENCIES')
    return json.loads(raw, object_pairs_hook=provenance.unique_object,
                      parse_constant=lambda _: provenance.reject_json())


def checked(root, entry):
    require(set(entry) == {'file', 'sha256'} and HEX.fullmatch(entry['sha256']), 'E_STRUCTURE')
    path = child(root, entry['file'])
    require(digest(path) == entry['sha256'], 'E_ARTIFACT_DIGEST')
    return path


def packaging(path):
    """Read tar members without extracting; resolve NFT paths relative to each trace."""
    with tarfile.open(path, 'r:*') as archive:
        members = archive.getmembers()
        names = [m.name for m in members]
        require(len(names) == len(set(names)), 'E_ARTIFACT_PATH')
        for member in members:
            require(member.name == 'next' or member.name.startswith('next/'), 'E_ARTIFACT_PATH')
            require('..' not in PurePosixPath(member.name).parts
                    and (member.isfile() or member.isdir()), 'E_ARTIFACT_PATH')
        files = {m.name for m in members if m.isfile()}
        require({'next/BUILD_ID', 'next/required-server-files.json'} <= files, 'E_BUILD_ID')
        build_id = archive.extractfile('next/BUILD_ID').read(130).decode().strip()
        require(provenance.BUILD_ID.fullmatch(build_id), 'E_BUILD_ID')
        required = json.load(archive.extractfile('next/required-server-files.json'))
        for name in required['files']:
            require(name.startswith('.next/') and '..' not in PurePosixPath(name).parts,
                    'E_ARTIFACT_PATH')
            require('next/' + name.removeprefix('.next/') in files, 'E_DEPENDENCIES')
        traces = set()
        for name in files:
            if name.endswith('.nft.json'):
                for reference in json.load(archive.extractfile(name))['files']:
                    require(not PurePosixPath(reference).is_absolute(), 'E_ARTIFACT_PATH')
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), reference))
                    require(resolved != '..' and not resolved.startswith('../'), 'E_ARTIFACT_PATH')
                    reject_protected(resolved)
                    traces.add(resolved)
        require(traces, 'E_DEPENDENCIES')
        external = sorted(traces - files)
        return {'build_id': build_id, 'archive_files': len(files),
                'trace_files': len(traces), 'external_files': external,
                'standalone': any(n.startswith('next/standalone/') for n in files)}


def verify_release(candidate, approval, roots, repos):
    for path in (candidate, approval, *roots.values(), *repos.values()):
        safe_path(str(path))
    require(digest(candidate) == CANDIDATE_DIGEST, 'E_CANDIDATE_DIGEST')
    require(digest(approval) == APPROVAL_DIGEST, 'E_APPROVAL_DIGEST')
    statuses = admission.verify(candidate, approval, roots, repos)
    data = provenance.read_json(candidate)
    require(data['sources'] == {'web': WEB_SOURCE, 'api': API_SOURCE}, 'E_SOURCE_CHANGED')
    require(data['builds']['web']['artifact_sha256'] == 'sha256:' + WEB_DIGEST
            and data['builds']['api']['artifact_sha256'] == 'sha256:' + API_DIGEST
            and data['builds']['web']['next_build_id'] == BUILD_ID, 'E_RELEASE_IDENTITY')
    info = packaging(roots['web'] / data['builds']['web']['artifact'])
    return {'statuses': statuses, 'packaging': info}


def private_env(root, name, required):
    path = child(root, name)
    current = path.parent
    while True:
        metadata = current.stat()
        require(stat.S_IMODE(metadata.st_mode) == 0o700 and metadata.st_uid == os.getuid(),
                'E_SECRET_PERMISSIONS')
        if current == root:
            break
        current = current.parent
    metadata = path.stat()
    require(stat.S_IMODE(metadata.st_mode) == 0o600 and metadata.st_uid == os.getuid()
            and metadata.st_nlink == 1, 'E_SECRET_PERMISSIONS')
    env = provenance.read_json(path)
    require(type(env) is dict and set(env) == set(required), 'E_RUNTIME_ENV')
    require(all(type(v) is str and v and not any(c in v for c in '\n\r\0')
                for v in env.values()), 'E_RUNTIME_SECRET')
    reject_protected(env)
    return env


def database_url(value, role, scheme):
    url = urlsplit(value)
    require(url.scheme == scheme and url.hostname == '127.0.0.1' and url.port == 55433
            and url.path == '/personai_demo_release' and url.username == role
            and bool(url.password) and not url.query and not url.fragment, 'E_DATABASE_TARGET')
    require(CREDENTIAL.fullmatch(url.password), 'E_RUNTIME_SECRET')
    return url.password


def process_identity(expected, observed):
    """Pure comparison for a future status/stop implementation; never signals a PID."""
    keys = {'pid', 'start', 'executable', 'uid', 'cwd', 'run_id', 'artifact_sha256', 'build_id'}
    require(set(expected) == set(observed) == keys and expected == observed,
            'E_PROCESS_OWNERSHIP')
    require(type(expected['pid']) is int and expected['pid'] > 1
            and type(expected['uid']) is int and expected['uid'] == os.getuid()
            and all(expected[k] for k in keys - {'uid'}), 'E_PROCESS_OWNERSHIP')


def validate_contract(data):
    """Check reviewed file identities + supplied snapshot; no live process/DB claims.

    Migration state and socket observations are caller-supplied unsigned evidence.
    A successful result cannot establish their freshness or database truth.
    """
    reject_protected(data)
    require(type(data) is dict and set(data) == {'version', 'profile', 'root', 'public_config',
            'web', 'api', 'web_env', 'api_env', 'dependencies', 'migration', 'observation'}, 'E_STRUCTURE')
    require(data['version'] == 1 and data['profile'] in ORIGINS, 'E_PROFILE')
    root = safe_path(data['root'])
    web_origin, api_origin, ws_origin = ORIGINS[data['profile']]
    public = dict(zip(PUBLIC_KEYS, (web_origin, api_origin, ws_origin)))
    require(data['public_config'] == public, 'E_PROFILE')
    web = data['web']
    require(set(web) == {'file', 'sha256', 'build_id', 'public_config_fingerprint'}, 'E_STRUCTURE')
    require(web['public_config_fingerprint'] == provenance.fingerprint(public), 'E_PROFILE')
    if data['profile'] == 'demo-public':
        require(web['sha256'] == WEB_DIGEST and web['build_id'] == BUILD_ID, 'E_BUILD_ID')
    else:
        require(web['sha256'] != WEB_DIGEST and web['build_id'] != BUILD_ID, 'E_LOCAL_CANDIDATE')
    info = packaging(checked(root, {k: web[k] for k in ('file', 'sha256')}))
    require(info['build_id'] == web['build_id'], 'E_BUILD_ID')
    require(data['api']['sha256'] == API_DIGEST, 'E_RELEASE_IDENTITY')
    checked(root, data['api'])
    web_keys = (*PUBLIC_KEYS, 'NODE_ENV', 'DATABASE_URL', 'BETTER_AUTH_SECRET',
                'BETTER_AUTH_URL', 'BETTER_AUTH_TRUSTED_ORIGINS', 'AUTH_ISSUER', 'AUTH_AUDIENCE')
    api_keys = ('DATABASE_URL', 'AUTH_ISSUER', 'AUTH_AUDIENCE', 'AUTH_JWKS_URL', 'CORS_ORIGINS',
                'PYTHON_DOTENV_DISABLED')
    web_env = private_env(root, data['web_env'], web_keys)
    api_env = private_env(root, data['api_env'], api_keys)
    require(all(web_env[k] == v for k, v in public.items())
            and web_env['NODE_ENV'] == 'production'
            and web_env['BETTER_AUTH_URL'] == web_env['BETTER_AUTH_TRUSTED_ORIGINS']
            == web_env['AUTH_ISSUER'] == api_env['AUTH_ISSUER'] == api_env['CORS_ORIGINS'] == web_origin
            and web_env['AUTH_AUDIENCE'] == api_env['AUTH_AUDIENCE'] == 'personai-api'
            and api_env['AUTH_JWKS_URL'] == web_origin + '/api/auth/jwks'
            and api_env['PYTHON_DOTENV_DISABLED'] == '1', 'E_PROFILE')
    secret = web_env['BETTER_AUTH_SECRET']
    require(CREDENTIAL.fullmatch(secret) and len(set(secret)) >= 16, 'E_RUNTIME_SECRET')
    web_password = database_url(web_env['DATABASE_URL'], 'personai_demo_local_web'
        if data['profile'] == 'demo-local' else 'personai_demo_public_web', 'postgresql')
    api_password = database_url(api_env['DATABASE_URL'], 'personai_demo_local_api'
        if data['profile'] == 'demo-local' else 'personai_demo_public_api', 'postgresql+psycopg')
    require(len({secret, web_password, api_password}) == 3, 'E_RUNTIME_SECRET')
    # All trace references, CLI/config support and public assets must be covered by
    # an independently reviewed inventory, not by arbitrary "dependencies complete" flags.
    dependencies = read_inventory(checked(root, data['dependencies']))
    require(set(dependencies) == {'files', 'python_lock_sha256', 'node_version', 'python_version'},
            'E_DEPENDENCIES')
    files = dependencies['files']
    required = set(info['external_files']) | {'node_modules/next/dist/bin/next', 'next.config.mjs',
        'scripts/verify_local_fonts.mjs', 'public/logo.png', 'public/fonts/geist/manifest.json',
        'public/fonts/geist/Geist-Variable.woff2', 'public/fonts/geist/GeistMono-Variable.woff2',
        'public/fonts/geist/LICENSE.txt', 'public/fonts/geist/OFL.txt', 'python-runtime.lock',
        'python-runtime.inventory.json'}
    require(type(files) is dict and required <= files.keys()
            and dependencies['node_version'] == 'v26.12.1'
            and dependencies['python_version'] == '3.12.13', 'E_DEPENDENCIES')
    for name, wanted in files.items():
        require(type(wanted) is str and HEX.fullmatch(wanted), 'E_DEPENDENCIES')
        require(digest(child(root, name)) == wanted, 'E_DEPENDENCIES')
    require(files['python-runtime.lock'] == dependencies['python_lock_sha256'], 'E_DEPENDENCIES')
    python = read_inventory(child(root, 'python-runtime.inventory.json'))
    python_packages = {'personai-api', 'fastapi', 'uvicorn', 'starlette', 'pydantic',
        'pydantic-core', 'websockets', 'numpy', 'pandas', 'sqlalchemy', 'greenlet',
        'psycopg', 'psycopg-binary', 'python-dotenv', 'pyjwt', 'cryptography', 'alembic'}
    require(set(python) == {'python', 'platform', 'requirements_lock_sha256', 'packages'}
            and python['python'] == dependencies['python_version']
            and python['platform'] == 'darwin-arm64'
            and python['requirements_lock_sha256'] == files['python-runtime.lock']
            and type(python['packages']) is dict and python_packages <= python['packages'].keys()
            and all(type(v) is str and v for v in python['packages'].values()), 'E_DEPENDENCIES')
    migration = provenance.read_json(checked(root, data['migration']))
    require(set(migration) == {'api_source', 'revision', 'auth_schema_sha256', 'api_rls_policy',
            'instance_id', 'data_dir', 'profile', 'database'}, 'E_MIGRATION_METADATA')
    require(migration['api_source'] == API_SOURCE and migration['revision'] == '0004'
            and isinstance(migration['auth_schema_sha256'], str)
            and HEX.fullmatch(migration['auth_schema_sha256'])
            and migration['api_rls_policy'] == 'demo-api-role-v1', 'E_MIGRATION_METADATA')
    require(migration['instance_id'] == 'personai-release-' + data['profile'] + '-v1'
            and migration['data_dir'] == str(root / 'postgres/data')
            and migration['profile'] == data['profile']
            and migration['database'] == '127.0.0.1:55433/personai_demo_release', 'E_DATABASE_TARGET')
    observation = data['observation']
    require(set(observation) == {'ports', 'listeners', 'existing_processes'}
            and observation['ports'] == PORTS, 'E_PORT_OBSERVATION')
    require(observation['listeners'] == [], 'E_PORT_CONFLICT')
    require(observation['existing_processes'] == [], 'E_PROCESS_OWNERSHIP')
    return ['OFFLINE CONTRACT CONSISTENT (supplied observations only)',
            'BUILD ADMISSION REQUIRED SEPARATELY; NO START AUTHORIZATION',
            'RUNTIME NOT VERIFIED', 'END-TO-END NOT VERIFIED']


def main(argv=None):
    parser = provenance.SafeParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    release = commands.add_parser('release')
    for name in ('candidate', 'approval', 'web-evidence-root', 'api-evidence-root', 'web-repo', 'api-repo'):
        release.add_argument('--' + name, type=Path, required=True)
    check = commands.add_parser('check')
    check.add_argument('--contract', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'release':
            result = verify_release(args.candidate, args.approval,
                {'web': args.web_evidence_root, 'api': args.api_evidence_root},
                {'web': args.web_repo, 'api': args.api_repo})
            # Only fixed statuses and counts; never paths or arbitrary evidence strings.
            print('\n'.join(result['statuses']))
            print('PACKAGING external_files=' + str(len(result['packaging']['external_files'])))
        else:
            path = safe_path(str(args.contract))
            print('\n'.join(validate_contract(provenance.read_json(path))))
        return 0
    except Invalid as error:
        print('FAIL ' + error.code, file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
            tarfile.TarError, zipfile.BadZipFile, csv.Error, EOFError, UnicodeError):
        print('FAIL E_INPUT', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
