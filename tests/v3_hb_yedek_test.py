"""HamzaBeyin yedek, sizinti taramasi ve private git senkronu (`beyin.py hb yedek|sizinti-tara|senkron`).

Yalniz kurgusal adlar. Senkron testleri yerel bir bare depoyu uzak depo olarak kullanir; iki calisma
agaci iki cihazi temsil eder. Ag erisimi yoktur; gh cagrisi taklit edilir.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / 'tests'))
from v3_package_helpers import isolated_env  # noqa: E402

spec = importlib.util.spec_from_file_location('beyin_v3_cli_hb_yedek_test', ROOT / 'scripts/beyin_v3.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import beyin_v3_hamzabeyin as hb  # noqa: E402

GIT = shutil.which('git')


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / 'home'
        env = isolated_env(self.home)
        if GIT:
            env['PATH'] = os.pathsep.join([str(Path(GIT).parent), env['PATH']])
        env['GIT_CONFIG_NOSYSTEM'] = '1'
        # Fully cleared: an inherited Git Bash MSYSTEM with the isolated PATH crashes git fetch on Windows.
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.vault = self.base / 'vault'
        self.vault.mkdir()
        self.state = self.base / 'state'

    def hb(self, *args, code=0, vault=None, state=None):
        result, actual = cli.main(['--vault', str(vault or self.vault), '--state', str(state or self.state), '--json', 'hb',
                                   *map(str, args)], return_result=True)
        self.assertEqual(actual, code, result)
        return result

    def fail_hb(self, *args, contains=None, vault=None, state=None):
        result, code = cli.main(['--vault', str(vault or self.vault), '--state', str(state or self.state), '--json', 'hb',
                                 *map(str, args)], return_result=True)
        self.assertNotEqual(code, 0, result)
        if contains:
            self.assertIn(contains, json.dumps(result, ensure_ascii=False))
        return result


class YedekTest(Fixture):
    def setUp(self):
        super().setUp()
        self.hb('firma', 'ekle', 'kurgu-yedek', '--ad', 'Kurgu Yedek', '--tur', 'kendi')
        (self.vault / 'notes').mkdir(exist_ok=True)
        (self.vault / 'notes/turkce-ğüşiöç.md').write_text('Türkçe içerik\n', encoding='utf-8')
        (self.vault / '.obsidian').mkdir()
        (self.vault / '.obsidian/workspace.json').write_text('{"cache": true}', encoding='utf-8')
        (self.vault / '.obsidian/app.json').write_text('{}', encoding='utf-8')
        (self.vault / '.git').mkdir()
        (self.vault / '.git/config.json').write_text('{}', encoding='utf-8')
        (self.vault / 'resim.png').write_bytes(b'\x89PNG')
        self.hedef = self.base / 'yedekler'

    def test_backup_verify_restore_round_trip_keeps_hashes(self):
        result = self.hb('yedek', 'al', '--hedef', self.hedef)
        archive = Path(result['zip'])
        self.assertTrue(archive.is_file())
        self.assertTrue(result['sqlite'])
        with zipfile.ZipFile(archive) as z:
            names = set(z.namelist())
            manifest = json.loads(z.read('manifest.json'))
        self.assertIn('vault/notes/turkce-ğüşiöç.md', names)
        self.assertIn('vault/.hamzabeyin.json', names)
        self.assertIn('vault/.obsidian/app.json', names)
        self.assertIn('state/memory.sqlite3', names)
        for excluded in ('vault/.obsidian/workspace.json', 'vault/.git/config.json', 'vault/resim.png'):
            self.assertNotIn(excluded, names)
        self.assertFalse(any('.beyin-note-write' in n for n in names))
        self.assertEqual(set(manifest['dosyalar']), names - {'manifest.json'})
        dogrula = self.hb('yedek', 'dogrula', archive)
        self.assertEqual((dogrula['status'], dogrula['hatalar'], dogrula['sqlite_butunluk']), ('ok', [], True))
        restored, state_copy = self.base / 'geri', self.base / 'geri-durum'
        result = self.hb('yedek', 'geri-yukle', archive, '--hedef', restored, '--durum-hedef', state_copy)
        self.assertEqual(result['dosya_sayisi'], len(manifest['dosyalar']))
        for name, info in manifest['dosyalar'].items():
            top, rest = name.split('/', 1)
            path = (restored if top == 'vault' else state_copy) / rest
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), info['sha256'], name)
        original = self.vault / 'notes/turkce-ğüşiöç.md'
        self.assertEqual((restored / 'notes/turkce-ğüşiöç.md').read_bytes(), original.read_bytes())
        connection = sqlite3.connect(state_copy / 'memory.sqlite3')
        try:
            self.assertGreater(connection.execute('SELECT COUNT(*) FROM records').fetchone()[0], 0)
        finally:
            connection.close()
        liste = self.hb('yedek', 'liste', '--hedef', self.hedef)
        self.assertEqual(liste['sayi'], 1)

    def test_default_target_and_retention(self):
        first = self.hb('yedek', 'al')
        self.assertEqual(Path(first['zip']).parent.resolve(), hb.varsayilan_yedek_klasoru().resolve())
        if sys.platform == 'win32':  # never under %LOCALAPPDATA%: MSIX apps virtualize new folders there
            self.assertEqual(hb.hamzabeyin_kok(), self.home / '.hamzabeyin')
        from datetime import datetime
        for second in range(3):
            hb.yedek_al(self.vault, self.state, self.hedef, tut=2, now=datetime(2026, 1, 1, 10, 0, second))
        self.assertEqual(sorted(p.name for p in self.hedef.glob('*.zip')),
                         ['hamzabeyin-yedek-20260101-100001.zip', 'hamzabeyin-yedek-20260101-100002.zip'])
        self.fail_hb('yedek', 'al', '--hedef', self.hedef, '--tut', '0', contains='en az 1')

    def test_refuses_vault_and_sync_folder_targets(self):
        self.fail_hb('yedek', 'al', '--hedef', self.vault / 'yedek', contains='vault icinde')
        for folder in ('OneDrive/yedek', 'Dropbox/yedek', 'Google Drive/yedek'):
            self.fail_hb('yedek', 'al', '--hedef', self.base / folder, contains='senkron klasorunde')
        self.assertFalse((self.vault / 'yedek').exists())

    def test_restore_refuses_existing_targets_and_tampered_archives(self):
        archive = Path(self.hb('yedek', 'al', '--hedef', self.hedef)['zip'])
        dolu = self.base / 'dolu'
        dolu.mkdir()
        (dolu / 'not.md').write_text('mevcut', encoding='utf-8')
        self.fail_hb('yedek', 'geri-yukle', archive, '--hedef', dolu, contains='bos degil')
        self.assertEqual((dolu / 'not.md').read_text(encoding='utf-8'), 'mevcut')
        self.fail_hb('yedek', 'geri-yukle', archive, '--hedef', self.vault, contains='bos degil')
        tampered = self.base / 'bozuk.zip'
        with zipfile.ZipFile(archive) as source, zipfile.ZipFile(tampered, 'w') as target:
            for item in source.infolist():
                data = source.read(item)
                if item.filename == 'vault/notes/turkce-ğüşiöç.md':
                    data = b'degistirildi'
                target.writestr(item, data)
        self.assertEqual(self.hb('yedek', 'dogrula', tampered, code=1)['status'], 'bozuk')
        self.fail_hb('yedek', 'geri-yukle', tampered, '--hedef', self.base / 'yeni', contains='dogrulanamadi')
        self.assertFalse((self.base / 'yeni').exists())

    def test_zip_slip_entries_are_refused(self):
        evil = self.base / 'kaygan.zip'
        payload = b'kotu'
        digest = hashlib.sha256(payload).hexdigest()
        for name in ('vault/../../disari.md', '../disari.md', '/mutlak.md', 'vault/C:/x.md', 'baska/x.md'):
            with zipfile.ZipFile(evil, 'w') as z:
                z.writestr(name, payload)
                z.writestr('manifest.json', json.dumps({'schema': 1, 'dosyalar': {name: {'sha256': digest, 'boyut': 4}}}))
            report = hb.yedek_dogrula(evil)
            self.assertEqual(report['status'], 'bozuk', name)
            self.assertTrue(any(h['hata'] == 'guvensiz yol' for h in report['hatalar']), name)
            target = self.base / ('hedef-' + hashlib.md5(name.encode()).hexdigest())
            with self.assertRaises(hb.HbHatasi):
                hb.yedek_geri_yukle(evil, target)
        self.assertFalse((self.base / 'disari.md').exists())
        self.assertFalse(Path(self.tmp.name).parent.joinpath('disari.md').exists())


class SizintiTest(Fixture):
    # Built at runtime so the public-repo leak guard never sees a real-looking address in this file.
    EMAIL = 'kisi' + '@' + 'kurgu-sirket.com.tr'

    def test_scan_hits_and_misses(self):
        for scanner in (hb.scan, hb._scan_yerel):
            with self.subTest(scanner=scanner.__name__):
                self.check_scanner(scanner)

    def check_scanner(self, scanner):
        repo = self.base / ('repo-' + scanner.__name__)
        (repo / 'docs').mkdir(parents=True)
        (repo / '.git').mkdir()
        (repo / '.git/x.txt').write_text(self.EMAIL, encoding='utf-8')
        (repo / 'docs/temiz.md').write_text('noreply@anthropic.com ve test@example.com\nornek@alan.test\n', encoding='utf-8')
        (repo / 'docs/kirli.md').write_text(
            'iletisim: ' + self.EMAIL + '\nanahtar ghp_' + 'A' * 36 + '\n'
            'Müşteri ZEYTİNYAĞI Holding toplantısı\n'
            'izinli satir zeytinyağı hb-sizinti: izinli\n', encoding='utf-8')
        (repo / 'ikili.bin').write_bytes(b'\0\0' + self.EMAIL.encode())
        hits = scanner(repo, ['zeytinyağı holding'])
        self.assertEqual(sorted((h['dosya'], h['satir'], h['tur']) for h in hits),
                         [('docs/kirli.md', 1, 'email'), ('docs/kirli.md', 2, 'github-token'), ('docs/kirli.md', 3, 'local-word')])
        self.assertFalse(any('kurgu-sirket' in h['eslesme'] or 'AAAA' * 3 in h['eslesme'] for h in hits))
        self.assertEqual(scanner(repo / 'docs/temiz.md', ['zeytinyağı']), [])

    def test_command_reads_local_word_list_and_sets_exit_code(self):
        repo = self.base / 'repo'
        repo.mkdir()
        (repo / 'a.md').write_text('Kurgu Kisi Soyadi burada\n', encoding='utf-8')
        clean = self.hb('sizinti-tara', '--yol', repo)
        self.assertEqual((clean['status'], clean['kelime_listesi']), ('temiz', False))
        words = self.home / '.config' / 'hamzabeyin' / hb.SIZINTI_KELIMELERI  # default, as scripts/hb_sizinti_kontrol.py
        self.assertIn(words, hb.sizinti_kelime_yollari())
        words.parent.mkdir(parents=True, exist_ok=True)
        words.write_text('# yorum\nkisi soyadi\n', encoding='utf-8')
        dirty = self.hb('sizinti-tara', '--yol', repo, code=1)
        self.assertEqual((dirty['status'], dirty['bulgu_sayisi']), ('bulgu', 1))
        self.assertNotIn('soyadi', json.dumps(dirty))
        self.assertFalse(words.resolve().is_relative_to(ROOT.resolve()))
        other = self.base / 'kelimeler.txt'
        other.write_text('burada\n', encoding='utf-8')
        self.assertEqual(self.hb('sizinti-tara', '--yol', repo, '--kelimeler', other, code=1)['bulgu_sayisi'], 1)
        self.fail_hb('sizinti-tara', '--yol', repo, '--kelimeler', self.base / 'yok.txt', contains='bulunamadi')

    def test_default_path_is_the_source_repo_not_the_vault(self):
        self.assertEqual(hb.kaynak_depo(), ROOT.resolve())


@unittest.skipUnless(GIT, 'git gerekli')
class SenkronTest(Fixture):
    def setUp(self):
        super().setUp()
        self.remote = self.base / 'uzak.git'
        subprocess.run([GIT, 'init', '--bare', '--quiet', '-b', 'main', str(self.remote)], check=True, capture_output=True)
        self.vault_b = self.base / 'vault-b'
        self.vault_b.mkdir()
        self.state_b = self.base / 'state-b'
        self.git_a = self.base / 'yerel-a' / 'vault.git'
        self.git_b = self.base / 'yerel-b' / 'vault.git'

    def kur(self, vault, state, git_dir):
        return self.hb('senkron', 'kur', '--uzak', self.remote, '--git-dir', git_dir, vault=vault, state=state)

    def write(self, vault, name, text):
        path = vault / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='')

    def test_two_devices_sync_through_private_remote(self):
        self.write(self.vault, 'notes/ortak.md', 'Cihaz A notu\n')
        self.write(self.vault, '.beyin-runtime.json', '{"state": "C:/makine-a"}')
        self.write(self.vault, 'daily/v3/2026-11-24.md', 'uretilmis')
        self.write(self.vault, 'knowledge/v3/outcomes.md', 'uretilmis')
        self.write(self.vault, 'knowledge/v3/selftest.json', '[]')
        self.write(self.vault, '.claude/scripts/beyin_v3.py', '# runtime')
        self.write(self.vault, '.obsidian/workspace.json', '{}')
        self.write(self.vault, '.beyin-note-write/writer.lock', '')
        # macOS/Linux launchers carry machine paths (CI found these pushed to the second device).
        for launcher in ('Beyni Güncelle.sh', 'Beyni Güncelle.command', 'Beyni Güncelle.desktop'):
            self.write(self.vault, launcher, '#!/bin/sh' + chr(10))
        result = self.kur(self.vault, self.state, self.git_a)
        self.assertEqual(result['gizlilik'], 'yerel')
        self.assertFalse((self.vault / '.git').exists())
        self.assertFalse((self.vault / '.gitignore').exists())
        exclude = (self.git_a / 'info/exclude').read_text(encoding='utf-8')
        for pattern in ('.beyin-runtime.json', '.claude/scripts/', '.beyin-note-write/', '/daily/v3/', '**/.ham/'):
            self.assertIn(pattern, exclude)
        run = self.hb('senkron')
        self.assertIn('gonderildi', run['adimlar'])
        self.assertIn(run['indeks']['status'], ('succeeded', 'degraded'))
        tracked = subprocess.run([GIT, '--git-dir', str(self.remote), 'ls-tree', '-r', '--name-only', 'main'],
                                 capture_output=True, text=True, check=True).stdout.split()
        self.assertIn('notes/ortak.md', tracked)
        self.assertIn('knowledge/v3/selftest.json', tracked)
        for private in ('.beyin-runtime.json', 'daily/v3/2026-11-24.md', 'knowledge/v3/outcomes.md',
                        '.claude/scripts/beyin_v3.py', '.obsidian/workspace.json', '.beyin-note-write/writer.lock',
                        'Beyni Güncelle.sh', 'Beyni Güncelle.command', 'Beyni Güncelle.desktop'):
            self.assertNotIn(private, tracked)
        log = subprocess.run([GIT, '--git-dir', str(self.remote), 'log', '-1', '--format=%s', 'main'],
                             capture_output=True, text=True, check=True).stdout
        self.assertTrue(log.startswith('hb: '))
        # Device B: empty vault, its own git dir; the files arrive without touching local ones.
        self.write(self.vault_b, 'notes/sadece-b.md', 'B yerel\n')
        result = self.kur(self.vault_b, self.state_b, self.git_b)
        self.assertTrue(result['uzak_dal_var'])
        self.assertEqual((self.vault_b / 'notes/ortak.md').read_text(encoding='utf-8'), 'Cihaz A notu\n')
        self.assertEqual((self.vault_b / 'notes/sadece-b.md').read_text(encoding='utf-8'), 'B yerel\n')
        self.hb('senkron', vault=self.vault_b, state=self.state_b)
        self.write(self.vault_b, 'notes/ortak.md', 'Cihaz A notu\nB ekledi\n')
        self.hb('senkron', vault=self.vault_b, state=self.state_b)
        self.hb('senkron')
        self.assertEqual((self.vault / 'notes/sadece-b.md').read_text(encoding='utf-8'), 'B yerel\n')
        self.assertEqual((self.vault / 'notes/ortak.md').read_text(encoding='utf-8'), 'Cihaz A notu\nB ekledi\n')
        durum = self.hb('senkron', 'durum')
        self.assertEqual((durum['degisen_sayisi'], durum['ileride'], durum['geride']), (0, 0, 0))
        # An older install's info/exclude is refreshed by every run, not only by `kur`.
        (self.git_a / 'info/exclude').write_text('# eski' + chr(10), encoding='utf-8')
        self.hb('senkron')
        self.assertIn('/Beyni Güncelle.sh', (self.git_a / 'info/exclude').read_text(encoding='utf-8'))

    def test_second_device_differing_files_need_review(self):
        self.write(self.vault, 'CLAUDE.md', 'Kullanici talimatlari\n')
        self.kur(self.vault, self.state, self.git_a)
        self.hb('senkron')
        self.write(self.vault_b, 'CLAUDE.md', 'Kurulum sablonu\n')  # a fresh install on device B
        result = self.kur(self.vault_b, self.state_b, self.git_b)
        self.assertEqual(result['yerel_farkli_dosyalar'], ['CLAUDE.md'])
        self.assertEqual((self.vault_b / 'CLAUDE.md').read_text(encoding='utf-8'), 'Kurulum sablonu\n')
        blocked = self.hb('senkron', code=3, vault=self.vault_b, state=self.state_b)
        self.assertEqual((blocked['status'], blocked['yerel_farkli_dosyalar']), ('inceleme', ['CLAUDE.md']))
        # Choosing the remote version clears the review without any flag.
        subprocess.run([GIT, '--git-dir', str(self.git_b), '--work-tree', str(self.vault_b), 'checkout', '--', 'CLAUDE.md'],
                       check=True, capture_output=True)
        done = self.hb('senkron', vault=self.vault_b, state=self.state_b)
        self.assertIn('kurulum incelemesi kapandi', done['adimlar'])
        self.assertEqual((self.vault_b / 'CLAUDE.md').read_text(encoding='utf-8'), 'Kullanici talimatlari\n')

    def test_local_versions_can_be_confirmed(self):
        self.write(self.vault, 'notes/a.md', 'A\n')
        self.kur(self.vault, self.state, self.git_a)
        self.hb('senkron')
        self.write(self.vault_b, 'notes/a.md', 'B yerel\n')
        self.kur(self.vault_b, self.state_b, self.git_b)
        self.hb('senkron', '--yerel-onayla', vault=self.vault_b, state=self.state_b)
        self.hb('senkron')
        self.assertEqual((self.vault / 'notes/a.md').read_text(encoding='utf-8'), 'B yerel\n')

    def test_conflict_stops_lists_files_and_discards_nothing(self):
        self.write(self.vault, 'notes/catisma.md', 'ilk\n')
        self.kur(self.vault, self.state, self.git_a)
        self.hb('senkron')
        self.kur(self.vault_b, self.state_b, self.git_b)
        self.write(self.vault, 'notes/catisma.md', 'A surumu\n')
        self.hb('senkron')
        self.write(self.vault_b, 'notes/catisma.md', 'B surumu\n')
        result = self.hb('senkron', code=3, vault=self.vault_b, state=self.state_b)
        self.assertEqual(result['status'], 'cakisma')
        self.assertEqual(result['cakisan_dosyalar'], ['notes/catisma.md'])
        text = (self.vault_b / 'notes/catisma.md').read_text(encoding='utf-8')
        self.assertIn('A surumu', text)
        self.assertIn('B surumu', text)
        # B's own version is still in its local history: nothing was discarded.
        log = subprocess.run([GIT, '--git-dir', str(self.git_b), 'log', '--all', '-p', '--format=%s'],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn('B surumu', log)
        self.assertEqual(self.hb('senkron', code=3, vault=self.vault_b, state=self.state_b)['status'], 'cakisma')
        self.assertEqual(self.hb('senkron', 'durum', vault=self.vault_b, state=self.state_b)['suren_islem'], 'merge')
        self.write(self.vault_b, 'notes/catisma.md', 'A surumu\nB surumu\n')
        resolved = self.hb('senkron', vault=self.vault_b, state=self.state_b)
        self.assertIn('birlestirme tamamlandi', resolved['adimlar'])
        self.hb('senkron')
        self.assertEqual((self.vault / 'notes/catisma.md').read_text(encoding='utf-8'), 'A surumu\nB surumu\n')

    def test_refusals(self):
        self.fail_hb('senkron', 'kur', '--uzak', self.remote, '--git-dir', self.vault / '.hb-git', contains='vault icinde')
        self.fail_hb('senkron', 'kur', '--uzak', self.remote, '--git-dir', self.base / 'OneDrive' / 'vault.git',
                     contains='senkron klasorunde')
        self.fail_hb('senkron', contains='kurulmamis')
        self.assertEqual(self.hb('senkron', 'durum')['status'], 'kurulmamis')
        self.fail_hb('senkron', 'durum', '--uzak', 'x', contains='yalniz hb senkron kur')
        (self.vault / '.git').mkdir()
        self.fail_hb('senkron', 'kur', '--uzak', self.remote, '--git-dir', self.git_a, contains='.git var')

    def test_public_github_remote_is_refused_and_unknown_needs_consent(self):
        def gh(visibility, code=0):
            return subprocess.CompletedProcess([], code, json.dumps({'visibility': visibility}), '')
        url = 'https://github.com/kurgu-kisi/kurgu-vault.git'
        real_which = shutil.which
        with patch.object(hb.shutil, 'which', side_effect=lambda name: '/bin/gh' if name == 'gh' else real_which(name)), \
                patch.object(hb.subprocess, 'run', return_value=gh('PUBLIC')) as run:
            self.fail_hb('senkron', 'kur', '--uzak', url, '--git-dir', self.git_a, '--onayla-gizlilik', contains='PUBLIC')
        self.assertEqual(run.call_args[0][0], ['gh', 'repo', 'view', 'kurgu-kisi/kurgu-vault', '--json', 'visibility'])
        self.assertFalse(self.git_a.exists())
        with patch.object(hb.shutil, 'which', side_effect=lambda name: '/bin/gh' if name == 'gh' else real_which(name)), \
                patch.object(hb.subprocess, 'run', return_value=gh('PRIVATE')):
            self.assertEqual(hb.uzak_gizlilik('git@github.com:kurgu-kisi/kurgu-vault.git'), 'gizli')
        with patch.object(hb.shutil, 'which', side_effect=lambda name: None if name == 'gh' else real_which(name)):
            self.assertEqual(hb.uzak_gizlilik(url), 'bilinmiyor')
            self.fail_hb('senkron', 'kur', '--uzak', url, '--git-dir', self.git_a, contains='--onayla-gizlilik')
        self.assertEqual(hb.uzak_gizlilik('https://git.example.com/kurgu/vault.git'), 'bilinmiyor')
        self.assertEqual(hb.github_slug('ssh://git@github.com/kurgu-kisi/kurgu-vault'), 'kurgu-kisi/kurgu-vault')


if __name__ == '__main__':
    unittest.main()
