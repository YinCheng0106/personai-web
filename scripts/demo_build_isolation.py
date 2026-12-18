#!/usr/bin/env python3
"""Phase 2B-1R primitives for local, network-denied build observations.

Not a deployment launcher or authenticated builder. No credential inputs, dotenv
fallback, package installation policy bypass, or automatic workspace deletion.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import stat
import subprocess
import tarfile
import tempfile
import uuid


class IsolationError(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise IsolationError(code)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def private_directory(path):
    require(path.is_absolute() and path == path.resolve(), 'E_PATH')
    s = path.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid()
            and stat.S_IMODE(s.st_mode) == 0o700, 'E_OWNERSHIP')


def create_workspace():
    # Canonical /private/tmp avoids macOS /var and /tmp alias ambiguity.
    root = Path(tempfile.mkdtemp(prefix='personai-build-', dir='/private/tmp'))
    root.chmod(0o700)
    private_directory(root)
    token = uuid.uuid4().hex
    with (root / '.owner.json').open('x') as f:
        json.dump({'uid': os.getuid(), 'token': token, 'root': str(root)}, f)
    (root / '.owner.json').chmod(0o600)
    return root, token


def owned_workspace(root, token):
    private_directory(root)
    require(root.parent == Path('/private/tmp') and root.name.startswith('personai-build-'), 'E_PATH')
    marker = root / '.owner.json'
    require(not marker.is_symlink() and marker.is_file()
            and marker.stat().st_uid == os.getuid()
            and stat.S_IMODE(marker.stat().st_mode) == 0o600, 'E_OWNERSHIP')
    require(json.loads(marker.read_text()) == {
        'uid': os.getuid(), 'token': token, 'root': str(root)}, 'E_OWNERSHIP')


def git(repo, *args):
    return subprocess.check_output(
        ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-C', str(repo), *args],
        env={'PATH': '/usr/bin:/bin', 'HOME': '/var/empty', 'GIT_CONFIG_NOSYSTEM': '1',
             'GIT_CONFIG_GLOBAL': '/dev/null'}, stderr=subprocess.DEVNULL)


def export_source(repo, commit, destination):
    require(bool(re.fullmatch(r'(?!0{40}$)[a-f0-9]{40}', commit)), 'E_COMMIT')
    require(git(repo, 'rev-parse', 'HEAD').decode().strip() == commit, 'E_COMMIT')
    require(not git(repo, 'status', '--porcelain', '--untracked-files=all'), 'E_SOURCE_DIRTY')
    require(not destination.exists() and not destination.is_symlink(), 'E_DESTINATION')
    # ls-tree is independent of git archive (which honors export-ignore/attrs).
    tree = git(repo, 'ls-tree', '-rz', '--full-tree', commit)
    expected = {}
    for entry in tree.split(b'\0'):
        if not entry:
            continue
        meta, name = entry.split(b'\t', 1)
        mode, kind, oid = meta.decode().split()
        require(mode in ('100644', '100755') and kind == 'blob', 'E_SOURCE_TYPE')
        expected[name.decode()] = oid
    with tarfile.open(fileobj=io.BytesIO(git(repo, 'archive', '--format=tar', commit))) as archive:
        files = {}
        members = archive.getmembers()
        require(len({m.name for m in members}) == len(members), 'E_ARCHIVE')
        for m in members:
            p = PurePosixPath(m.name)
            require(not p.is_absolute() and '..' not in p.parts
                    and (m.isfile() or m.isdir()), 'E_ARCHIVE')
            require(not any(part in ('.git', '.next', 'node_modules', '.demo-config',
                                     '.demo-releases') for part in p.parts), 'E_SOURCE_INPUT')
            require(not p.name.startswith('.env') or p.name.endswith(('.example', '.sample')),
                    'E_DOTENV')
            if m.isfile():
                data = archive.extractfile(m).read()
                oid = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
                require(expected.get(m.name) == oid, 'E_SOURCE_BYTES')
                files[m.name] = data
        require(set(files) == set(expected), 'E_SOURCE_MANIFEST')
        destination.mkdir(mode=0o700)
        for m in members:
            path = destination / m.name
            if m.isdir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as f:
                    f.write(files[m.name])
                path.chmod(m.mode & 0o777)
    return {'commit': commit, 'dirty': False, 'files': {
        n: hashlib.sha256(data).hexdigest() for n, data in sorted(files.items())}}


PUBLIC = {
    'NEXT_PUBLIC_BETTER_AUTH_URL': 'https://demo.yincheng.app',
    'NEXT_PUBLIC_API_BASE': 'https://api-demo.yincheng.app',
    'NEXT_PUBLIC_WS_BASE': 'wss://api-demo.yincheng.app',
}
AUTH = {
    'BETTER_AUTH_URL': PUBLIC['NEXT_PUBLIC_BETTER_AUTH_URL'],
    'BETTER_AUTH_TRUSTED_ORIGINS': PUBLIC['NEXT_PUBLIC_BETTER_AUTH_URL'],
    'AUTH_ISSUER': PUBLIC['NEXT_PUBLIC_BETTER_AUTH_URL'],
    'AUTH_AUDIENCE': 'personai-api',
    'AUTH_JWKS_URL': PUBLIC['NEXT_PUBLIC_BETTER_AUTH_URL'] + '/api/auth/jwks',
    'CORS_ORIGINS': PUBLIC['NEXT_PUBLIC_BETTER_AUTH_URL'],
}


def build_environment(root, role):
    require(role in ('web', 'api'), 'E_ROLE')
    # Construct from zero; never copy os.environ. Missing private inputs remain
    # missing. API packaging deliberately needs none of the application's env.
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'),
           'TMPDIR': str(root / 'tmp'), 'XDG_CACHE_HOME': str(root / 'cache'),
           'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1',
           'SOURCE_DATE_EPOCH': '1700000000'}
    if role == 'web':
        env.update(PUBLIC | AUTH | {'NODE_ENV': 'production', 'NEXT_TELEMETRY_DISABLED': '1',
                                   'BETTER_AUTH_TELEMETRY': '0'})
    return env


def check_effective_environment(actual, loaded_files):
    # This is an intentionally incomplete *build* profile, not a runtime pass.
    expected = PUBLIC | AUTH
    require(not loaded_files, 'E_DOTENV_LOADED')
    require(all(actual.get(k) == v for k, v in expected.items()), 'E_EFFECTIVE_ENV')
    require(not any('trycloudflare.com' in str(v).lower() for v in actual.values()), 'E_QUICK_TUNNEL')
    private = ('DATABASE_URL', 'BETTER_AUTH_SECRET', 'BETTER_AUTH_SECRETS', 'AUTH_SECRET')
    require(not any(k in actual for k in private), 'E_PRIVATE_INPUT')
    require(not any(k.startswith(('PG', 'NEXT_PUBLIC_')) and k not in PUBLIC for k in actual),
            'E_UNEXPECTED_INPUT')
    return {'public': PUBLIC, 'auth': AUTH, 'loaded_env_files': [],
            'private_inputs': 'ABSENT; runtime admission remains BLOCKED',
            'database_target': 'NOT CONFIGURED; planned 127.0.0.1:55433/personai_demo_release unprovisioned'}


def sandbox_profile(root, home):
    private_directory(root)
    # JSON string quoting is also valid for these SBPL path literals.
    q = lambda p: json.dumps(str(p))
    return '\n'.join([
        '(version 1)', '(allow default)', '(deny network*)', '(deny file-write*)',
        f'(allow file-write* (subpath {q(root)}) (literal "/dev/null"))',
        # Prevent repository/env/credential reads even from compromised build
        # scripts. Only existing builder tools and Bun's cache are readable.
        f'(deny file-read* (subpath {q(home)}))',
        f'(allow file-read* (subpath {q(home / ".local/pipx/venvs/hatch")})',
        f' (subpath {q(home / ".bun/bin")}) (subpath {q(home / ".bun/install/cache")}))',
    ]) + '\n'


def run_sandbox(root, token, command, cwd, env, log, timeout=240):
    owned_workspace(root, token)
    require(root in cwd.resolve().parents, 'E_CWD')
    require(log.parent.resolve() == root and not log.exists(), 'E_LOG')
    for name in ('home', 'tmp', 'cache'):
        (root / name).mkdir(mode=0o700, exist_ok=True)
    profile = root / 'sandbox.sb'
    if not profile.exists():
        profile.write_text(sandbox_profile(root, Path('/Users/yincheng')))
    require(not profile.is_symlink() and profile.read_text() == sandbox_profile(root, Path('/Users/yincheng')),
            'E_SANDBOX_PROFILE')
    with log.open('xb') as f:
        process = subprocess.Popen(['/usr/bin/sandbox-exec', '-f', str(profile), *command],
                                   cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            return 124


def cleanup_workspace(root, token, evidence):
    owned_workspace(root, token)
    private_directory(evidence)
    require(root != evidence and root not in evidence.parents, 'E_EVIDENCE')
    marker = evidence / 'preserved.json'
    require(marker.is_file() and not marker.is_symlink(), 'E_EVIDENCE')
    record = json.loads(marker.read_text())
    require(record.get('workspace') == str(root) and record.get('token') == token
            and bool(record.get('files')), 'E_EVIDENCE')
    for name, sha in record['files'].items():
        require(Path(name).name == name and (evidence / name).is_file()
                and not (evidence / name).is_symlink()
                and digest(evidence / name) == sha, 'E_EVIDENCE')
    # rmtree does not follow internal symlinks; ownership/token guard applies
    # only to this invocation's unique root, never arbitrary user directories.
    shutil.rmtree(root)
