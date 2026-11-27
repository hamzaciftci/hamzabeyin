"""HamzaBeyin gunluk bakim: `hb otomasyon dogrula --hepsi`, `hb gunluk` ve `hb gunluk zamanla`.

Hicbir test gercek zamanlayiciya gorev eklemez veya silmez: subprocess.run her zaman taklit edilir. Tirnaklama
testleri yalniz argv'yi geri basan bir Python surecini calistirir. Yalniz kurgusal adlar kullanilir.
"""
import base64
from datetime import date
import json
import os
from pathlib import Path
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / 'tests'))
from v3_package_helpers import clean_environ, isolated_env  # noqa: E402
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location('beyin_v3_cli_hb_gunluk_test', ROOT / 'scripts/beyin_v3.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import beyin_v3_hamzabeyin as hb  # noqa: E402
import beyin_v3_gunluk as hbg  # noqa: E402
from beyin_v3_sync import parse  # noqa: E402

TASK_NS = 'http://schemas.microsoft.com/windows/2004/02/mit/task'


def _sonuc(command, kw, code=0, out='', err=''):
    if kw.get('text') is None and not kw.get('errors') and isinstance(out, str):
        out, err = out.encode('utf-8'), err.encode('utf-8')
    if kw.get('check') and code:
        raise subprocess.CalledProcessError(code, command, out, err)
    return subprocess.CompletedProcess(command, code, out, err)


class SahteZamanlayici:
    """schtasks / launchctl / crontab taklidi: kayitli gorevleri bellekte tutar, cagrilari kaydeder."""

    def __init__(self):
        self.calls = []
        self.tasks = {}        # schtasks: ad -> tr
        self.loaded = set()    # launchd etiketleri
        self.crontab = None    # None = kullanicinin crontab'i yok
        self.tr_bozuk = False
        self.cron_bozuk = False

    def __call__(self, command, **kw):
        self.calls.append(list(command))
        name = command[0]
        if name == 'schtasks':
            return self.schtasks(command, kw)
        if name == 'launchctl':
            return self.launchctl(command, kw)
        if name == 'crontab':
            return self.crontab_(command, kw)
        raise AssertionError('beklenmeyen alt surec: %r' % (command,))

    def schtasks(self, command, kw):
        action = command[1]
        ad = command[command.index('/TN') + 1]
        if action == '/Query' and '/XML' in command:
            if ad not in self.tasks:
                return _sonuc(command, kw, 1, '', 'ERROR: not found')
            program, _, rest = self.tasks[ad][1:].partition('" ')
            if self.tr_bozuk:
                rest = rest.replace("'", '"')
            xml = ('<?xml version="1.0" encoding="UTF-16"?>\r\n<Task version="1.2" xmlns="%s"><Actions Context="Author">'
                   '<Exec><Command>"%s"</Command><Arguments>%s</Arguments></Exec></Actions></Task>' % (TASK_NS, program, rest))
            return subprocess.CompletedProcess(command, 0, xml.encode('utf-16'), b'')
        if action == '/Query':
            return _sonuc(command, kw, 0 if ad in self.tasks else 1, 'TaskName: \\' + ad + '\n' if ad in self.tasks else '',
                          '' if ad in self.tasks else 'ERROR: The system cannot find the file specified.')
        if action == '/Create':
            self.tasks[ad] = command[command.index('/TR') + 1]
            return _sonuc(command, kw, 0, 'SUCCESS')
        if action == '/Delete':
            if ad not in self.tasks:
                return _sonuc(command, kw, 1, '', 'ERROR: not found')
            del self.tasks[ad]
            return _sonuc(command, kw, 0, 'SUCCESS')
        raise AssertionError(command)

    def launchctl(self, command, kw):
        if command[1] == 'list':
            lines = ['PID\tStatus\tLabel'] + ['-\t0\t' + label for label in sorted(self.loaded)]
            return _sonuc(command, kw, 0, '\n'.join(lines) + '\n')
        if command[1] == 'bootout':
            label = command[2].rsplit('/', 1)[1]
            if label not in self.loaded:
                return _sonuc(command, kw, 3, '', 'Boot-out failed: 3: No such process')
            self.loaded.discard(label)
            return _sonuc(command, kw)
        if command[1] == 'bootstrap':
            data = plistlib.loads(Path(command[3]).read_bytes())
            self.loaded.add(data['Label'])
            return _sonuc(command, kw)
        raise AssertionError(command)

    def crontab_(self, command, kw):
        if command[1] == '-l':
            if self.crontab is None:
                return _sonuc(command, kw, 1, '', 'no crontab for kurgu')
            return _sonuc(command, kw, 0, self.crontab)
        if command[1] == '-':
            self.crontab = kw['input'].replace(' hb gunluk', ' hb kurgu') if self.cron_bozuk else kw['input']
            return _sonuc(command, kw)
        raise AssertionError(command)


class Fixture(unittest.TestCase):
    vault_adi = 'vault'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / 'home'
        env = clean_environ(**isolated_env(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.vault = self.base / self.vault_adi
        self.vault.mkdir()
        self.state = self.base / 'state'

    def run_hb(self, *args):
        return cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', 'hb', *map(str, args)],
                        return_result=True)

    def hb(self, *args, code=0):
        result, actual = self.run_hb(*args)
        self.assertEqual(actual, code, result)
        return result

    def meta(self, source):
        return parse((self.vault / source).read_text(encoding='utf-8'))[0]

    def otomasyon(self, kimlik, tur, ad):
        self.hb('otomasyon', 'ekle', kimlik, '--amac', 'Kurgu is', '--zamanlayici-tur', tur, '--zamanlayici-ad', ad)


class DogrulaHepsiTest(Fixture):
    def test_hepsi_mixes_found_missing_and_an_error_does_not_stop_the_rest(self):
        self.otomasyon('a-bozuk', 'schtasks', 'Kurgu A')
        self.otomasyon('b-var', 'schtasks', 'Kurgu B')
        self.otomasyon('c-kayip', 'schtasks', 'Kurgu C')
        self.otomasyon('d-bulut', 'claude-scheduled', 'kurgu-bulut')
        fake = SahteZamanlayici()
        fake.tasks.update({'Kurgu A': 'x', 'Kurgu B': 'x', 'Kurgu C': 'x'})
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', side_effect=fake):
            self.hb('otomasyon', 'dogrula', 'c-kayip', '--aktif-et')
        self.assertEqual(self.meta('otomasyonlar/c-kayip.md')['durum'], 'aktif')
        del fake.tasks['Kurgu C']  # artik zamanlayicida yok: aktif kayit plan'a cekilmeli
        original = hb._otomasyon_dogrula

        def bozuk(baglam, record, aktif_et):
            if record.get('id') == 'a-bozuk':
                raise RuntimeError('kurgu okuma hatasi')
            return original(baglam, record, aktif_et)
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', side_effect=fake), \
                patch.object(hb, '_otomasyon_dogrula', bozuk):
            result = self.hb('otomasyon', 'dogrula', '--hepsi', '--aktif-et', code=1)
        ozet = result['ozet']
        self.assertEqual((ozet['toplam'], ozet['bulundu'], ozet['bulunamadi'], ozet['hata']), (4, 1, 2, 1))
        self.assertEqual((ozet['aktif_edilen'], ozet['plana_cekilen']), (1, 1))
        by_id = {r['id']: r for r in result['sonuclar']}
        self.assertEqual(by_id['a-bozuk']['status'], 'hata')
        self.assertIn('kurgu okuma hatasi', by_id['a-bozuk']['hata'])
        self.assertEqual(by_id['b-var']['durum'], 'aktif')
        self.assertEqual((by_id['c-kayip']['onceki_durum'], by_id['c-kayip']['durum']), ('aktif', 'plan'))
        self.assertEqual(by_id['d-bulut']['durum'], 'plan')
        self.assertEqual(self.meta('otomasyonlar/b-var.md')['durum'], 'aktif')
        self.assertEqual(self.meta('otomasyonlar/c-kayip.md')['durum'], 'plan')
        self.assertEqual(self.meta('otomasyonlar/a-bozuk.md')['durum'], 'plan')
        # Without --aktif-et nothing is promoted, and no real scheduler call is ever made outside the fake.
        self.assertTrue(all(c[:2] == ['schtasks', '/Query'] for c in fake.calls))

    def test_hepsi_and_id_are_exclusive(self):
        self.otomasyon('kurgu-is', 'cron', 'kurgu')
        for args in (('otomasyon', 'dogrula'), ('otomasyon', 'dogrula', 'kurgu-is', '--hepsi')):
            result, code = self.run_hb(*args)
            self.assertEqual(code, 1, result)
            self.assertIn('--hepsi', result['message'])


class GunlukTest(Fixture):
    def setUp(self):
        super().setUp()
        self.otomasyon('kurgu-rapor', 'schtasks', 'Kurgu Rapor')
        (self.vault / 'notes').mkdir(exist_ok=True)
        (self.vault / 'notes/kurgu-not.md').write_text('Kurgu içerik\n', encoding='utf-8', newline='\n')
        self.fake = SahteZamanlayici()

    def windows(self):
        return patch.object(hb.sys, 'platform', 'win32')

    def gunluk(self, code, **patches):
        def ag_yok(*args, **kwargs):
            raise AssertionError('ag cagrisi yapilmamali')
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', side_effect=self.fake), \
                patch.object(socket.socket, 'connect', ag_yok), patch.object(socket, 'create_connection', ag_yok), \
                patch.object(urllib.request, 'urlopen', ag_yok), patch.object(hb.shutil, 'which', return_value=None):
            context = [patch.object(hb, name, value) for name, value in patches.items()]
            for item in context:
                item.start()
            try:
                return self.hb('gunluk', code=code)
            finally:
                for item in context:
                    item.stop()

    def test_clean_run_writes_report_and_exits_zero(self):
        temiz = {'status': 'ok', 'sorunlar': [], 'uyarilar': []}
        result = self.gunluk(0, doktor=lambda baglam: temiz)
        self.assertEqual([a['ad'] for a in result['adimlar']], ['doktor', 'otomasyon_dogrula', 'yedek', 'senkron_durum'])
        self.assertEqual(result['ozet'], {'doktor': 'ok', 'otomasyon_dogrula': 'ok', 'yedek': 'ok', 'senkron_durum': 'atlandi'})
        self.assertEqual(result['status'], 'ok')
        yedek = result['adimlar'][2]
        self.assertTrue(Path(yedek['zip']).is_file())
        with self.windows():  # the run above used the Windows layout; compute the expectation the same way
            self.assertEqual(Path(yedek['zip']).parent, hb.varsayilan_yedek_klasoru().resolve())
        self.assertEqual(yedek['tut'], 14)
        rapor = Path(result['rapor'])
        with self.windows():
            klasor = hbg.rapor_klasoru()
        self.assertEqual(rapor, (klasor / (date.today().isoformat() + '-' + hbg.vault_anahtari(self.vault) + '.json')).resolve())
        self.assertFalse(rapor.is_relative_to(self.vault))
        saved = json.loads(rapor.read_text(encoding='utf-8'))
        self.assertEqual(saved['ozet'], result['ozet'])
        self.assertNotIn(b'\r\n', rapor.read_bytes())
        # Only read-only scheduler queries ran; no git, gh or network.
        self.assertEqual(self.fake.calls, [['schtasks', '/Query', '/TN', 'Kurgu Rapor', '/FO', 'LIST']])

    def test_doktor_warning_is_reported_but_does_not_fail_the_job(self):
        result = self.gunluk(0)  # warnings only (e.g. no runtime pin in a test vault)
        self.assertEqual(result['ozet']['doktor'], 'uyari')
        self.assertEqual(result['status'], 'uyari')
        self.assertTrue(Path(result['rapor']).is_file())

    def test_steps_are_independent(self):
        def yedek_bozuk(*args, **kwargs):
            raise RuntimeError('kurgu disk dolu')

        def doktor_bozuk(baglam):
            raise hb.HbHatasi('kurgu doktor hatasi')
        result = self.gunluk(1, doktor=doktor_bozuk, yedek_al=yedek_bozuk,
                             senkron_ayari=lambda vault: {'git_dir': 'kurgu'},
                             senkron_durum=lambda vault: {'status': 'cakisma', 'suren_islem': 'merge',
                                                          'cakisan_dosyalar': ['notes/kurgu-not.md']})
        self.assertEqual(result['ozet'], {'doktor': 'hata', 'otomasyon_dogrula': 'ok', 'yedek': 'hata',
                                          'senkron_durum': 'uyari'})
        self.assertIn('kurgu disk dolu', result['adimlar'][2]['hata'])
        self.assertEqual(result['adimlar'][3]['cakisan_dosyalar'], ['notes/kurgu-not.md'])
        self.assertTrue(Path(result['rapor']).is_file())
        # A demoted active automation is a warning.
        self.fake.tasks['Kurgu Rapor'] = 'x'
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', side_effect=self.fake):
            self.hb('otomasyon', 'dogrula', 'kurgu-rapor', '--aktif-et')
        del self.fake.tasks['Kurgu Rapor']
        result = self.gunluk(0, doktor=lambda baglam: {'sorunlar': [], 'uyarilar': []})
        self.assertEqual(result['ozet']['otomasyon_dogrula'], 'uyari')
        self.assertEqual(result['status'], 'uyari')
        # A doctor problem (not a warning) fails the job.
        self.gunluk(1, doktor=lambda baglam: {'sorunlar': ['kurgu sorun'], 'uyarilar': []})
        self.assertEqual(result['adimlar'][1]['ozet']['plana_cekilen'], 1)

    def test_report_retention_keeps_newest_thirty(self):
        with self.windows():
            klasor = hbg.rapor_klasoru()
        klasor.mkdir(parents=True)
        anahtar = hbg.vault_anahtari(self.vault)
        eski = ['2020-01-%02d-%s.json' % (d, anahtar) for d in range(1, 32)] + ['2020-02-%02d-%s.json' % (d, anahtar) for d in range(1, 5)]
        for name in eski + ['2019-01-01-0badf00d.json']:  # another vault's report is never pruned
            (klasor / name).write_text('{}\n', encoding='utf-8')
        (klasor / 'not-rapor.txt').write_text('dokunma\n', encoding='utf-8')
        result = self.gunluk(0, doktor=lambda baglam: {'sorunlar': [], 'uyarilar': []})
        kalan = sorted(p.name for p in klasor.iterdir() if hbg.RAPOR_DESENI.fullmatch(p.name) and anahtar in p.name)
        self.assertEqual(len(kalan), 30)
        self.assertIn(date.today().isoformat() + '-' + anahtar + '.json', kalan)
        self.assertTrue((klasor / '2019-01-01-0badf00d.json').is_file())
        self.assertEqual(sorted(result['silinen_eski_raporlar']), sorted(eski)[:6])
        self.assertTrue((klasor / 'not-rapor.txt').is_file())

    def test_report_folder_failure_is_reported_not_raised(self):
        with patch.object(hbg, 'rapor_klasoru', lambda: self.vault / 'gunluk'):
            result = self.gunluk(1, doktor=lambda baglam: {'sorunlar': [], 'uyarilar': []})
        self.assertIn('vault icinde', result['rapor_hatasi'])
        self.assertFalse((self.vault / 'gunluk').exists())

    def test_zamanla_flags_are_rejected_without_zamanla(self):
        result, code = self.run_hb('gunluk', '--uygula')
        self.assertEqual(code, 1, result)


class ZamanlaTest(Fixture):
    # Space, Turkish characters and a single quote in the vault path (beyin.py is under it).
    vault_adi = "O'Kurgu Masaüstü vault"

    def setUp(self):
        super().setUp()
        (self.vault / 'beyin.py').write_text('# kurgu giris noktasi\n', encoding='utf-8', newline='\n')
        self.python = sys.executable
        self.beyin = str(self.vault.resolve() / 'beyin.py')
        self.adlar = hbg.zamanlayici_adlari(self.vault)
        self.anahtar = hbg.vault_anahtari(self.vault)
        self.fake = SahteZamanlayici()

    def zamanla(self, *args, code=0, platform_name='win32', vault=None):
        original = hb.zamanlayici_sorgula
        vault = vault or self.vault
        with patch.object(hbg, '_isletim', return_value=platform_name), patch.object(hbg, '_uid', return_value=501), \
                patch.object(hb, 'zamanlayici_sorgula', lambda tur, ad, p=None: original(tur, ad, platform_name)), \
                patch.object(hb.subprocess, 'run', side_effect=self.fake):
            result, actual = cli.main(['--vault', str(vault), '--state', str(self.state if vault == self.vault else
                                                                                   self.base / 'state-2'),
                                       '--json', 'hb', 'gunluk', 'zamanla', '--python', self.python, *args],
                                      return_result=True)
        self.assertEqual(actual, code, result)
        return result

    def test_names_are_vault_specific(self):
        self.assertEqual(self.adlar, {'schtasks': 'HamzaBeyin Gunluk Bakim ' + self.anahtar,
                                      'launchd': 'com.hamzabeyin.gunluk.' + self.anahtar,
                                      'cron': 'hamzabeyin-gunluk-bakim-' + self.anahtar})
        diger = hbg.zamanlayici_adlari(self.base / 'Kurgu İkinci vault')
        self.assertTrue(all(diger[k] != self.adlar[k] for k in self.adlar))
        for value in list(self.adlar.values()) + list(diger.values()):
            self.assertTrue(hb.ZAMANLAYICI_ADI.fullmatch(value), value)

    def test_plan_mode_writes_nothing_on_every_platform(self):
        for platform_name, tur in (('win32', 'schtasks'), ('darwin', 'launchd'), ('linux', 'cron')):
            with self.subTest(platform=platform_name):
                result = self.zamanla('--saat', '9:05', platform_name=platform_name)
                self.assertEqual((result['status'], result['saat']), ('plan', '09:05'))
                self.assertEqual(result['zamanlayici'], {'tur': tur, 'ad': self.adlar[tur]})
                self.assertIn('hicbir sey kaydedilmedi', result['not'])
        self.assertEqual(self.fake.calls, [])
        self.assertFalse((self.vault / 'otomasyonlar').exists())
        self.assertFalse(hbg.launchd_plist_yolu(self.adlar['launchd']).exists())
        self.assertFalse(hbg.launchd_log_yolu(self.adlar['launchd']).parent.exists())
        result = self.zamanla('--kaldir')
        self.assertEqual(result['komutlar'], [['schtasks', '/Delete', '/TN', self.adlar['schtasks'], '/F']])
        self.assertEqual(self.fake.calls, [])
        self.hb('gunluk', 'zamanla', '--saat', '25:00', code=1)

    def test_windows_tr_quoting(self):
        python = r'C:\Program Files\Kurgu Python\python.exe'
        beyin = r"D:\Kurgu Calisma\O'Kurgu Masaüstü\vault\beyin.py"
        ad = 'HamzaBeyin Gunluk Bakim 0a1b2c3d'
        tr = hbg.windows_tr(python, beyin)
        self.assertEqual(tr, '"C:\\Program Files\\Kurgu Python\\python.exe" "D:\\Kurgu Calisma\\O\'Kurgu Masaüstü\\vault\\beyin.py" hb gunluk')
        argv = hbg.windows_komutlari(python, beyin, (9, 0), ad)[0]
        self.assertEqual(argv, ['schtasks', '/Create', '/SC', 'DAILY', '/TN', ad, '/TR', tr, '/ST', '09:00', '/F'])
        satirlar = hbg.windows_komut_satirlari(argv)
        self.assertEqual(satirlar['cmd'], 'schtasks /Create /SC DAILY /TN "HamzaBeyin Gunluk Bakim 0a1b2c3d" /TR '
                         '"\\"C:\\Program Files\\Kurgu Python\\python.exe\\" \\"D:\\Kurgu Calisma\\O\'Kurgu Masaüstü'
                         '\\vault\\beyin.py\\" hb gunluk" /ST 09:00 /F')
        self.assertEqual(satirlar['powershell'], 'schtasks.exe --% ' + satirlar['cmd'][len('schtasks '):])
        for bad in ('C:\\kurgu\\"x\\beyin.py', 'C:\\kurgu\\%TEMP%\\beyin.py', 'goreli\\beyin.py',
                    'D:\\Kurgu & Ortak\\beyin.py', 'D:\\kurgu|boru\\beyin.py', 'D:\\kurgu<a>\\beyin.py',
                    'D:\\kurgu^sapka\\beyin.py'):
            with self.subTest(path=bad), self.assertRaises(hb.HbHatasi):
                hbg._yol_kontrol(Path(bad), 'yol')
        with self.assertRaises(hb.HbHatasi):
            hbg.windows_komutlari(python, 'C:\\' + 'k' * 250 + '\\beyin.py', (9, 0), ad)

    def test_cmd_metacharacters_in_paths_are_refused_in_plan_and_apply(self):
        kotu = self.base / 'Kurgu & Ortak'
        kotu.mkdir()
        for extra in ((), ('--uygula',)):
            with self.subTest(extra=extra):
                result, code = cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', 'hb', 'gunluk',
                                         'zamanla', '--python', str(kotu / 'python.exe'), *extra], return_result=True)
                self.assertEqual(code, 1, result)
                self.assertIn("'&'", result['message'])
        self.assertEqual(self.fake.calls, [])

    @unittest.skipUnless(sys.platform == 'win32', 'Windows komut satiri ayrimi')
    def test_windows_quoting_round_trips_through_the_real_command_line_parsers(self):
        import ctypes
        from ctypes import wintypes
        CommandLineToArgvW = ctypes.windll.shell32.CommandLineToArgvW
        CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
        CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)

        def split(line):
            count = ctypes.c_int()
            pointer = CommandLineToArgvW(line, ctypes.byref(count))
            try:
                return [pointer[i] for i in range(count.value)]
            finally:
                ctypes.windll.kernel32.LocalFree(pointer)
        argv = hbg.windows_komutlari(self.python, self.beyin, (9, 0), self.adlar['schtasks'])[0]
        tr = argv[argv.index('/TR') + 1]
        # schtasks receives the /TR element unchanged, and the task's command line splits into python + beyin.py.
        self.assertEqual(split(subprocess.list2cmdline(argv)), argv)
        self.assertEqual(split(tr), [self.python, self.beyin, 'hb', 'gunluk'])
        echo = self.base / 'echo_argv.py'
        echo.write_text('import json, sys\nsys.stdout.write(json.dumps(sys.argv[1:]))\n', encoding='utf-8', newline='\n')
        rest = subprocess.list2cmdline(argv[1:])
        real = subprocess.run([sys.executable, str(echo), *argv[1:]], capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(real.stdout), argv[1:])
        # cmd.exe: the displayed line, with schtasks swapped for the argv echo, reaches the program unchanged.
        cmd_line = '"%s" "%s" %s' % (sys.executable, echo, rest)
        real = subprocess.run('cmd.exe /d /s /c "' + cmd_line + '"', capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(real.stdout), argv[1:], real.stderr)
        powershell = shutil.which('powershell.exe') or shutil.which('pwsh.exe')
        if powershell:
            script = "& '%s' '%s' --%% %s" % (sys.executable, echo, rest)
            encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
            real = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                                  capture_output=True, text=True, timeout=120)
            self.assertEqual(json.loads(real.stdout), argv[1:], real.stderr)

    def test_windows_apply_registers_creates_record_and_activates(self):
        ad = self.adlar['schtasks']
        result = self.zamanla('--uygula', '--saat', '08:30')
        create = self.fake.calls[0]
        self.assertEqual(create, ['schtasks', '/Create', '/SC', 'DAILY', '/TN', ad, '/TR',
                                  '"%s" "%s" hb gunluk' % (self.python, self.beyin), '/ST', '08:30', '/F'])
        kontrol = result['zamanlayici_sonucu']['kayit_kontrol']
        self.assertEqual(kontrol['durum'], 'eslesti')
        self.assertIn(self.beyin, kontrol['arguments'])
        self.assertEqual((result['status'], result['otomasyon']['eylem']), ('ok', 'olusturuldu'))
        meta = self.meta('otomasyonlar/gunluk-bakim.md')
        self.assertEqual(meta['zamanlayici'], {'tur': 'schtasks', 'ad': ad})
        self.assertEqual((meta['dis_sistem'], meta['yetkiler'], meta['siklik']),
                         (False, ['vault-okuma', 'yerel-yedek'], 'gunluk 08:30'))
        self.assertEqual(meta['durum'], 'aktif')
        self.assertTrue(meta['dogrulama']['bulundu'])
        result = self.zamanla('--uygula', '--saat', '07:00')
        self.assertEqual(result['otomasyon']['eylem'], 'guncellendi')
        self.assertEqual(self.meta('otomasyonlar/gunluk-bakim.md')['siklik'], 'gunluk 07:00')
        self.assertEqual(self.meta('otomasyonlar/gunluk-bakim.md')['durum'], 'aktif')
        result = self.zamanla('--kaldir', '--uygula')
        self.assertTrue(result['zamanlayici_sonucu']['degisiklik'])
        self.assertIn(['schtasks', '/Delete', '/TN', ad, '/F'], self.fake.calls)
        self.assertEqual(self.fake.tasks, {})
        self.assertEqual(self.meta('otomasyonlar/gunluk-bakim.md')['durum'], 'plan')
        result = self.zamanla('--kaldir', '--uygula')
        self.assertFalse(result['zamanlayici_sonucu']['degisiklik'])

    def test_two_vaults_on_one_machine_do_not_touch_each_other(self):
        ikinci = self.base / 'Kurgu İkinci vault'
        ikinci.mkdir()
        (ikinci / 'beyin.py').write_text('# kurgu\n', encoding='utf-8', newline='\n')
        ikinci_ad = hbg.zamanlayici_adlari(ikinci)['schtasks']
        self.zamanla('--uygula')
        self.zamanla('--uygula', vault=ikinci)
        self.assertEqual(set(self.fake.tasks), {self.adlar['schtasks'], ikinci_ad})
        self.assertIn(self.beyin, self.fake.tasks[self.adlar['schtasks']])
        self.assertIn(str(ikinci.resolve() / 'beyin.py'), self.fake.tasks[ikinci_ad])
        self.zamanla('--kaldir', '--uygula', vault=ikinci)
        self.assertEqual(set(self.fake.tasks), {self.adlar['schtasks']})
        ikinci_meta = parse((ikinci / 'otomasyonlar/gunluk-bakim.md').read_text(encoding='utf-8'))[0]
        self.assertEqual(ikinci_meta['durum'], 'plan')
        # The first vault's record is still verified against its own task.
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', side_effect=self.fake):
            result = self.hb('otomasyon', 'dogrula', '--hepsi')
        self.assertEqual((result['ozet']['bulundu'], result['sonuclar'][0]['durum']), (1, 'aktif'))

    def test_legacy_unkeyed_task_is_removed_only_when_it_runs_this_vault(self):
        eski = hbg.SCHTASKS_AD
        self.fake.tasks[eski] = '"%s" "D:\\Kurgu Baska\\vault\\beyin.py" hb gunluk' % self.python
        result = self.zamanla('--kaldir', '--uygula')
        self.assertEqual(result['zamanlayici_sonucu']['eski_gorev']['durum'], 'dokunulmadi')
        self.assertIn(eski, self.fake.tasks)
        self.fake.tasks[eski] = '"%s" "%s" hb gunluk' % (self.python, self.beyin)
        result = self.zamanla('--kaldir', '--uygula')
        self.assertEqual(result['zamanlayici_sonucu']['eski_gorev']['durum'], 'kaldirildi')
        self.assertTrue(result['zamanlayici_sonucu']['degisiklik'])
        self.assertNotIn(eski, self.fake.tasks)
        self.assertIn(['schtasks', '/Delete', '/TN', eski, '/F'], self.fake.calls)
        # An old record pointing at the unkeyed name is moved to the keyed one.
        self.hb('otomasyon', 'ekle', 'gunluk-bakim', '--amac', 'Kurgu elle', '--zamanlayici-tur', 'schtasks',
                '--zamanlayici-ad', eski, '--siklik', 'gunluk 09:00')
        result = self.zamanla('--uygula')
        self.assertEqual(result['otomasyon']['eylem'], 'guncellendi')
        meta = self.meta('otomasyonlar/gunluk-bakim.md')
        self.assertEqual((meta['amac'], meta['zamanlayici']['ad'], meta['durum']),
                         ('Kurgu elle', self.adlar['schtasks'], 'aktif'))

    def test_windows_failures_leave_no_active_record(self):
        def create_fails(command, **kw):
            self.fake.calls.append(list(command))
            raise subprocess.CalledProcessError(1, command, '', 'ERROR: Access is denied.')
        original = hb.zamanlayici_sorgula
        with patch.object(hbg, '_isletim', return_value='win32'), patch.object(hb.subprocess, 'run', side_effect=create_fails), \
                patch.object(hb, 'zamanlayici_sorgula', lambda tur, ad, p=None: original(tur, ad, 'win32')):
            result, code = self.run_hb('gunluk', 'zamanla', '--python', self.python, '--uygula')
        self.assertEqual(code, 1)
        self.assertIn('Access is denied', result['message'])
        self.assertFalse((self.vault / 'otomasyonlar').exists())
        self.fake.calls.clear()
        self.fake.tr_bozuk = True  # stored task command differs from the intended one
        result = self.zamanla('--uygula', code=1)
        self.assertEqual(result['zamanlayici_sonucu']['kayit_kontrol']['durum'], 'farkli')
        self.assertFalse((self.vault / 'otomasyonlar').exists())
        (self.vault / 'beyin.py').unlink()
        result, code = self.run_hb('gunluk', 'zamanla', '--python', self.python, '--uygula')
        self.assertEqual(code, 1)
        self.assertIn('beyin.py', result['message'])

    def test_macos_apply_writes_plist_creates_log_folder_and_bootstraps(self):
        etiket = self.adlar['launchd']
        log = hbg.launchd_log_yolu(etiket)
        self.assertFalse(log.parent.exists())
        result = self.zamanla('--uygula', '--saat', '06:15', platform_name='darwin')
        plist = hbg.launchd_plist_yolu(etiket)
        self.assertTrue(plist.is_file())
        data = plistlib.loads(plist.read_bytes())
        self.assertEqual(data['Label'], etiket)
        self.assertEqual(data['ProgramArguments'], [self.python, self.beyin, 'hb', 'gunluk'])
        self.assertEqual(data['StartCalendarInterval'], {'Hour': 6, 'Minute': 15})
        self.assertEqual(data['StandardErrorPath'], str(log))
        self.assertTrue(log.parent.is_dir())  # launchd does not create it
        self.assertIn(['launchctl', 'bootstrap', 'gui/501', str(plist)], self.fake.calls)
        self.assertEqual(self.fake.calls[0], ['launchctl', 'bootout', 'gui/501/' + etiket])
        self.assertEqual(result['zamanlayici_sonucu']['kayit_kontrol']['durum'], 'eslesti')
        meta = self.meta('otomasyonlar/gunluk-bakim.md')
        self.assertEqual((meta['zamanlayici'], meta['durum']), ({'tur': 'launchd', 'ad': etiket}, 'aktif'))
        self.assertEqual(result['status'], 'ok')
        # A legacy unkeyed plist for another vault is left alone; one for this vault is removed.
        eski = hbg.launchd_plist_yolu(hbg.LAUNCHD_ETIKET)
        eski.write_bytes(plistlib.dumps({'Label': hbg.LAUNCHD_ETIKET, 'ProgramArguments': [self.python, '/kurgu/baska/beyin.py']}))
        result = self.zamanla('--kaldir', '--uygula', platform_name='darwin')
        self.assertEqual(result['zamanlayici_sonucu']['eski_gorev']['durum'], 'dokunulmadi')
        self.assertTrue(eski.exists())
        self.assertFalse(plist.exists())
        self.assertEqual(self.fake.loaded, set())
        self.assertEqual(self.meta('otomasyonlar/gunluk-bakim.md')['durum'], 'plan')
        eski.write_bytes(plistlib.dumps({'Label': hbg.LAUNCHD_ETIKET, 'ProgramArguments': [self.python, self.beyin]}))
        self.fake.loaded.add(hbg.LAUNCHD_ETIKET)
        result = self.zamanla('--kaldir', '--uygula', platform_name='darwin')
        self.assertEqual(result['zamanlayici_sonucu']['eski_gorev']['durum'], 'kaldirildi')
        self.assertFalse(eski.exists())
        self.assertEqual(self.fake.loaded, set())

    def test_linux_apply_edits_only_the_marked_crontab_line(self):
        isaret = self.adlar['cron']
        kullanici = '# kurgu kullanici\n0 1 * * * /usr/bin/kurgu-is # kullanici\n'
        self.fake.crontab = kullanici
        result = self.zamanla('--uygula', '--saat', '21:45', platform_name='linux')
        line = hbg.cron_satiri(self.python, self.beyin, (21, 45), isaret)
        self.assertTrue(line.startswith('45 21 * * * '))
        self.assertTrue(line.endswith(' hb gunluk >/dev/null 2>&1 # ' + isaret))
        self.assertIn(hbg.shlex.quote(self.beyin), line)
        self.assertEqual(self.fake.crontab, kullanici + line + '\n')
        self.assertEqual(result['zamanlayici_sonucu']['kayit_kontrol']['durum'], 'eslesti')
        self.assertEqual(self.meta('otomasyonlar/gunluk-bakim.md')['durum'], 'aktif')
        self.assertEqual(result['zamanlayici']['tur'], 'cron')
        self.zamanla('--uygula', '--saat', '05:00', platform_name='linux')
        self.assertEqual(sum(1 for l in self.fake.crontab.splitlines() if l.endswith('# ' + isaret)), 1)
        # Legacy unkeyed lines: only the one running this vault is removed.
        eski_bu = '0 9 * * * python3 %s hb gunluk # %s' % (hbg.shlex.quote(self.beyin), hbg.CRON_ISARETI)
        eski_baska = "0 9 * * * python3 '/kurgu/baska/beyin.py' hb gunluk # " + hbg.CRON_ISARETI
        self.fake.crontab += eski_bu + '\n' + eski_baska + '\n'
        result = self.zamanla('--kaldir', '--uygula', platform_name='linux')
        self.assertEqual(result['zamanlayici_sonucu']['eski_gorev'],
                         {'ad': hbg.CRON_ISARETI, 'durum': 'kaldirildi', 'silinen': 1, 'dokunulmayan': 1})
        self.assertEqual(self.fake.crontab, kullanici + eski_baska + '\n')
        self.assertEqual(self.meta('otomasyonlar/gunluk-bakim.md')['durum'], 'plan')
        self.fake.crontab = None  # no crontab yet
        self.zamanla('--uygula', platform_name='linux')
        self.assertTrue(self.fake.crontab.endswith('# ' + isaret + '\n'))

    def test_linux_readback_mismatch_does_not_activate(self):
        self.fake.cron_bozuk = True
        result = self.zamanla('--uygula', platform_name='linux', code=1)
        self.assertEqual(result['zamanlayici_sonucu']['kayit_kontrol']['durum'], 'farkli')
        self.assertFalse((self.vault / 'otomasyonlar').exists())

    def test_existing_record_is_reused(self):
        self.hb('otomasyon', 'ekle', 'gunluk-bakim', '--amac', 'Kurgu elle', '--zamanlayici-tur', 'schtasks',
                '--zamanlayici-ad', self.adlar['schtasks'], '--siklik', 'gunluk 09:00')
        result = self.zamanla('--uygula')
        self.assertEqual(result['otomasyon']['eylem'], 'var')
        meta = self.meta('otomasyonlar/gunluk-bakim.md')
        self.assertEqual((meta['amac'], meta['durum']), ('Kurgu elle', 'aktif'))


if __name__ == '__main__':
    unittest.main()
