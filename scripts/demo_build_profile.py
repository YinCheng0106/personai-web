#!/usr/bin/env python3
"""v4 exact build profiles. Contracts only; no runtime provisioning."""
from pathlib import Path
import demo_build_isolation as isolation
import demo_provenance as v1
from demo_build_evidence import require

CONFIG = Path(__file__).resolve().parents[1] / 'config/demo-build-profiles.v4.json'


def contract(profile):
    data = v1.read_json(CONFIG)
    require(type(data) is dict and set(data) == {'schema_version', 'profiles'}
            and type(data['schema_version']) is int and data['schema_version'] == 4
            and set(data['profiles']) == {'demo-local', 'demo-public'}, 'E_SCHEMA_VERSION')
    require(profile in data['profiles'], 'E_PROFILE')
    value = data['profiles'][profile]
    require(set(value) == {'public_config', 'server_contract', 'planned_database'}, 'E_PROFILE')
    return value


def public_config(profile, candidate, approved):
    expected = contract(profile)['public_config']
    require(candidate == approved == expected, 'E_CONFIG_APPROVAL')
    return expected


def check_effective_environment(profile, actual, loaded_files):
    value = contract(profile)
    public, auth = value['public_config'], value['server_contract']
    require(not loaded_files, 'E_DOTENV_LOADED')
    require(all(actual.get(k) == v for k, v in (public | auth).items()), 'E_EFFECTIVE_ENV')
    require(not any('trycloudflare.com' in str(v).lower() for v in actual.values()), 'E_QUICK_TUNNEL')
    require(not any(k in actual for k in ('DATABASE_URL', 'BETTER_AUTH_SECRET',
            'BETTER_AUTH_SECRETS', 'AUTH_SECRET')), 'E_PRIVATE_INPUT')
    require(not any(k.startswith(('PG', 'NEXT_PUBLIC_')) and k not in public for k in actual),
            'E_UNEXPECTED_INPUT')
    return {'public': public, 'auth': auth, 'loaded_env_files': [],
            'private_inputs': 'ABSENT; runtime admission remains BLOCKED',
            'database_target': 'NOT CONFIGURED; planned 127.0.0.1:55433/personai_demo_release unprovisioned'}


def build_environment(root, profile):
    value = contract(profile)
    return isolation.build_environment(root, 'api') | value['public_config'] | value['server_contract'] | {
        'NODE_ENV': 'production', 'NEXT_TELEMETRY_DISABLED': '1', 'BETTER_AUTH_TELEMETRY': '0'}
