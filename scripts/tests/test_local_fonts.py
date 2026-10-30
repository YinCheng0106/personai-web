"""Pinned release fonts and real Next-config fail-closed checks; no downloads."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_build_isolation as isolation

REPO = Path(__file__).resolve().parents[2]
FONTS = REPO / 'public/fonts/geist'
HASHES = {
    'Geist-Variable.woff2': '2ffebe993e969069a9789d15164b7715d42491b5835516c5e3b935d5f81b05f1',
    'GeistMono-Variable.woff2': 'afaacc4c5fbba89d2ebf7a02dc4070208540874592a5504d57175782fe893101',
    'LICENSE.txt': '930853ee1daa68554d9e35c8a9175affb74f699fad9a5da6ee5ebe76379d9137',
    'OFL.txt': 'c683bfbcc7e087f5d37a54ef628f10387c451a83ddc459b151403a164ac46c90',
}
NODE = '/opt/homebrew/bin/node'


class LocalFontTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='personai-font-test-')
        self.addCleanup(self.temp.cleanup)
        self.fixture = Path(self.temp.name)
        self.copy_config(self.fixture)

    def copy_config(self, root):
        (root / 'scripts').mkdir()
        shutil.copyfile(REPO / 'next.config.mjs', root / 'next.config.mjs')
        shutil.copyfile(REPO / 'scripts/verify_local_fonts.mjs', root / 'scripts/verify_local_fonts.mjs')
        shutil.copytree(FONTS, root / 'public/fonts/geist')

    def config(self):
        return subprocess.run([NODE, str(self.fixture / 'next.config.mjs')],
                              env={'PATH': '/usr/bin:/bin', 'HOME': '/var/empty'},
                              capture_output=True, text=True)

    def rejected(self):
        result = self.config()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('E_LOCAL_FONT_INTEGRITY', result.stderr)

    def test_required_assets_and_recorded_hashes(self):
        manifest = json.loads((FONTS / 'manifest.json').read_text())
        self.assertEqual(set(manifest['files']), set(HASHES))
        self.assertEqual(manifest['release'], 'v1.7.2')
        self.assertEqual(manifest['commit'], 'a73329da8fc62afc917f796555202e4997f79b7c')
        for name, expected in HASHES.items():
            data = (FONTS / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), expected)
            self.assertEqual(manifest['files'][name]['sha256'], expected)
            self.assertEqual(manifest['files'][name]['bytes'], len(data))
            self.assertEqual(manifest['files'][name]['git_blob_sha1'],
                             hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest())

    def test_license_and_copyright_notices_are_shipped(self):
        for name, owner in [('LICENSE.txt', 'Vercel'), ('OFL.txt', 'The Geist Project Authors')]:
            text = (FONTS / name).read_text()
            self.assertIn(owner, text)
            self.assertIn('SIL OPEN FONT LICENSE Version 1.1', text)
            self.assertIn('TERMINATION', text)

    def test_layout_preserves_css_variables_weights_and_styles(self):
        layout = (REPO / 'src/app/layout.tsx').read_text()
        self.assertIn('import localFont from "next/font/local"', layout)
        for name in list(HASHES)[:2]:
            self.assertIn(f'src: "../../public/fonts/geist/{name}"', layout)
        for declaration in ['weight: "100 900"', 'style: "normal"', 'display: "swap"']:
            self.assertEqual(layout.count(declaration), 2)
        for variable in ['--font-sans', '--font-mono']:
            self.assertIn(f'variable: "{variable}"', layout)
        for class_name in ['fontMono.variable', 'geist.variable', '"font-sans"']:
            self.assertIn(class_name, layout)
        self.assertIn('--font-heading: var(--font-sans)', (REPO / 'src/app/globals.css').read_text())

    def test_release_font_imports_have_no_remote_acquisition(self):
        for path in (REPO / 'src').rglob('*'):
            if path.suffix in ('.ts', '.tsx', '.css'):
                text = path.read_text()
                self.assertNotIn('next/font/google', text, str(path))
                self.assertNotIn('fonts.googleapis.com', text, str(path))
                self.assertNotIn('fonts.gstatic.com', text, str(path))

    def test_actual_font_metadata_supports_normal_100_to_900(self):
        # Use the same font parser bundled in pinned Next, without adding a tool dependency.
        script = '''const fs=require('node:fs');
const mod=require('./node_modules/next/dist/compiled/@next/font/dist/fontkit').default;
const create=mod.default||mod;
const m=JSON.parse(fs.readFileSync('public/fonts/geist/manifest.json'));
for(const n of ['Geist-Variable.woff2','GeistMono-Variable.woff2']) {
 const f=create(fs.readFileSync('public/fonts/geist/'+n));
 const actual={family:f.familyName,version:f.version,axes:f.variationAxes,
 italic_angle:f.italicAngle,copyright:f.copyright,license:f.name.records.license.en,
 license_url:f.name.records.licenseURL.en};
 if(JSON.stringify(actual)!==JSON.stringify(m.files[n].font_metadata))throw Error('metadata drift');
 const a=f.variationAxes.wght;
 if(a.min!==100||a.max!==900||a.default!==400||f.italicAngle!==0)throw Error('axis drift');
 if(!f.hasGlyphForCodePoint(65))throw Error('missing Latin glyph');
}'''
        result = subprocess.run([NODE, '-e', script], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_direct_next_config_validates_assets(self):
        result = self.config()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_fonts_fail_closed(self):
        for name in list(HASHES)[:2]:
            path = self.fixture / 'public/fonts/geist' / name
            data = path.read_bytes()
            path.unlink()
            self.rejected()
            path.write_bytes(data)

    def test_corrupted_fonts_fail_closed(self):
        for name in list(HASHES)[:2]:
            path = self.fixture / 'public/fonts/geist' / name
            data = path.read_bytes()
            path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            self.rejected()
            path.write_bytes(data)

    def test_missing_or_corrupted_licenses_fail_closed(self):
        for name in ['LICENSE.txt', 'OFL.txt']:
            path = self.fixture / 'public/fonts/geist' / name
            data = path.read_bytes()
            path.unlink()
            self.rejected()
            path.write_bytes(b'changed')
            self.rejected()
            path.write_bytes(data)

    def test_manifest_cannot_omit_required_asset(self):
        path = self.fixture / 'public/fonts/geist/manifest.json'
        manifest = json.loads(path.read_text())
        del manifest['files']['Geist-Variable.woff2']
        path.write_text(json.dumps(manifest))
        self.rejected()

    def test_missing_or_invalid_manifest_fails_closed(self):
        path = self.fixture / 'public/fonts/geist/manifest.json'
        path.unlink()
        self.rejected()
        path.write_text('{')
        self.rejected()

    def test_symlink_asset_fails_closed(self):
        path = self.fixture / 'public/fonts/geist/Geist-Variable.woff2'
        path.unlink()
        path.symlink_to(FONTS / path.name)
        self.rejected()

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS build sandbox required')
    def test_offline_invocation_cannot_acquire_font_from_network(self):
        root, token = isolation.create_workspace()
        self.addCleanup(lambda: shutil.rmtree(root) if root.exists() else None)
        source = root / 'fixture'
        source.mkdir()
        self.copy_config(source)
        probe = source / 'network.mjs'
        probe.write_text('''import './next.config.mjs';
for(const url of ['https://fonts.googleapis.com/css2?family=Geist:wght@100..900',
'https://raw.githubusercontent.com/vercel/geist-font/a73329da8fc62afc917f796555202e4997f79b7c/OFL.txt']) {
 let blocked=false;
 try {await fetch(url,{signal:AbortSignal.timeout(5000)})} catch(e) {
  blocked=true;if(e.name==='TimeoutError')throw e;
 }
 if(!blocked)throw Error('font network acquisition succeeded');
}
''')
        code = isolation.run_sandbox(root, token, [NODE, str(probe)], source,
                                     isolation.build_environment(root, 'web'), root / 'network.log')
        self.assertEqual(code, 0, (root / 'network.log').read_text())


if __name__ == '__main__':
    unittest.main()
