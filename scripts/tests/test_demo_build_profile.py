"""Real Next loader controls for the isolated local profile; no application imports."""
import json
from pathlib import Path
import shutil
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_build_isolation as isolation
import demo_build_profile as profiles


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.root, self.token = isolation.create_workspace()
        self.cwd = self.root / 'cwd'
        self.cwd.mkdir()
        self.addCleanup(shutil.rmtree, self.root)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox required')
    def test_actual_next_loader_observer_accepts_and_rejects_inputs(self):
        import shutil
        web = Path(__file__).resolve().parents[2]
        loader = web / 'node_modules/@next/env/dist/index.js'
        self.assertTrue(loader.is_file(), 'installed Next env loader required')
        target = self.cwd / 'node_modules/@next/env/dist'
        target.mkdir(parents=True)
        shutil.copyfile(loader, target / 'index.js')
        shutil.copyfile(loader.parents[1] / 'package.json', target.parent / 'package.json')
        hook = self.root / 'scripts/observer.cjs'
        hook.parent.mkdir()
        (self.root / 'config').mkdir()
        shutil.copyfile(profiles.CONFIG, self.root / 'config/demo-build-profiles.v4.json')
        shutil.copyfile(web / 'scripts/demo_next_env_observer_v4.cjs', hook)
        receipts = self.root / 'env-receipts'
        receipts.mkdir(mode=0o700)
        for case in ('valid', 'public', 'port', 'scheme', 'dotenv', 'secret', 'jwt', 'quick-tunnel', 'unknown'):
            with self.subTest(case=case):
                env = profiles.build_environment(self.root, 'demo-local')
                env['PERSONAI_BUILD_PROFILE'] = 'demo-local'
                if case == 'public':
                    env.update(isolation.PUBLIC | isolation.AUTH)
                if case == 'port':
                    env['NEXT_PUBLIC_API_BASE'] = 'http://127.0.0.1:8101'
                if case == 'scheme':
                    env['NEXT_PUBLIC_WS_BASE'] = 'wss://127.0.0.1:8100'
                if case == 'unknown':
                    env['PERSONAI_BUILD_PROFILE'] = 'unknown'
                env['NODE_OPTIONS'] = '--require=' + str(hook)
                env['PERSONAI_BUILD_ENV_RECEIPTS'] = str(receipts)
                if case == 'dotenv':
                    (self.cwd / '.env.production').write_text('UNEXPECTED=value\n')
                if case == 'secret':
                    env['BETTER_AUTH_SECRET'] = 'synthetic-rejection-fixture-only'
                if case == 'jwt':
                    env['AUTH_AUDIENCE'] = 'incorrect'
                if case == 'quick-tunnel':
                    env['OLD_ORIGIN'] = 'https://old.trycloudflare.com'
                code = isolation.run_sandbox(self.root, self.token,
                    ['/opt/homebrew/bin/node', '-e', "require('@next/env').loadEnvConfig(process.cwd(), false)"],
                    self.cwd, env, self.root / (case + '.log'))
                self.assertEqual(code == 0, case == 'valid', (self.root / (case + '.log')).read_text())
                if case == 'dotenv':
                    (self.cwd / '.env.production').unlink()
        records = [json.loads(p.read_text()) for p in receipts.iterdir()]
        self.assertEqual(sum(r['valid'] for r in records), 1)


if __name__ == '__main__':
    unittest.main()
