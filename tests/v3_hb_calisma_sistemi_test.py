"""`beyin.py hb calisma-sistemi` ve `hb doktor` calisma sistemi ozeti.

Her test kendi gecici vault/state/HOME klasorunu kullanir; gercek Claude Code / Codex ayarlarina dokunmaz.
"""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / 'tests'))
from v3_package_helpers import clean_environ, isolated_env  # noqa: E402

spec = importlib.util.spec_from_file_location('beyin_v3_cli_hb_calisma_test', ROOT / 'scripts/beyin_v3.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import beyin_v3_hamzabeyin as hb  # noqa: E402
import beyin_v3_worksystem as ws  # noqa: E402


class CalismaSistemiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / 'home'
        # Istemci ve sahiplik kaydi kokleri HOME'dan once bu degiskenlere bakar: gelistiricinin kabugunda
        # tanimliysa gercek dizinlere yazilmasin diye hepsi gecici HOME altina sabitlenir.
        env = clean_environ(**isolated_env(self.home), CLAUDE_CONFIG_DIR=str(self.home / '.claude'),
                            CODEX_HOME=str(self.home / '.codex'), HAMZABEYIN_HOME=str(self.home / '.hamzabeyin'),
                            XDG_DATA_HOME=str(self.home / '.local' / 'share'))
        env.start()
        self.addCleanup(env.stop)
        self.vault = self.make_vault('vault')
        self.state = base / 'state'

    def make_vault(self, name):
        vault = Path(self.tmp.name) / name
        vault.mkdir()
        (vault / 'beyin.py').write_bytes(b'# kurgu vault\n')
        return vault

    def run_hb(self, *args, vault=None):
        return cli.main(['--vault', str(vault or self.vault), '--state', str(self.state), '--json', 'hb',
                         *map(str, args)], return_result=True)

    def hb(self, *args, code=0, vault=None):
        result, actual = self.run_hb(*args, vault=vault)
        self.assertEqual(actual, code, result)
        return result

    def doktor(self, vault=None):
        expected = 1 if hb.cihaz_kontrol(vault or self.vault, self.state)['sorunlar'] else 0
        return self.hb('doktor', code=expected, vault=vault)

    def skill(self, client='.claude'):
        return self.home / client / 'skills' / 'hamza-goal' / 'SKILL.md'

    def cs_uyarilari(self, result):
        return [u for u in result['uyarilar'] if u.startswith('calisma-sistemi: ')]

    def test_plan_and_unapplied_kur_write_nothing(self):
        plan = self.hb('calisma-sistemi', 'plan')
        self.assertFalse(plan['apply'])
        self.assertTrue(any(a['result'] == 'ekle' for a in plan['actions']))
        self.hb('calisma-sistemi', 'kur')
        self.assertFalse(self.skill().exists())
        self.assertFalse((self.home / '.codex').exists())
        self.assertFalse(Path(self.hb('calisma-sistemi', 'durum', code=1)['manifest']).exists())

    def test_kur_durum_doktor_kaldir_roundtrip(self):
        self.hb('calisma-sistemi', 'kur', '--uygula')
        self.assertTrue(self.skill().is_file())
        self.assertTrue(self.skill('.codex').is_file())
        durum = self.hb('calisma-sistemi', 'durum')
        self.assertEqual(durum['problems'], [])
        self.assertEqual(Path(durum['vault']), self.vault.resolve())
        doktor = self.doktor()
        self.assertTrue(doktor['calisma_sistemi']['kurulu'])
        self.assertEqual(doktor['calisma_sistemi']['surum'], ws.SYSTEM_VERSION)
        self.assertEqual(self.cs_uyarilari(doktor), [])
        claude_md = self.home / '.claude' / 'CLAUDE.md'
        claude_md.write_bytes(b'# kendi kurallarim\n' + claude_md.read_bytes())
        kaldir = self.hb('calisma-sistemi', 'kaldir', '--uygula')
        self.assertTrue(kaldir['apply'])
        self.assertFalse(self.skill().exists())
        self.assertFalse(self.skill('.codex').exists())
        self.assertEqual(claude_md.read_bytes(), b'# kendi kurallarim\n')
        self.assertFalse((self.home / '.codex' / 'AGENTS.md').exists())
        self.assertFalse(self.hb('calisma-sistemi', 'durum', code=1)['installed'])

    def test_single_client_option(self):
        self.hb('calisma-sistemi', 'kur', '--istemci', 'codex', '--uygula')
        self.assertTrue(self.skill('.codex').is_file())
        self.assertFalse(self.skill().exists())

    def test_drift_is_a_doktor_warning_not_a_failure(self):
        self.hb('calisma-sistemi', 'kur', '--uygula')
        self.skill().write_bytes(self.skill().read_bytes() + b'\nelle eklenen satir\n')
        durum = self.hb('calisma-sistemi', 'durum', code=1)
        self.assertTrue(any('degismis' in p for p in durum['problems']))
        doktor = self.doktor()  # doktor cikis kodu yalniz kendi sorunlarina bagli
        self.assertTrue(any('degismis' in u for u in self.cs_uyarilari(doktor)), doktor['uyarilar'])
        self.assertEqual(doktor['calisma_sistemi']['sorun_sayisi'], 1)
        # Elle degistirilmis dosyanin uzerine kur yazmaz, cakisma raporlar.
        self.hb('calisma-sistemi', 'kur', '--uygula', code=1)
        self.assertIn(b'elle eklenen satir', self.skill().read_bytes())

    def test_not_installed_adds_no_doktor_warning(self):
        doktor = self.doktor()
        self.assertFalse(doktor['calisma_sistemi']['kurulu'])
        self.assertEqual(self.cs_uyarilari(doktor), [])

    def test_corrupt_manifest_does_not_break_doktor(self):
        manifest = Path(self.hb('calisma-sistemi', 'durum', code=1)['manifest'])
        manifest.parent.mkdir(parents=True)
        manifest.write_bytes(b'{bozuk')
        doktor = self.doktor()
        self.assertIsNone(doktor['calisma_sistemi']['kurulu'])
        self.assertTrue(any('durum okunamadi' in u for u in self.cs_uyarilari(doktor)), doktor['uyarilar'])

    def test_install_for_another_vault_is_reported(self):
        other = self.make_vault('baska-vault')
        self.hb('calisma-sistemi', 'kur', '--uygula', vault=other)
        doktor = self.doktor()
        self.assertTrue(any('baska bir vault icin kurulu' in u for u in self.cs_uyarilari(doktor)), doktor['uyarilar'])

    def test_version_warning_names_the_hb_command(self):
        self.hb('calisma-sistemi', 'kur', '--uygula')
        manifest = Path(self.hb('calisma-sistemi', 'durum')['manifest'])
        data = json.loads(manifest.read_text(encoding='utf-8'))
        data['version'] = '0.0.1'
        manifest.write_text(json.dumps(data), encoding='utf-8')
        uyarilar = ' '.join(self.cs_uyarilari(self.doktor()))
        self.assertIn('hb calisma-sistemi kur --uygula', uyarilar)
        self.assertNotIn('install --apply', uyarilar)

    def test_os_error_becomes_a_prefixed_hb_error(self):
        from unittest.mock import patch
        with patch.object(ws, 'install', side_effect=PermissionError('erisim engellendi')):
            result, code = self.run_hb('calisma-sistemi', 'kur', '--uygula')
        self.assertEqual(code, 1, result)
        self.assertIn('calisma-sistemi: erisim engellendi', json.dumps(result, ensure_ascii=False))

    def test_many_problems_are_capped_in_doktor(self):
        self.hb('calisma-sistemi', 'kur', '--uygula')
        for path in (self.home / '.claude' / 'skills').glob('hamza-*/SKILL.md'):
            path.unlink()
        uyarilar = self.cs_uyarilari(self.doktor())
        self.assertEqual(len(uyarilar), 11)
        self.assertIn('sorun daha: hb calisma-sistemi durum', uyarilar[-1])

    def test_proje_bagla_and_kaldir(self):
        project = Path(self.tmp.name) / 'proje'
        project.mkdir()
        preview = self.hb('calisma-sistemi', 'proje-bagla', project, '--proje', 'kuzey-panel')
        self.assertFalse(preview['apply'])
        self.assertFalse((project / 'AGENTS.md').exists())
        self.hb('calisma-sistemi', 'proje-bagla', project, '--proje', 'kuzey-panel', '--uygula')
        self.assertIn('kuzey-panel', (project / 'AGENTS.md').read_text(encoding='utf-8'))
        self.assertTrue((project / 'CLAUDE.md').read_text(encoding='utf-8').startswith('@AGENTS.md'))
        self.hb('calisma-sistemi', 'proje-bagla', project, '--proje', 'kuzey-panel', '--kaldir', '--uygula')
        self.assertEqual(sorted(p.name for p in project.iterdir()), [])

    def test_invalid_project_id_and_non_vault_are_rejected(self):
        project = Path(self.tmp.name) / 'proje'
        project.mkdir()
        result, code = self.run_hb('calisma-sistemi', 'proje-bagla', project, '--proje', 'Kuzey Panel')
        self.assertEqual(code, 2, result)  # argparse: gecersiz kimlik
        self.assertFalse((project / 'AGENTS.md').exists())
        bare = Path(self.tmp.name) / 'bos'
        bare.mkdir()
        result, code = self.run_hb('calisma-sistemi', 'kur', '--uygula', vault=bare)
        self.assertEqual(code, 1, result)
        self.assertIn('calisma-sistemi: vault', json.dumps(result, ensure_ascii=False))
        self.assertFalse(self.skill().exists())


if __name__ == '__main__':
    unittest.main()
