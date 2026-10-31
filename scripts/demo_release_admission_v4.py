#!/usr/bin/env python3
"""v4 explicit-profile admission, unsigned local build evidence only.

v1/v2/v3 semantics and historical approvals remain unchanged.
"""
from pathlib import Path
import csv
import json
import sys
import tarfile
import zipfile
import demo_build_evidence as v2
import demo_build_isolation as isolation
import demo_build_profile as profiles
import demo_provenance as v1
import demo_release_admission as v3
from demo_release_admission import checked, git, sha, source_manifest, web_contents, wheel_contents

SCHEMA = Path(__file__).with_name('demo_release_admission.schema.v4.json')
LIMITATION = v3.LIMITATION
COMMANDS = v3.COMMANDS
INSTALL = v3.INSTALL
TOOL_FILES = v3.TOOL_FILES + ('demo_release_admission_v4.py',
    'demo_release_admission.schema.v4.json', 'demo_build_profile.py',
    'demo_next_env_observer_v4.cjs', 'demo_local_build.py')
require = v2.require


def verify(candidate_path, approval_path, roots, repos, profile, tool_repo=None):
    selected = profiles.contract(profile)
    approval = v1.read_json(approval_path)
    schema = v1.read_json(SCHEMA)
    v2.shape(approval, schema['x-approval'])
    require(sha(candidate_path) == approval['candidate_sha256'], 'E_CANDIDATE_DIGEST')
    candidate = v1.read_json(candidate_path)
    v2.shape(candidate, schema)
    require(candidate['profile'] == approval['profile'] == profile, 'E_PROFILE')
    for key in ('server_contract', 'planned_database'):
        require(candidate[key] == approval[key] == selected[key], 'E_PROFILE_CONTRACT')
    require(candidate['gate'] == 'COMPLETE', 'E_PARTIAL_CANDIDATE')
    require(candidate['tooling_revision'] == approval['tooling_revision'], 'E_TOOLING_REVISION')
    for name in TOOL_FILES:
        require((Path(__file__).parent / name).read_bytes() == git(
            tool_repo or Path(__file__).resolve().parents[1], 'show',
            approval['tooling_revision'] + ':scripts/' + name), 'E_TOOLING_REVISION')
    require(profiles.CONFIG.read_bytes() == git(tool_repo or Path(__file__).resolve().parents[1],
        'show', approval['tooling_revision'] + ':config/demo-build-profiles.v4.json'), 'E_TOOLING_REVISION')
    profiles.public_config(profile, candidate['public_config'], approval['public_config'])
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
            require(build['receipt_format'] == 'web-2c1'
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
            require(receipt.get('profile') == profile and receipt.get('tooling_revision')
                    == approval['tooling_revision'], 'E_PROFILE')
            require(receipt.get('environment') == profiles.check_effective_environment(
                profile, selected['public_config'] | selected['server_contract'], []), 'E_EFFECTIVE_ENV')
            profiles.public_config(profile, receipt['environment']['public'], approval['public_config'])
            require(build['next_build_id'] == receipt.get('build_id'), 'E_BUILD_ID')
            if profile == 'demo-local':
                require(build['next_build_id'] != 'Ep8oiZ87kpf2OwMzBaHxL'
                        and build['artifact_sha256'] != 'sha256:734991f733b2fac8b903900228444990d900a53b3421b210c8bf70a3f6f71c33',
                        'E_LOCAL_CANDIDATE')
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
                            and o.get('publicAndAuth') == selected['public_config'] | selected['server_contract']
                            and o.get('profile') == profile for o in observations),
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
    parser.add_argument('--profile', required=True)
    for name in ('candidate', 'approval', 'web-evidence-root', 'api-evidence-root', 'web-repo', 'api-repo'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        statuses = verify(args.candidate, args.approval,
                          {'web': args.web_evidence_root, 'api': args.api_evidence_root},
                          {'web': args.web_repo, 'api': args.api_repo}, args.profile)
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
