"""HamzaBeyin scripts/hb_mac_kurulum.sh: second-device setup, end to end, on macOS and Linux.

Device 1 installs a vault, writes a note and pushes it to a local bare repository with `hb senkron`.
Device 2 (its own HOME) runs the setup script against that repository and must end with the same
note, its own runtime pin and a clean `hb cihaz kontrol`. Windows is skipped: the script targets
POSIX shells, and `bash` on Windows may be WSL rather than the test's interpreter.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from v3_package_helpers import isolated_env  # noqa: E402

SCRIPT = ROOT / 'scripts' / 'hb_mac_kurulum.sh'
BASH = os.environ.get('HB_BASH') or shutil.which('bash')  # HB_BASH: Git Bash for a local Windows run


@unittest.skipIf((sys.platform == 'win32' and not os.environ.get('HB_BASH')) or BASH is None
                 or shutil.which('git') is None,
                 'POSIX shell and git required')
class MacKurulumTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.remote = self.base / 'vault-remote.git'
        subprocess.run(['git', 'init', '--bare', '-q', '-b', 'main', str(self.remote)], check=True)

    def env(self, name):
        env = isolated_env(self.base / name)
        env['PATH'] = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get('PATH', os.defpath)])
        env['PYTHON'] = sys.executable
        env.setdefault('GIT_CONFIG_NOSYSTEM', '1')
        return env

    def run_cmd(self, args, env, cwd=None, code=0):
        result = subprocess.run([str(a) for a in args], cwd=str(cwd or ROOT), env=env, capture_output=True,
                                text=True, encoding='utf-8', timeout=600)
        self.assertEqual(result.returncode, code, result.stdout[-3000:] + result.stderr[-3000:])
        return result.stdout

    def first_device(self):
        env = self.env('cihaz1')
        vault = self.base / 'cihaz1-vault'
        vault.mkdir()
        self.run_cmd([sys.executable, ROOT / 'scripts/install_v3.py', '--vault', vault, '--version', '3.15.100'], env)
        (vault / 'notes').mkdir(exist_ok=True)
        (vault / 'notes' / 'kurgu.md').write_text('# Kurgu\n\nikinci cihaza gidecek not\n', encoding='utf-8')
        self.run_cmd([sys.executable, 'beyin.py', 'hb', 'senkron', 'kur', '--uzak', self.remote], env, cwd=vault)
        self.run_cmd([sys.executable, 'beyin.py', 'hb', 'senkron'], env, cwd=vault)
        return vault

    def test_second_device_gets_the_vault_and_its_own_runtime(self):
        self.first_device()
        env = self.env('cihaz2')
        vault = self.base / 'cihaz2-vault'
        out = self.run_cmd([BASH, SCRIPT, '--uzak', self.remote, '--vault', vault, '--kaynak', ROOT,
                            '--kaynak-guncelleme-yok', '--uzak-surumu-al'], env)
        self.assertIn('6/6', out)
        self.assertEqual((vault / 'notes' / 'kurgu.md').read_text(encoding='utf-8'),
                         '# Kurgu\n\nikinci cihaza gidecek not\n')
        pin = json.loads((vault / '.beyin-runtime.json').read_text(encoding='utf-8'))
        self.assertTrue(Path(pin['state']).is_dir())
        self.assertFalse(Path(pin['state']).is_relative_to(vault))
        kontrol = json.loads(self.run_cmd([sys.executable, 'beyin.py', 'hb', 'cihaz', 'kontrol'], env, cwd=vault))
        self.assertEqual(kontrol['sorunlar'], [])
        # Rerunning is safe: nothing to review, nothing lost.
        self.run_cmd([BASH, SCRIPT, '--uzak', self.remote, '--vault', vault, '--kaynak', ROOT,
                      '--kaynak-guncelleme-yok'], env)
        self.assertTrue((vault / 'notes' / 'kurgu.md').is_file())

    def test_refuses_a_vault_inside_a_sync_folder_and_requires_a_remote(self):
        env = self.env('cihaz3')
        result = subprocess.run([BASH, str(SCRIPT), '--uzak', str(self.remote), '--vault',
                                 str(self.base / 'Library' / 'CloudStorage' / 'OneDrive' / 'v'), '--kaynak', str(ROOT),
                                 '--kaynak-guncelleme-yok'], env=env, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1)
        self.assertIn('senkron klasorunde', result.stderr)
        result = subprocess.run([BASH, str(SCRIPT)], env=env, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1)
        self.assertIn('--uzak', result.stderr)


if __name__ == '__main__':
    unittest.main()
