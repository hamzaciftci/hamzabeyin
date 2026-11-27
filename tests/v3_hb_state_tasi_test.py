"""HamzaBeyin scripts/hb_state_tasi.py: runtime state moves to a new folder without data loss.

A source install puts state in folder A; the script copies it to B, reinstalls against B and repoints
the global Claude bridge that pointed at A. Folder A is left untouched as a fallback.
"""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from v3_package_helpers import clean_environ, isolated_env  # noqa: E402

spec = importlib.util.spec_from_file_location('hb_state_tasi', ROOT / 'scripts/hb_state_tasi.py')
tasi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tasi)


class StateTasiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / 'home'
        self.env = isolated_env(self.home)
        patcher = clean_environ(**self.env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.vault = base / 'vault'
        self.vault.mkdir()
        (self.vault / 'notes').mkdir()
        (self.vault / 'notes' / 'kurgu.md').write_text('# Kurgu\n\nkanarya-icerik\n', encoding='utf-8')
        self.old = base / 'eski-state'
        self.new = base / 'yeni-state'
        self.run_ok([ROOT / 'scripts/install_v3.py', '--vault', self.vault, '--state', self.old, '--version', '3.15.100'])
        self.run_ok([self.vault / 'beyin.py', 'sync', '--json'], cwd=self.vault)

    def run_ok(self, args, cwd=None):
        result = subprocess.run([sys.executable, *map(str, args)], cwd=str(cwd or ROOT), env=self.env,
                                capture_output=True, text=True, encoding='utf-8', timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result.stdout

    def pin(self):
        return Path(json.loads((self.vault / '.beyin-runtime.json').read_text(encoding='utf-8'))['state'])

    def test_plan_changes_nothing(self):
        report = tasi.tasi(self.vault, self.new, home=self.home, kaynaktan=True)
        self.assertEqual(report['status'], 'plan')
        self.assertFalse(self.new.exists())
        self.assertEqual(tasi._key(self.pin()), tasi._key(self.old))

    def test_move_repoints_runtime_hooks_and_bridge_and_keeps_old_state(self):
        self.run_ok([self.vault / 'beyin.py', 'bridge', '--harness', 'claude', '--install',
                     '--project-root', self.vault.parent], cwd=self.vault)
        before = (self.old / 'memory.sqlite3').read_bytes()
        report = tasi.tasi(self.vault, self.new, home=self.home, apply=True, kaynaktan=True)
        self.assertEqual(report['status'], 'tasindi', report)
        self.assertEqual(report['kopya']['sqlite_butunluk'], 'ok')
        self.assertEqual(tasi._key(self.pin()), tasi._key(self.new))
        # The vault's own hooks and the global bridge now name the new state, never the old one.
        # Paths compare after symlink resolution (macOS /var -> /private/var); the old one never remains.
        local = (self.vault / '.claude' / 'settings.local.json').read_text(encoding='utf-8')
        for old_form in {str(self.old), os.path.realpath(self.old)}:
            self.assertNotIn(old_form, tasi.decode_command(local))
            self.assertNotIn(old_form.replace('\\', '\\\\'), local)
        bridge = tasi.bridge_commands(self.home / '.claude' / 'settings.json')
        self.assertTrue(bridge)
        states = {tasi._key(s) for c in bridge for s in tasi._arguments(c, '--state')}
        self.assertEqual(states, {tasi._key(self.new)}, bridge)
        self.assertEqual([b['status'] for b in report['kopruler']], ['kuruldu'])
        # The old folder is untouched; the copied index still answers queries.
        self.assertEqual((self.old / 'memory.sqlite3').read_bytes(), before)
        out = json.loads(self.run_ok([self.vault / 'beyin.py', 'context', 'kanarya-icerik', '--json'], cwd=self.vault))
        self.assertIn('notes/kurgu.md', {r.get('source') for r in out['records']})

    def test_refusals(self):
        for bad, needle in ((self.vault / 'state', 'ic ice'), (self.old / 'alt', 'ic ice'),
                            (Path(self.tmp.name) / 'OneDrive' / 's', 'senkron')):
            with self.subTest(bad=bad):
                with self.assertRaises(tasi.TasimaHatasi) as caught:
                    tasi.tasi(self.vault, bad, home=self.home)
                self.assertIn(needle, str(caught.exception))
        self.new.mkdir()
        (self.new / 'x').write_text('dolu', encoding='utf-8')
        with self.assertRaises(tasi.TasimaHatasi):
            tasi.tasi(self.vault, self.new, home=self.home)

    def test_source_must_match_the_installed_version_unless_overridden(self):
        # The vault was installed as 3.15.100; this checkout's VERSION is newer and/or the tree is dirty.
        if (ROOT / 'VERSION').read_text(encoding='utf-8').strip() == '3.15.100':
            self.skipTest('checkout VERSION equals the fixture version')
        with self.assertRaises(tasi.TasimaHatasi) as caught:
            tasi.tasi(self.vault, self.new, home=self.home)
        self.assertIn('kurulu surum', str(caught.exception))
        report = tasi.tasi(self.vault, self.new, home=self.home, kaynaktan=True)
        self.assertTrue(report['kaynak_uyarisi'])

    def test_failed_install_leaves_no_half_copy(self):
        with unittest.mock.patch.object(tasi, 'run_installer', side_effect=tasi.TasimaHatasi('kurgu kurulum hatasi')):
            with self.assertRaises(tasi.TasimaHatasi):
                tasi.tasi(self.vault, self.new, home=self.home, apply=True, kaynaktan=True)
        self.assertFalse(self.new.exists())
        self.assertEqual(tasi._key(self.pin()), tasi._key(self.old))

    def test_bridge_owned_by_another_state_is_left_alone(self):
        other = Path(self.tmp.name) / 'baska-state'
        settings = self.home / '.claude'
        settings.mkdir(parents=True, exist_ok=True)
        command = "python beyin_v3_bridge.py --vault x --state '" + str(other) + "' --project-root '" + str(self.vault) + "'"
        (settings / 'settings.json').write_text(json.dumps({'hooks': {'SessionStart': [{'hooks': [
            {'type': 'command', 'command': command}]}]}}), encoding='utf-8')
        plan = tasi.bridge_plan(self.home, self.old)
        self.assertEqual([(p['harness'], p['eylem']) for p in plan], [('claude', 'atlandi')])


if __name__ == '__main__':
    unittest.main()
