#!/usr/bin/env python3
"""Inspect existing metadata/index cache only; never download or import the API.

Run with the explicitly selected CPython 3.12. pip's vendored packaging is a
tooling dependency, not a source of implicitly installed runtime packages.
An incomplete wheelhouse/metadata proof is a non-installable lock proposal.
"""
from __future__ import annotations

import ast
import email
import gzip
import hashlib
import json
from pathlib import Path
import platform
import re
import sys
import sysconfig
import tomllib
import zipfile
from urllib.parse import urlsplit

from pip._vendor.packaging.markers import default_environment
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.specifiers import SpecifierSet
from pip._vendor.packaging.tags import sys_tags
from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename

import demo_runtime_assembly as assembly

require = assembly.require
API_WHEEL = 'aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f'


def metadata(raw):
    m = email.message_from_bytes(raw)
    return {'name': canonicalize_name(m['Name']), 'version': m['Version'],
        'requires_python': m.get('Requires-Python', ''),
        'requires_dist': m.get_all('Requires-Dist', []), 'metadata_sha256': hashlib.sha256(raw).hexdigest()}


def source_requirements(repo, wheel):
    project = tomllib.loads(assembly.iso.git(repo, 'show', assembly.API + ':pyproject.toml').decode())['project']
    with zipfile.ZipFile(wheel) as z:
        node = metadata(z.read('personai_api-0.0.1.dist-info/METADATA'))
    def normalized(raw):
        r = Requirement(raw)
        return canonicalize_name(r.name), tuple(sorted(r.extras)), str(r.specifier), str(r.marker), r.url
    require(sorted(map(normalized, project['dependencies'])) == sorted(map(normalized, node['requires_dist']))
            and project['requires-python'] == node['requires_python'], 'E_SOURCE_REQUIREMENTS')
    return len(node['requires_dist'])


def closure(nodes, root, env):
    """Propagate extras to a fixed point and evaluate each edge for the target."""
    extras = {root: set()}
    edges = []
    changed = True
    while changed:
        changed = False
        edges = []
        for name, selected in list(extras.items()):
            require(name in nodes, 'E_METADATA_MISSING')
            node = nodes[name]
            require(SpecifierSet(node['requires_python']).contains(env['python_full_version']),
                    'E_PYTHON_COMPATIBILITY')
            for raw in node['requires_dist']:
                req = Requirement(raw)
                if req.marker and not any(req.marker.evaluate(env | {'extra': e}) for e in selected | {''}):
                    continue
                child = canonicalize_name(req.name)
                require(req.url is None and child in nodes, 'E_METADATA_MISSING')
                require(req.specifier.contains(nodes[child]['version']), 'E_DEPENDENCY_CONFLICT')
                edges.append({'from': name, 'to': child, 'requirement': raw,
                              'pinned_version': nodes[child]['version']})
                if child not in extras:
                    extras[child] = set(req.extras)
                    changed = True
                elif not set(req.extras) <= extras[child]:
                    extras[child] |= set(req.extras)
                    changed = True
    return extras, sorted(edges, key=lambda e: (e['from'], e['to'], e['requirement']))


def wheel_record(name, version, index, tags):
    options = []
    rank = {tag: i for i, tag in enumerate(tags)}
    for row in index.get('files', []):
        try:
            n, v, _, wt = parse_wheel_filename(row['filename'])
        except ValueError:
            continue
        if n != name or str(v) != version or not wt.intersection(rank) or row.get('yanked'):
            continue
        if row.get('requires-python') and not SpecifierSet(row['requires-python']).contains('3.12.13'):
            continue
        u = urlsplit(row['url'])
        require(u.scheme == 'https' and u.hostname == 'files.pythonhosted.org'
                and not u.username and not u.password and not u.query and not u.fragment,
                'E_PACKAGE_SOURCE')
        digest = row['hashes']['sha256']
        require(re.fullmatch('[a-f0-9]{64}', digest), 'E_WHEEL_HASH')
        options.append((min(rank[t] for t in wt if t in rank), row['filename'], {
            'filename': row['filename'], 'sha256': digest, 'url': row['url'],
            'tags': sorted(str(t) for t in wt), 'requires_python': row.get('requires-python'),
            'index_metadata_hash': row.get('core-metadata') or row.get('data-dist-info-metadata')}))
    require(bool(options), 'E_WHEEL_INDEX_MISSING')
    return sorted(options, key=lambda o: (o[0], o[1]))[0][2]


def validate_lock(lock, supported):
    require(lock['schema_version'] == 1 and lock['target']['version'] == '3.12.13'
            and lock['target']['machine'] == 'arm64' and lock['target']['system'] == 'Darwin', 'E_TARGET')
    nodes = lock['packages']
    require(nodes and len({n['name'] for n in nodes}) == len(nodes), 'E_LOCK')
    names = {n['name']: n for n in nodes}
    for n in nodes:
        require(re.fullmatch('[a-z0-9][a-z0-9.-]*', n['name']) and isinstance(n['version'], str)
                and not any(c in n['version'] for c in '<>=* '), 'E_UNPINNED')
        w = n['wheel']
        require(re.fullmatch('[a-f0-9]{64}', w['sha256']), 'E_WHEEL_HASH')
        require(bool(set(w['tags']) & set(supported)), 'E_WHEEL_TAG')
        wn, wv, _, _ = parse_wheel_filename(w['filename'])
        require(wn == n['name'] and str(wv) == n['version'], 'E_WHEEL_IDENTITY')
    env = lock['marker_environment']
    extras, edges = closure(names, 'personai-api', env)
    require(set(extras) == set(names) and edges == lock['relationships'], 'E_UNPINNED')
    return True


def verify_wheelhouse(lock, root, supported):
    validate_lock(lock, supported)
    missing = []
    expected = {n['wheel']['filename'] for n in lock['packages']}
    require(set(p.name for p in root.iterdir()) <= expected, 'E_WHEEL_UNEXPECTED')
    for n in lock['packages']:
        p = root / n['wheel']['filename']
        if not p.exists():
            missing.append(n['name'])
            continue
        require(not p.is_symlink() and assembly.sha(p) == n['wheel']['sha256'], 'E_WHEEL_HASH')
    require(not missing, 'E_WHEELHOUSE_INCOMPLETE')
    return True


def inspect(wheel, baseline, cache, destination):
    require(sys.version_info[:3] == (3, 12, 13) and platform.machine() == 'arm64'
            and platform.system() == 'Darwin', 'E_TARGET')
    require(assembly.sha(wheel) == API_WHEEL, 'E_ARTIFACT_DIGEST')
    require(not destination.exists(), 'E_DESTINATION')
    assembly.mkdir(destination)
    tags = list(sys_tags())
    nodes, raw_metadata = {}, {}
    for f in baseline.glob('*.dist-info/METADATA'):
        raw = f.read_bytes()
        row = metadata(raw)
        require(row['name'] not in nodes, 'E_METADATA_DUPLICATE')
        nodes[row['name']] = row
        raw_metadata[row['name']] = raw
    with zipfile.ZipFile(wheel) as z:
        m = [n for n in z.namelist() if n.endswith('.dist-info/METADATA')]
        require(len(m) == 1, 'E_WHEEL_IDENTITY')
        raw = z.read(m[0])
        nodes['personai-api'] = metadata(raw)
        raw_metadata['personai-api'] = raw
    env = default_environment()
    extras, relationships = closure(nodes, 'personai-api', env)
    indices, bodies = {}, {}
    for f in cache.rglob('*.body'):
        raw = f.read_bytes()
        if raw.startswith(b'\x1f\x8b'):
            doc = json.loads(gzip.decompress(raw))
            if isinstance(doc, dict) and 'name' in doc and 'files' in doc:
                name = canonicalize_name(doc['name'])
                require(name not in indices, 'E_INDEX_DUPLICATE')
                indices[name] = (doc, f)
        elif raw.startswith(b'PK'):
            bodies[hashlib.sha256(raw).hexdigest()] = f
    packages, missing, metadata_unproven = [], [], []
    house = destination / 'wheelhouse'
    assembly.mkdir(house)
    for name in sorted(extras):
        node = nodes[name].copy()
        node['extras'] = sorted(extras[name])
        node['version_policy'] = 'retain observed PersonAI development environment version; no upgrades'
        assembly.put(destination, 'metadata/' + name + '.METADATA', raw_metadata[name])
        if name == 'personai-api':
            chosen = {'filename': wheel.name, 'sha256': API_WHEEL, 'url': None,
                'source': 'approved exact-source local wheel', 'tags': ['py3-none-any'],
                'requires_python': node['requires_python'],
                'index_metadata_hash': {'sha256': node['metadata_sha256']}}
            body = wheel
        else:
            require(name in indices, 'E_WHEEL_INDEX_MISSING')
            index, path = indices[name]
            assembly.put(destination, 'indices/' + name + '.json.gz', path.read_bytes())
            chosen = wheel_record(name, node['version'], index, tags)
            chosen['index_cache_sha256'] = assembly.sha(path)
            chosen['source'] = 'retained local PyPI Simple API cache; unsigned, not freshly fetched'
            body = bodies.get(chosen['sha256'])
        node['wheel'] = chosen
        mdhash = chosen.get('index_metadata_hash')
        proof = isinstance(mdhash, dict) and mdhash.get('sha256') == node['metadata_sha256']
        node['target_wheel_metadata_matches_cached_index'] = proof
        if not proof:
            metadata_unproven.append(name)
        if body:
            require(assembly.sha(body) == chosen['sha256'], 'E_WHEEL_HASH')
            with zipfile.ZipFile(body) as z:
                ms = [n for n in z.namelist() if n.endswith('.dist-info/METADATA')]
                require(len(ms) == 1 and hashlib.sha256(z.read(ms[0])).hexdigest()
                        == node['metadata_sha256'], 'E_METADATA_MISMATCH')
            assembly.put(house, chosen['filename'], body.read_bytes())
            node['wheel_available'] = True
        else:
            node['wheel_available'] = False
            missing.append({'name': name, 'version': node['version'], **chosen})
        packages.append(node)
    target = {'version': platform.python_version(), 'system': platform.system(),
        'machine': platform.machine(), 'executable': str(Path(sys.executable).resolve()),
        'executable_sha256': assembly.sha(Path(sys.executable).resolve()),
        'soabi': sysconfig.get_config_var('SOABI'), 'platform': sysconfig.get_platform(),
        'supported_tags': [str(t) for t in tags]}
    lock = {'schema_version': 1, 'profile': 'demo-local', 'api_source': assembly.API,
        'api_wheel_sha256': API_WHEEL, 'target': target, 'marker_environment': env,
        'status': 'REVIEWED LOCK; WHEELHOUSE BLOCKED' if missing or metadata_unproven else 'REVIEWED LOCK',
        'baseline': str(baseline), 'packages': packages, 'relationships': relationships,
        'trust': 'Version baseline is static installed metadata, not an approved runtime or binary source. '
                 'Wheel hashes/URLs are retained cached PyPI index claims; no remote authenticity assertion. '
                 'Install requires independently retained reviewed lock digest plus complete matching wheel bytes.',
        'metadata_unproven': metadata_unproven}
    validate_lock(lock, target['supported_tags'])
    assembly.save(destination, 'dependency-lock.json', lock)
    lines = ['# Complete exact closure. Install only after wheelhouse/metadata gates pass.']
    lines += [n['name'] + ('[' + ','.join(n['extras']) + ']' if n['extras'] else '')
              + '==' + n['version'] + ' --hash=sha256:' + n['wheel']['sha256'] for n in packages]
    assembly.put(destination, 'requirements.lock', ('\n'.join(lines) + '\n').encode())
    result = {'lock_sha256': assembly.sha(destination / 'dependency-lock.json'),
        'requirements_sha256': assembly.sha(destination / 'requirements.lock'),
        'packages': len(packages), 'relationships': len(relationships),
        'available': len(packages) - len(missing), 'missing': missing,
        'metadata_unproven': metadata_unproven,
        'wheelhouse': 'BLOCKED' if missing or metadata_unproven else 'COMPLETE',
        'venv': 'NOT CREATED', 'pip_check': 'NOT RUN', 'native_imports': 'NOT RUN',
        'acquisition_proposal': 'Only listed exact wheel URLs/filenames/hashes, binary-only; separate approval. '
            'Verify bytes against this reviewed lock before offline hash-enforced install. No registry resolution.'}
    assembly.save(destination, 'wheelhouse-status.json', result)
    return result


def verify_preserved(destination, lock_digest, wheel):
    """Read-only verification against a *separately retained reviewed* lock hash.

    Returns availability; never fills missing files or resolves new versions.
    No inventory generated by inspect() authorizes itself.
    """
    require(assembly.sha(destination / 'dependency-lock.json') == lock_digest, 'E_LOCK_AUTHORIZATION')
    require(assembly.sha(wheel) == API_WHEEL, 'E_ARTIFACT_DIGEST')
    lock = assembly.read(destination / 'dependency-lock.json')
    supported = [str(t) for t in sys_tags()]
    validate_lock(lock, supported)
    require(sys.version_info[:3] == (3, 12, 13) and platform.machine() == 'arm64'
            and sysconfig.get_config_var('SOABI') == lock['target']['soabi']
            and assembly.sha(Path(sys.executable).resolve()) == lock['target']['executable_sha256'],
            'E_TARGET')
    with zipfile.ZipFile(wheel) as z:
        raw = z.read('personai_api-0.0.1.dist-info/METADATA')
    for n in lock['packages']:
        m = destination / ('metadata/' + n['name'] + '.METADATA')
        require(metadata(m.read_bytes()) == {k: n[k] for k in metadata(m.read_bytes())}, 'E_METADATA')
        w = n['wheel']
        if n['name'] == 'personai-api':
            require(m.read_bytes() == raw, 'E_METADATA')
        else:
            index_path = destination / ('indices/' + n['name'] + '.json.gz')
            require(assembly.sha(index_path) == w['index_cache_sha256'], 'E_INDEX')
            index = json.loads(gzip.decompress(index_path.read_bytes()))
            selected = wheel_record(n['name'], n['version'], index, list(sys_tags()))
            require(all(w[k] == v for k, v in selected.items()), 'E_INDEX')
        require(w['index_metadata_hash']['sha256'] == n['metadata_sha256'], 'E_METADATA')
    try:
        verify_wheelhouse(lock, destination / 'wheelhouse', supported)
    except assembly.Invalid as e:
        require(e.code == 'E_WHEELHOUSE_INCOMPLETE', e.code)
        return 'BLOCKED (incomplete offline wheelhouse)'
    return 'PASS (complete offline inputs; installation not performed)'


def migration(repo, source_manifest, destination):
    require(not destination.exists(), 'E_DESTINATION')
    assembly.mkdir(destination)
    # Only migration inputs and statically imported model/config support; never main/router code.
    names = {n for n in source_manifest if n.startswith('alembic/')} | {'alembic.ini'}
    names |= {'src/personai_api/' + n for n in ('__init__.py', '__about__.py', 'database.py',
                                               'config.py', 'db_models.py')}
    files, chain = {}, {}
    for name in sorted(names):
        raw = assembly.iso.git(repo, 'show', assembly.API + ':' + name)
        require(hashlib.sha256(raw).hexdigest() == source_manifest.get(name), 'E_SOURCE')
        if name.startswith('alembic/versions/') and name.endswith('.py'):
            values = {}
            for node in ast.parse(raw).body:
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and t.id in ('revision', 'down_revision'):
                            values[t.id] = ast.literal_eval(node.value)
            require(values['revision'] not in chain, 'E_MIGRATION')
            chain[values['revision']] = values['down_revision']
        assembly.put(destination, name, raw)
        files[name] = source_manifest[name]
    require(chain == {'0001': None, '0002': '0001', '0003': '0002', '0004': '0003'}, 'E_MIGRATION')
    return {'schema_version': 1, 'api_source': assembly.API, 'head': '0004', 'chain': chain,
        'files': files, 'bundle_digest': assembly.identity(files), 'status': 'PASS (static input bundle only)',
        'execution': 'NONE; no Alembic invocation or database connection',
        'separation': 'Exact ini prepends src. Later migrator must use separately reviewed config with '
            'no development src, isolated wheel venv and migrator-only credentials. Runtime credentials '
            'must not have DDL privileges. Exact env.py imports database/config/models; do not execute '
            'until reviewed configuration and DB authorization exist. Bundle is not a runnable migrator.'}


def main(argv=None):
    parser = assembly.provenance.SafeParser(description=__doc__)
    for n in ('wheel', 'destination', 'api-repo', 'api-source-manifest'):
        parser.add_argument('--' + n, type=Path, required=True)
    for n in ('baseline-metadata', 'pip-cache'):
        parser.add_argument('--' + n, type=Path)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--review', type=Path, default=Path(__file__).resolve().parents[1]
                        / 'config/demo-runtime-assembly-review.v1.json')
    args = parser.parse_args(argv)
    try:
        for p in vars(args).values():
            if isinstance(p, Path):
                assembly.safe_absolute(p)
        # Revalidate the exact source manifest against Git rather than trusting local metadata.
        source = v3_source(args.api_source_manifest, args.api_repo)
        source_requirements(args.api_repo, args.wheel)
        if args.verify:
            review = assembly.read(args.review)
            result = verify_preserved(args.destination, review['api_lock_sha256'], args.wheel)
            require(assembly.sha(args.destination / 'requirements.lock') == review['api_requirements_sha256'],
                    'E_LOCK_AUTHORIZATION')
            require(assembly.sha(args.destination / 'migration-manifest.json')
                    == review['migration_manifest_sha256'], 'E_MIGRATION')
            bundle = assembly.read(args.destination / 'migration-manifest.json')
            require(bundle['api_source'] == assembly.API and bundle['head'] == '0004'
                    and assembly.identity(bundle['files']) == review['migration_bundle_digest']
                    and all(source.get(n) == d for n, d in bundle['files'].items()), 'E_MIGRATION')
            assembly.check_files(args.destination / 'migration-inputs', bundle['files'], set())
            print(result + '\nMIGRATION INPUTS PASS (static only)\nRUNTIME NOT VERIFIED')
            return 2 if result.startswith('BLOCKED') else 0
        require(args.baseline_metadata is not None and args.pip_cache is not None, 'E_INPUT')
        result = inspect(args.wheel, args.baseline_metadata, args.pip_cache, args.destination)
        bundle = migration(args.api_repo, source, args.destination / 'migration-inputs')
        assembly.save(args.destination, 'migration-manifest.json', bundle)
        print(json.dumps({k: v for k, v in result.items() if k != 'missing'}, indent=2))
        return 2 if result['wheelhouse'] == 'BLOCKED' else 0
    except assembly.Invalid as e:
        print('FAIL ' + e.code, file=sys.stderr)
    except Exception:
        print('FAIL E_INPUT', file=sys.stderr)
    return 1


def v3_source(path, repo):
    return assembly.v3.source_manifest(path, repo, assembly.API)


if __name__ == '__main__':
    raise SystemExit(main())
