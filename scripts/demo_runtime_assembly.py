#!/usr/bin/env python3
"""Offline demo-local assembly. No application imports, services or acquisition.

Authorization comes from retained v4 inputs and Git/dependency evidence, never
from a generated inventory or the digest of this module's own output.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import posixpath
import re
import stat
import subprocess
import sys
import tarfile
import tempfile

import demo_build_isolation as iso
import demo_provenance as provenance
import demo_release_admission as v3
import demo_release_admission_v4 as v4

WEB = 'edd1197302983bab8f194047c834a595cb79b06b'
API = '3e88c665a045aafd37036e5cccdce7230bc056e6'
BUILD = 'l2z97VFr9obeyGzQ4CKIL'
ARTIFACT = 'baca069daf941f6a412000b1e7c569c642e9239dfbc1b475d201bad5503da7d8'
CANDIDATE = 'af1cecb151764106b10bb40867ffd49ef0477485c861ff8a3dfca852fd80bc4a'
APPROVAL = 'eb2bd49a1db12644f4e775aa1fad06ea6416ef34128b57c895d5ca00fbb02ca5'
FINGERPRINT = 'sha256:54aa4d8ca3e770b242a24669808b35ecc5fd7110fac544f739df24805251ce33'
ROOT = Path('/Users/yincheng/.local/share/personai-runtime/demo-local')
NODE = '/opt/homebrew/bin/node'
BUN = '/Users/yincheng/.bun/bin/bun'
SUPPORT = {'package.json', 'bun.lock', 'next.config.mjs', 'scripts/verify_local_fonts.mjs'}
# Reviewed upstream test/template/parser literals, already independently pinned
# by v4. These are not runtime configuration. Any changed byte loses exemption.
STATIC_SECRET_LITERALS = {
    'node_modules/better-auth/dist/test-utils/test-instance.mjs': 'f1837a3fec347945d71ec44d53ec9853cf03b8b1b1d6b1b913581a5b5ba75f38',
    'node_modules/jose/dist/webapi/key/import.js': 'b4e122bd70624cdbca8ca2e002e85540ac6f20e2c5c72c2b4b93e8e8ba4f2f5d',
    'node_modules/auth/dist/index.mjs': '8f7e925c0973fb951f4a89daaf1aa87cfaed414551a18e10c67791506dd5c18e',
    'node_modules/@dotenvx/dotenvx/src/cli/examples.js': '225d53f106c6e6e95ccfeb5c3e1939f9796406e1583cf041c89850b115b6fd1e',
    'node_modules/@dotenvx/dotenvx/src/lib/helpers/kits/sample.js': '28151de10cc1aeddf5626e335a79b296c19ad59d411af994d4576bda95217879',
}
require = v3.require
Invalid = provenance.Invalid


def sha(path):
    with provenance.regular_reader(path) as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def identity(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def read(path):
    with provenance.regular_reader(path) as stream:
        return json.load(stream, object_pairs_hook=provenance.unique_object)


def relative(name):
    require(isinstance(name, str) and name and '\\' not in name and '\x00' not in name,
            'E_PATH')
    p = PurePosixPath(name)
    require(not p.is_absolute() and '..' not in p.parts and str(p) == name,
            'E_PATH')
    return name


def safe_absolute(path):
    require(path.is_absolute() and path == path.resolve(), 'E_PATH')
    for p in (path, *path.parents):
        require(not p.is_symlink(), 'E_PATH')


def mkdir(path):
    safe_absolute(path)
    if not path.exists():
        if not path.parent.exists():
            mkdir(path.parent)
        path.mkdir(mode=0o700)
    iso.private_directory(path)


def put(root, name, raw):
    relative(name)
    safe_absolute(root)
    p = root / name
    mkdir(p.parent)
    with p.open('xb') as f:
        f.write(raw)
    p.chmod(0o600)


def save(root, name, data):
    put(root, name, json.dumps(data, indent=2, sort_keys=True).encode() + b'\n')


def preflight(repo, api_repo, evidence, api_evidence, public):
    for p in (repo, api_repo, evidence, api_evidence, public):
        safe_absolute(p)
    cp, ap = evidence / 'local-candidate.v4.json', evidence / 'local-approval.v4.json'
    require(sha(cp) == CANDIDATE and sha(ap) == APPROVAL, 'E_ADMISSION_REFERENCE')
    candidate = read(cp)
    require(candidate['sources'] == {'web': WEB, 'api': API}
            and candidate['public_config_fingerprint'] == FINGERPRINT
            and candidate['builds']['web']['next_build_id'] == BUILD
            and candidate['builds']['web']['artifact_sha256'] == 'sha256:' + ARTIFACT,
            'E_ADMISSION_REFERENCE')
    roots = {'web': evidence / 'web', 'api': api_evidence}
    repos = {'web': repo, 'api': api_repo}
    local = v4.verify(cp, ap, roots, repos, 'demo-local')
    # Pin public authorization independently of its own approval contents.
    import demo_runtime_contract as historical
    previous = historical.verify_release(public / 'final-release-candidate.v3.json',
        public / 'final-release-approval.v3.json', {'web': public, 'api': api_evidence}, repos)
    return candidate, {'local': local, 'public': previous['statuses']}


def archive_plan(archive, outputs, build_id):
    """Validate *all* members before any writes; return exact approved bytes."""
    files = {}
    with tarfile.open(archive) as t:
        members = t.getmembers()
        names = [m.name for m in members]
        require(len(names) == len(set(names)), 'E_ARCHIVE_DUPLICATE')
        directories = set()
        for m in members:
            relative(m.name)
            require(m.name == 'next' or m.name.startswith('next/'), 'E_ARCHIVE_PATH')
            require((m.isdir() and m.mode == 0o755) or (m.isfile() and m.mode == 0o644),
                    'E_ARCHIVE_TYPE_MODE')
            if m.isdir():
                directories.add(m.name)
                continue
            name = '.next/' + m.name.removeprefix('next/')
            require(name in outputs, 'E_ARCHIVE_UNEXPECTED')
            raw = t.extractfile(m).read()
            require(hashlib.sha256(raw).hexdigest() == outputs[name], 'E_OUTPUT_DIGEST')
            files[name] = raw
        require(set(files) == set(outputs), 'E_OUTPUT_MANIFEST')
        needed = {str(p) for name in names for p in PurePosixPath(name).parents if str(p) != '.'}
        # Exact admitted tar contains this empty SWC cache directory. It has no
        # runtime bytes and is not copied; no arbitrary empty dirs are accepted.
        require(directories <= needed | {'next/cache/swc/plugins/macos_aarch64_23.0.0'},
                'E_ARCHIVE_UNEXPECTED')
    require(files.get('.next/BUILD_ID', b'').decode().strip() == build_id, 'E_BUILD_ID')
    return files


def nft(files):
    references = set()
    traces = 0
    for name, raw in files.items():
        if name.endswith('.nft.json'):
            traces += 1
            doc = json.loads(raw, object_pairs_hook=provenance.unique_object)
            require(doc.get('version') == 1 and isinstance(doc.get('files'), list), 'E_NFT')
            for ref in doc['files']:
                require(isinstance(ref, str) and not PurePosixPath(ref).is_absolute()
                        and '\\' not in ref, 'E_NFT')
                n = posixpath.normpath(posixpath.join(posixpath.dirname(name), ref))
                relative(n)  # .. within a trace is normal; escaping the assembly is not.
                references.add(n)
    require(traces > 0 and references, 'E_NFT')
    required = json.loads(files['.next/required-server-files.json'])
    require(required['version'] == 1 and required['config']['distDir'] == '.next'
            and required['config'].get('output') is None, 'E_LAUNCH_CONTRACT')
    require(set(required['files']) <= files.keys(), 'E_NFT')
    return references, traces


def supplements(repo, source, references):
    names = SUPPORT | {n for n in source if n.startswith('public/')}
    names |= {n for n in references if not n.startswith(('.next/', 'node_modules/'))}
    require(names <= source.keys() and any(n.startswith('public/') for n in names), 'E_SOURCE')
    out = {}
    for name in sorted(names):
        relative(name)
        raw = iso.git(repo, 'show', WEB + ':' + name)
        require(hashlib.sha256(raw).hexdigest() == source[name], 'E_SOURCE')
        out[name] = raw
    return out


def dependency_files(inventory):
    """Materialize only the exact retained links, with independently pinned targets."""
    files = {}
    for name, row in inventory.items():
        relative(name)
        require(name.startswith('node_modules/'), 'E_DEPENDENCIES')
        if isinstance(row, str):
            require(re.fullmatch('[a-f0-9]{64}', row), 'E_DEPENDENCIES')
            files[name] = row
        else:
            require(isinstance(row, dict) and set(row) == {'link'}, 'E_DEPENDENCIES')
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), row['link']))
            relative(target)
            require(target.startswith('node_modules/') and isinstance(inventory.get(target), str),
                    'E_DEPENDENCY_LINK')
            files[name] = inventory[target]
    return files


def inventory(root):
    safe_absolute(root)
    iso.private_directory(root)
    result = {}
    for p in sorted(root.rglob('*')):
        s = p.lstat()
        require(not p.is_symlink() and s.st_uid == os.getuid(), 'E_FILE_TYPE')
        name = str(p.relative_to(root))
        relative(name)
        if stat.S_ISDIR(s.st_mode):
            require(stat.S_IMODE(s.st_mode) == 0o700, 'E_FILE_MODE')
        else:
            require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1
                    and stat.S_IMODE(s.st_mode) == 0o600, 'E_FILE_TYPE_MODE')
            require(not p.name.startswith('.env') and not p.name.lower().endswith(
                ('.pem', '.key', '.p12', '.pfx', '.kdbx'))
                and p.name not in ('credentials', '.npmrc', '.pypirc'), 'E_SECRET_FILE')
            # Scan credentials rather than hashes, WOFFs, native code or sample placeholders.
            if p.suffix in ('.json', '.js', '.cjs', '.mjs', '.ts', '.txt', '.ini', '.py'):
                data = p.read_bytes()
                known_literal = STATIC_SECRET_LITERALS.get(name) == hashlib.sha256(data).hexdigest()
                require(known_literal or (not re.search(
                    rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----', data)
                    and not re.search(rb'(?:postgres(?:ql)?://)[^\s/"\x27]+:[^\s/"\x27]+@', data)),
                    'E_SECRET_CONTENT')
            result[name] = sha(p)
    return result


def check_files(root, expected, references):
    actual = inventory(root)
    require(actual == expected, 'E_ASSEMBLY_FILES')
    require(references <= actual.keys(), 'E_NFT_COVERAGE')
    return actual


def target(observed):
    require(observed.get('os') == 'darwin' and observed.get('arch') == 'arm64', 'E_TARGET')
    require(observed.get('node') == 'v26.12.1' and observed.get('bun') == '1.4.4'
            and observed.get('next') == '16.1.7', 'E_NATIVE_IDENTITY')
    require(observed.get('sharp') == '0.34.5' and observed.get('vips') == '8.17.3'
            and observed.get('swc') == '16.1.7' and observed.get('sharp_png') is True
            and observed.get('swc_target') == 'aarch64-apple-darwin',
            'E_NATIVE_IDENTITY')


def sandbox(run, command, cwd, log, cache=False):
    """Whole child tree has no network; only this invocation may be written."""
    for n in ('home', 'tmp', 'cache'):
        mkdir(run / n)
    policy = ['(version 1)', '(allow default)', '(deny network*)', '(deny file-write*)',
        '(allow file-write* (subpath ' + json.dumps(str(run)) + ') (literal "/dev/null"))',
        '(deny file-read* (subpath "/Users/yincheng"))',
        '(allow file-read* (subpath ' + json.dumps(str(run.parent.parent)) + ')',
        ' (subpath "/Users/yincheng/.bun/bin")' + (
        ' (subpath "/Users/yincheng/.bun/install/cache")' if cache else '') + ')']
    # Node realpath() stats each ancestor. Permit metadata only, never home
    # file contents; the original development directories remain unreadable.
    policy.append('(allow file-read-metadata ' + ' '.join(
        '(literal ' + json.dumps(str(p)) + ')' for p in run.parents
        if str(p).startswith('/Users/yincheng')) + ')')
    profile = run / (log + '.sb')
    put(run, profile.name, ('\n'.join(policy) + '\n').encode())
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(run / 'home'), 'TMPDIR': str(run / 'tmp'),
           'XDG_CACHE_HOME': str(run / 'cache'), 'NODE_ENV': 'production',
           'NEXT_TELEMETRY_DISABLED': '1', 'BETTER_AUTH_TELEMETRY': '0',
           'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1'}
    with (run / log).open('xb') as out:
        p = subprocess.run(['/usr/bin/sandbox-exec', '-f', str(profile), *command],
            cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, timeout=240)
    (run / log).chmod(0o600)
    return p.returncode


def materialize_temporary_aliases(install, dependencies):
    """Replace only our just-installed, pinned .bin links, never arbitrary files.

    Validate every link before the first replacement. Retain this transformation
    separately from the original dependency evidence, which is never edited.
    """
    safe_absolute(install)
    require(install.is_relative_to(ROOT / 'tmp'), 'E_PATH')
    links = []
    for p in (install / 'node_modules').rglob('*'):
        if not p.is_symlink():
            continue
        name = str(p.relative_to(install))
        row = dependencies.get(name)
        require(p.lstat().st_uid == os.getuid() and isinstance(row, dict)
                and '/.bin/' in name and row == {'link': os.readlink(p)}, 'E_DEPENDENCY_LINK')
        target_path = p.resolve()
        require(target_path.is_relative_to(install / 'node_modules')
                and sha(target_path) == dependencies.get(str(target_path.relative_to(install))),
                'E_DEPENDENCY_LINK')
        links.append((p, target_path.read_bytes(), row))
    for p, raw, row in links:
        temporary = p.with_name(p.name + '.assembly-regular')
        with temporary.open('xb') as f:
            f.write(raw)
        temporary.chmod(0o600)
        require(p.is_symlink() and row == {'link': os.readlink(p)}, 'E_DEPENDENCY_LINK')
        os.replace(temporary, p)
    return [str(p.relative_to(install)) for p, _, _ in links]


def probe(run, assembly):
    code = """const sharp = require('sharp');
const swc = require('@next/swc-darwin-arm64');
sharp({create:{width:1,height:1,channels:4,background:'#000'}}).png().toBuffer()
.then(async b => { const c = await import(require('node:url').pathToFileURL(process.cwd()+'/next.config.mjs'));
if (Object.keys(c.default).length) throw Error('config');
console.log(JSON.stringify({os:process.platform,arch:process.arch,node:process.version,
next:require('next/package.json').version,sharp:require('sharp/package.json').version,
vips:sharp.versions.vips,swc:require('@next/swc-darwin-arm64/package.json').version,
swc_target:swc.getTargetTriple(),sharp_png:b.subarray(1,4).toString()==='PNG',config:'stock .next'}));
}).catch(()=>process.exit(1));"""
    require(sandbox(run, [NODE, '-e', code], assembly, 'native.log') == 0, 'E_NATIVE_IMPORT')
    lines = (run / 'native.log').read_text().splitlines()
    observed = json.loads(next(line for line in lines if line.startswith('{')))
    observed['bun'] = subprocess.check_output([BUN, '--version'], env={'HOME': str(run / 'home'),
        'PATH': '/usr/bin:/bin'}).decode().strip()
    target(observed)
    observed['node_executable_sha256'] = sha(Path(NODE).resolve())
    observed['bun_executable_sha256'] = sha(Path(BUN).resolve())
    return observed


def expected_web(repo, evidence):
    web = evidence / 'web'
    require(sha(web / 'web-next-output.tar.gz') == ARTIFACT, 'E_ARTIFACT_DIGEST')
    outputs = read(web / 'web-output-digests.json')
    files = archive_plan(web / 'web-next-output.tar.gz', outputs, BUILD)
    refs, traces = nft(files)
    source = read(web / 'web.source.json')['files']
    support = supplements(repo, source, refs)
    dependencies = read(web / 'web.dependencies.files.json')
    expected = outputs | {n: hashlib.sha256(b).hexdigest() for n, b in support.items()}
    expected |= dependency_files(dependencies)
    require(refs <= expected.keys(), 'E_NFT_COVERAGE')
    return expected, files, support, dependencies, refs, traces


def contract(observed):
    return {'design': 'stock Next.js production server', 'cwd': 'assembly root',
        'argv': [NODE, 'node_modules/next/dist/bin/next', 'start', '--hostname', '127.0.0.1',
                 '--port', '3100'], 'dist_dir': '.next', 'node': observed['node'],
        'environment': 'separately approved runtime configuration required; no dotenv',
        'executed': False, 'runtime': 'NOT VERIFIED', 'e2e': 'NOT VERIFIED'}


def manifest(expected, observed, refs, traces, source):
    body = {'schema_version': 1, 'kind': 'personai-web-runtime-assembly', 'profile': 'demo-local',
        'authorization': {'candidate_sha256': CANDIDATE, 'approval_sha256': APPROVAL},
        'web_source': WEB, 'build_id': BUILD, 'artifact_sha256': ARTIFACT,
        'public_config_fingerprint': FINGERPRINT, 'target': observed,
        'supplementary_sources': {n: hashlib.sha256(b).hexdigest() for n, b in source.items()},
        'dependency_evidence': 'v4-pinned web.dependencies.files.json; exact frozen offline install',
        'link_policy': '57 retained dependency links materialized as independently verified regular files',
        'secret_scan_static_literal_exceptions': STATIC_SECRET_LITERALS,
        'inventory': expected, 'inventory_digest': identity(expected),
        'nft': {'traces': traces, 'references': sorted(refs)}, 'launch_contract': contract(observed)}
    digest = identity(body)
    return body | {'assembly_digest': digest, 'assembly_id': 'web-demo-local-' + digest[:24]}


def verify_manifest(doc, expected, observed, refs, traces, support):
    require(doc == manifest(expected, observed, refs, traces, support), 'E_MANIFEST')


def assemble(repo, api_repo, evidence, api_evidence, public, run_id):
    require(re.fullmatch('[a-z0-9-]{1,80}', run_id), 'E_RUN_ID')
    _, status = preflight(repo, api_repo, evidence, api_evidence, public)
    os.umask(0o077)
    mkdir(ROOT)
    for role in ('web', 'api', 'manifests', 'tmp'):
        mkdir(ROOT / role)
    run = ROOT / 'tmp' / run_id
    require(not run.exists(), 'E_DESTINATION')
    mkdir(run)
    save(run, 'preflight.json', status)
    expected, files, support, dependencies, refs, traces = expected_web(repo, evidence)
    install = run / 'install'
    mkdir(install)
    for n in ('package.json', 'bun.lock'):
        put(install, n, support[n])
    # This is deliberately the same full install as the admitted builder; no pruning/resolution drift.
    code = sandbox(run, v3.INSTALL, install, 'install.log', cache=True)
    save(run, 'install-result.json', {'exit_code': code, 'command': v3.INSTALL, 'network': 'DENIED'})
    require(code == 0, 'E_OFFLINE_CACHE_MISSING')
    require(sha(install / 'bun.lock') == expected['bun.lock'], 'E_LOCK_CHANGED')
    actual = {}
    for p in sorted((install / 'node_modules').rglob('*')):
        name = str(p.relative_to(install))
        if p.is_symlink():
            actual[name] = {'link': os.readlink(p)}
            require(p.resolve().is_relative_to(install / 'node_modules'), 'E_DEPENDENCY_LINK')
        elif p.is_file():
            actual[name] = sha(p)
    # Bun may omit executable aliases under restrictive file modes. These are
    # not package payloads: permit only absent, historically pinned .bin links.
    # Materialize them directly from their independently verified target below.
    absent = set(dependencies) - set(actual)
    require(all(isinstance(dependencies[n], dict) and '/.bin/' in n for n in absent)
            and all(dependencies.get(n) == row for n, row in actual.items()),
            'E_DEPENDENCY_INVENTORY')
    dep_files = dependency_files(dependencies)
    save(run, 'dependency-comparison.json', {'entries': len(actual), 'all_payload_bytes_exact': True,
        'missing_pinned_bin_aliases_materialized': sorted(absent),
        'approved_inventory_sha256': sha(evidence / 'web/web.dependencies.files.json')})
    assembly = ROOT / 'web' / run_id
    require(not assembly.exists(), 'E_DESTINATION')
    mkdir(assembly)
    for name, raw in (files | support).items():
        put(assembly, name, raw)
    for name in dependencies:
        row = dependencies[name]
        target_name = (posixpath.normpath(posixpath.join(posixpath.dirname(name), row['link']))
                       if isinstance(row, dict) else name)
        require(sha(install / target_name) == dep_files[name], 'E_DEPENDENCY_INVENTORY')
        put(assembly, name, (install / target_name).read_bytes())
    save(run, 'temporary-alias-materialization.json',
         materialize_temporary_aliases(install, dependencies))
    check_files(assembly, expected, refs)
    observed = probe(run, assembly)
    doc = manifest(expected, observed, refs, traces, support)
    save(ROOT / 'manifests', run_id + '.web.json', doc)
    # Compare again after native/config imports, which must not write runtime files.
    check_files(assembly, expected, refs)
    return {'web': 'PASS (offline assembly only)', 'manifest': str(ROOT / 'manifests' / (run_id + '.web.json')),
        'assembly': str(assembly), 'assembly_digest': doc['assembly_digest'], 'assembly_id': doc['assembly_id'],
        'runtime': 'NOT VERIFIED', 'e2e': 'NOT VERIFIED'}


def main(argv=None):
    parser = provenance.SafeParser(description=__doc__)
    parser.add_argument('action', choices=('assemble', 'verify'))
    for n in ('web-repo', 'api-repo', 'evidence', 'api-evidence', 'public-evidence'):
        parser.add_argument('--' + n, type=Path, required=True)
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args(argv)
    try:
        require(re.fullmatch('[a-z0-9-]{1,80}', args.run_id), 'E_RUN_ID')
        if args.action == 'assemble':
            result = assemble(args.web_repo, args.api_repo, args.evidence, args.api_evidence,
                              args.public_evidence, args.run_id)
            print(json.dumps(result, indent=2))
        else:
            preflight(args.web_repo, args.api_repo, args.evidence, args.api_evidence, args.public_evidence)
            expected, _, support, _, refs, traces = expected_web(args.web_repo, args.evidence)
            assembly = ROOT / 'web' / args.run_id
            check_files(assembly, expected, refs)
            # A separate verifier invocation uses a new, exclusive scratch directory.
            run = Path(tempfile.mkdtemp(prefix=args.run_id + '-verify-', dir=ROOT / 'tmp'))
            run.chmod(0o700)
            observed = probe(run, assembly)
            verify_manifest(read(ROOT / 'manifests' / (args.run_id + '.web.json')),
                            expected, observed, refs, traces, support)
            print('OFFLINE WEB ASSEMBLY PASS\nRUNTIME NOT VERIFIED\nEND-TO-END NOT VERIFIED')
        return 0
    except Invalid as e:
        print('FAIL ' + e.code, file=sys.stderr)
    except Exception:
        # No input names, paths, environment values, package output or exception payloads.
        print('FAIL E_INPUT', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
