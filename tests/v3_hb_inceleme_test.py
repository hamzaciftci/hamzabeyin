"""HamzaBeyin review fixes (docs/hamzabeyin/uygulama/01-kapsam.md, "Inceleme duzeltmeleri").

One regression test per finding: receipt firm stamp and summary safety net, recap/panel receipt
gate, hb read commands, notes/<project>/ marker, id normalization, stronger fail-closed with the
last good registry, senkron push re-verification, sync-folder detection, secret patterns, link
redaction and the HAMZABEYIN seam markers. Fictional firms only (acme, beta, kendim).
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_hb_kapsam_test import (Base, CANARY, COMPANION, QUERY, REGISTRY, SCRIPTS, frontmatter,  # noqa: E402
                               kapsam, runtime)
from v3_package_helpers import isolated_env  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('beyin_v3_cli_hb_inceleme_test', ROOT / 'scripts/beyin_v3.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import beyin_v3_hamzabeyin as hb  # noqa: E402
import beyin_v3_merkez as merkez  # noqa: E402
import beyin_v3_secrets as secrets  # noqa: E402
import beyin_v3_web as web  # noqa: E402
from beyin_v3_sync import SyncEngine, parse  # noqa: E402

BODY = '# Not\n\nLojistik ihale stratejisi teklif takvimi ve lojistik planı. '
GIT = shutil.which('git')


class Helpers(Base):
    def texts(self, **kwargs):
        result = self.store.retrieve(QUERY, limit=60, budget_chars=200000, **kwargs)
        return json.dumps(result, ensure_ascii=False)

    def resync(self):
        self.engine.sync()
        self.store = runtime.MemoryStore(self.state, self.vault)

    def receipt_meta(self, event_id):
        import hashlib
        path = self.vault / 'receipts' / (hashlib.sha256(event_id.encode()).hexdigest() + '.md')
        return parse(path.read_text(encoding='utf-8'))[0]

    def in_dir(self, path):
        path.mkdir(parents=True, exist_ok=True)
        previous = os.getcwd()
        os.chdir(path)
        self.addCleanup(os.chdir, previous)

    def cli(self, *args):
        return cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', *map(str, args)],
                        return_result=True)


class ReceiptStampTest(Helpers):
    """Finding 1: receipts carry firma/project from refs or the writing directory; summary safety net."""

    def test_stamp_from_strict_ref_and_from_working_directory(self):
        self.fixture()
        self.assertEqual(self.receipt_meta('acme-receipt')['firma'], 'acme')  # ref under firmalar/acme
        self.in_dir(self.root / 'acme-tasima-yonetim')  # external repo named after the strict project
        self.engine.receipt('cwd-receipt', 'CWDSTAMPED rapor gonderildi.', ['notes/genel/lojistik.md'], 'codex')
        meta = self.receipt_meta('cwd-receipt')
        self.assertEqual(meta.get('firma'), 'acme')
        self.engine.sync()
        self.assertNotIn('CWDSTAMPED', self.hook('SessionStart', self.vault))
        self.assertNotIn('CWDSTAMPED', self.hook('SessionStart', self.vault / 'firmalar/beta'))
        self.assertIn('CWDSTAMPED', self.hook('SessionStart', self.vault / 'firmalar/acme'))
        # A replay keeps the first writer's bytes (stamp included), wherever it runs.
        os.chdir(self.vault)
        self.engine.receipt('cwd-receipt', 'CWDSTAMPED rapor gonderildi.', ['notes/genel/lojistik.md'], 'codex')
        self.assertEqual(self.receipt_meta('cwd-receipt').get('firma'), 'acme')

    def test_unattributed_summary_naming_a_strict_firm_is_hidden(self):
        self.fixture()
        self.in_dir(self.vault)
        self.engine.receipt('acme-receipt-2', 'P8SUMMARY Acme Lojistik teklifi hazir.', ['notes/genel/lojistik.md'], 'codex')
        self.assertNotIn('firma', self.receipt_meta('acme-receipt-2'))
        self.engine.sync()
        self.assertNotIn('P8SUMMARY', self.hook('SessionStart', self.vault))
        self.assertNotIn('P8SUMMARY', self.hook('SessionStart', self.vault / 'firmalar/beta'))
        self.assertIn('P8SUMMARY', self.hook('SessionStart', self.vault / 'firmalar/acme'))

    def test_without_registry_receipt_bytes_have_no_stamp(self):
        self.fixture(registry=False)
        self.in_dir(self.vault / 'firmalar/acme')
        self.engine.receipt('plain', 'Plain receipt.', ['firmalar/acme/strateji.md'], 'codex')
        meta = self.receipt_meta('plain')
        self.assertNotIn('firma', meta)
        self.assertNotIn('project', meta)


class ReceiptListingTest(Helpers):
    """Finding 2: recap CLI and /api/makbuzlar apply the receipt gate."""

    def test_recap_flags(self):
        self.fixture()
        result, code = self.cli('recap')
        self.assertEqual(code, 0, result)
        text = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(CANARY, text)
        self.assertIn('GENERALRECEIPT', text)
        for flags in (('--firma', 'acme'), ('--tum-firmalar',)):
            result, code = self.cli('recap', *flags)
            self.assertEqual(code, 0, result)
            self.assertIn(CANARY, json.dumps(result, ensure_ascii=False))
        result, code = self.cli('recap', '--firma', 'beta')
        self.assertNotIn(CANARY, json.dumps(result, ensure_ascii=False))
        result, code = self.cli('recap', '--firma', 'yok-firma')
        self.assertNotEqual(code, 0)

    def test_recap_without_registry_is_unchanged(self):
        self.fixture(registry=False)
        result, code = self.cli('recap')
        self.assertEqual(code, 0, result)
        self.assertIn(CANARY, json.dumps(result, ensure_ascii=False))
        self.assertTrue(all('firma' not in item for item in result['items']))

    def test_panel_receipts_gate_and_badge(self):
        self.fixture()
        core = web.Core(self.vault, self.state)
        self.assertNotIn(CANARY, json.dumps(core.receipts(), ensure_ascii=False))
        scoped = core.receipts(firma='acme')
        acme = [item for item in scoped['makbuzlar'] if CANARY in item['ozet']]
        self.assertEqual(len(acme), 1)
        self.assertEqual((acme[0]['firma'], acme[0]['kati']), ('acme', True))
        self.assertIn(CANARY, json.dumps(core.receipts(all_firms=True), ensure_ascii=False))
        with self.assertRaises(web.WebError) as raised:
            core.receipts(firma='yok-firma')
        self.assertEqual(raised.exception.status, 400)
        # The control center's aggregate view stays the owner's labelled all-firms view.
        self.assertIn(CANARY, json.dumps(merkez.GET_ROUTES['/api/merkez/ozet'](core, {}), ensure_ascii=False))


class HbReadGateTest(Helpers):
    """Finding 3: hb karar goster/gecmis use the liste gate and refuse a corrupt registry."""

    def hb(self, *args):
        return self.cli('hb', *args)

    def test_goster_gecmis_gate_and_corrupt_registry(self):
        self.registry()
        result, code = self.hb('karar', 'ekle', '--baslik', 'Fiyat', '--karar', 'HBKARARCANARY 100',
                               '--proje', 'acme-tasima-yonetim', '--id', 'k-acme-1')
        self.assertEqual(code, 0, result)
        for action in ('goster', 'gecmis'):
            result, code = self.hb('karar', action, 'k-acme-1')
            self.assertNotEqual(code, 0)
            self.assertNotIn('HBKARARCANARY', json.dumps(result, ensure_ascii=False))
            self.assertNotIn('Fiyat', json.dumps(result, ensure_ascii=False))
            result, code = self.hb('karar', action, 'k-acme-1', '--firma', 'beta')
            self.assertNotEqual(code, 0)
            for flags in (('--firma', 'acme'), ('--tum-firmalar',)):
                result, code = self.hb('karar', action, 'k-acme-1', *flags)
                self.assertEqual(code, 0, result)
        liste, code = self.hb('proje', 'liste')
        acme = next(p for p in liste['projeler'] if p['id'] == 'acme-tasima-yonetim')
        self.assertTrue(acme.get('kapsam_disi'))
        self.registry('{broken')
        for args in (('karar', 'goster', 'k-acme-1', '--tum-firmalar'), ('karar', 'gecmis', 'k-acme-1', '--firma', 'acme'),
                     ('karar', 'liste'), ('proje', 'durum', 'acme-tasima-yonetim')):
            result, code = self.hb(*args)
            self.assertNotEqual(code, 0, args)
            self.assertNotIn('HBKARARCANARY', json.dumps(result, ensure_ascii=False))


class MarkerTest(Helpers):
    """Findings 4 and 5: notes/<project>/ folders and normalized ids are firm markers."""

    def test_project_folder_and_normalized_ids(self):
        self.fixture()
        notes = {
            'notes/acme-tasima-yonetim/plan.md': BODY + 'P1FOLDER\n',
            'notes/isler/p3.md': frontmatter({'title': 'p3', 'project': 'ACME-TASIMA-YONET\u0130M'}, BODY + 'P3TURKISH\n'),
            'notes/isler/p3b.md': frontmatter({'title': 'p3b', 'project': 'acme\u2010tasima\u2010yonetim'}, BODY + 'P3HYPHEN\n'),
            'notes/isler/p3c.md': frontmatter({'title': 'p3c', 'project': '\uff41\uff43\uff4d\uff45-tasima-yonetim'},
                                              BODY + 'P3FULLWIDTH\n'),
            'notes/isler/p3g.md': frontmatter({'title': 'p3g', 'Firma': 'acme'}, BODY + 'P3KEYCASE\n'),
            'notes/isler/p3i.md': frontmatter({'title': 'p3i', 'proje': 'acme-tasima-yonetim'}, BODY + 'P3PROJEKEY\n'),
            'notes/isler/p3j.md': frontmatter({'title': 'p3j', 'Proje': 'Acme-Tasima-Yonetim'}, BODY + 'P3PROJECASE\n'),
            'notes/isler/yaml3.md': '---\ntitle: yaml3\nfirma: "[[acme]]"\n---\n' + BODY + 'P6YAMLLINK\n',
            'firmalar/acme.md': BODY + 'P4SIBLINGFILE\n',
        }
        for source, text in notes.items():
            self.write(source, text)
        # The engine may refuse a list-valued project; wherever it is indexed it is acme's.
        self.write('notes/isler/p3e.md', frontmatter({'title': 'p3e', 'project': ['acme-tasima-yonetim']}, BODY + 'P3LIST\n'))
        self.write('notes/isler/p3d.md', frontmatter({'title': 'p3d', 'project': 'acme-tasima-yonetim/sub'}, BODY + 'P3SUB\n'))
        self.write('notes/isler/serbest.md', frontmatter({'title': 'serbest', 'project': 'Serbest Proje'}, BODY + 'FREEFORM\n'))
        self.write('notes/isler/duz.md', frontmatter({'title': 'duz', 'project': 'duz-proje'}, BODY + 'PLAINID\n'))
        self.resync()
        markers = [text.split()[-1] for text in notes.values()]
        unscoped, beta, acme = self.texts(), self.texts(firma='beta'), self.texts(firma='acme')
        for marker in markers:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, unscoped)
                self.assertNotIn(marker, beta)
                self.assertIn(marker, acme)
        # A value that is not a plain id is strict-unknown: hidden even in acme, shown to all firms
        # or to its exact project scope.
        self.assertNotIn('P3LIST', unscoped)
        self.assertNotIn('P3LIST', beta)
        self.assertNotIn('P3SUB', acme)
        self.assertIn('P3SUB', self.texts(all_firms=True))
        self.assertNotIn('FREEFORM', unscoped)
        self.assertIn('FREEFORM', self.texts(project='Serbest Proje'))
        self.assertIn('PLAINID', unscoped)  # an unregistered plain project id stays unaffiliated
        registry = kapsam.load_registry(self.vault)
        self.assertEqual(kapsam.firm_of_record(registry, {'Firma': 'ACME'}), 'acme')
        self.assertEqual(kapsam.firm_of_record(registry, {'proje': 'ACME-TASIMA-YONET\u0130M'}), 'acme')


class FailClosedTest(Helpers):
    """Finding 6: a corrupt registry also hides what the last good copy tied to a firm."""

    def setUp(self):
        super().setUp()
        self.fixture()
        self.write('arsiv/acme-dosyalari/teklif.md', BODY + 'KLASORCANARY\n')
        self.write('notes/acme-tasima-yonetim/plan.md', BODY + 'P1FOLDER\n')
        self.write('notes/isler/baska.md', frontmatter({'title': 'baska', 'project': 'baska-proje'}, BODY + 'OTHERPROJECT\n'))
        data = json.loads(json.dumps(REGISTRY))
        data['firmalar']['acme']['klasorler'].append('arsiv/acme-dosyalari')
        self.registry(data)
        self.resync()
        self.assertIn('KLASORCANARY', self.texts(firma='acme'))  # a valid load leaves the last good copy
        self.snapshot = self.state / kapsam.LASTGOOD_FILE
        self.assertTrue(self.snapshot.is_file())
        self.registry('{broken')
        self.store = runtime.MemoryStore(self.state, self.vault)

    def test_last_good_copy_hides_project_and_folder_links(self):
        text = self.texts()
        for marker in (CANARY, 'KLASORCANARY', 'P1FOLDER'):
            self.assertNotIn(marker, text)
        self.assertIn('GENERALNOTE', text)
        self.assertIn('OTHERPROJECT', text)
        self.assertNotIn(CANARY, self.hook('SessionStart', self.vault, prompt=QUERY))
        result, _ = self.cli('doctor')
        status = result['hamzabeyin_kapsam']
        self.assertEqual((status['status'], status['last_good_snapshot']), ('warning', True))

    def test_without_last_good_copy_every_project_record_is_hidden(self):
        self.snapshot.unlink()
        text = self.texts()
        for marker in (CANARY, 'OTHERPROJECT'):  # notes/<p>/ needs the last good copy to know p
            self.assertNotIn(marker, text)
        self.assertIn('GENERALNOTE', text)
        result, _ = self.cli('doctor')
        self.assertFalse(result['hamzabeyin_kapsam']['last_good_snapshot'])

    def test_doctor_has_no_key_without_registry(self):
        (self.vault / kapsam.REGISTRY_FILE).unlink()
        result, _ = self.cli('doctor')
        self.assertNotIn('hamzabeyin_kapsam', result)


class LinkRedactionTest(Helpers):
    """Finding 11: titled Markdown links, <a href>, reference definitions and title wikilinks."""

    def test_link_forms(self):
        self.fixture()
        self.write('notes/genel/embed.md', BODY + '\n\nbak ![[firmalar/acme/strateji]] P7EMBED\n\n'
                   '[y](../../firmalar/acme/strateji.md "t") P7MDTITLE\n\n'
                   '<a href="firmalar/acme/strateji.md">P7HTML</a>\n\n'
                   '[z]: firmalar/acme/strateji.md P7REF\n\n'
                   '[[Acme strateji]] P7TITLE\n\n'
                   '[g](notes/genel/lojistik.md "genel") P7KEEP\n')
        self.resync()
        text = self.texts()
        for marker in ('P7EMBED', 'P7MDTITLE', 'P7HTML', 'P7REF', 'P7TITLE'):
            self.assertNotIn(marker, text)
        self.assertIn('P7KEEP', text)
        self.assertIn('P7HTML', self.texts(firma='acme'))


@unittest.skipUnless(GIT, 'git yok')
class SenkronVerifyTest(unittest.TestCase):
    """Finding 7: every push re-checks origin, pushurl and the repository's visibility."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = isolated_env(self.base / 'home')
        env['PATH'] = os.pathsep.join([str(Path(GIT).parent), env['PATH']])
        env['GIT_CONFIG_NOSYSTEM'] = '1'
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.vault, self.state = self.base / 'vault', self.base / 'state'
        self.vault.mkdir()
        self.remote = self.base / 'uzak.git'
        subprocess.run([GIT, 'init', '--bare', '--quiet', '-b', 'main', str(self.remote)], check=True, capture_output=True)
        self.git_dir = self.base / 'yerel' / 'vault.git'
        (self.vault / 'notes').mkdir()
        (self.vault / 'notes/a.md').write_bytes(b'Not\n')
        self.hb('senkron', 'kur', '--uzak', self.remote, '--git-dir', self.git_dir)

    def hb(self, *args, code=0):
        result, actual = cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', 'hb',
                                   *map(str, args)], return_result=True)
        self.assertEqual(actual, code, result)
        return result

    def git(self, *args):
        subprocess.run([GIT, '--git-dir', str(self.git_dir), *args], check=True, capture_output=True)

    def test_changed_origin_pushurl_or_public_repo_is_refused(self):
        self.assertIn('gonderildi', self.hb('senkron')['adimlar'])
        other = self.base / 'baska.git'
        subprocess.run([GIT, 'init', '--bare', '--quiet', '-b', 'main', str(other)], check=True, capture_output=True)
        self.git('remote', 'set-url', 'origin', str(other))
        (self.vault / 'notes/b.md').write_bytes(b'Yeni\n')
        self.assertEqual(self.hb('senkron', code=1)['status'], 'reddedildi')
        self.git('remote', 'set-url', 'origin', str(self.remote))
        self.git('config', 'remote.origin.pushurl', str(other))
        self.assertIn('pushurl', self.hb('senkron', code=1)['not'])
        self.git('config', '--unset', 'remote.origin.pushurl')
        with patch.object(hb, 'uzak_gizlilik', return_value='acik'):
            self.assertIn('PUBLIC', self.hb('senkron', code=1)['not'])
        refs = subprocess.run([GIT, '--git-dir', str(other), 'rev-parse', '--verify', '--quiet', 'refs/heads/main'],
                              capture_output=True)
        self.assertNotEqual(refs.returncode, 0)  # nothing ever reached the foreign remote
        self.assertIn('gonderildi', self.hb('senkron')['adimlar'])


class SyncFolderTest(unittest.TestCase):
    """Finding 8: more sync services are recognized as sync folders."""

    def test_services(self):
        import tempfile
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, True)
        paths = ['G:/My Drive/yedek', base / 'GoogleDrive-kurgu@example.com' / 'x', base / 'pCloud Drive' / 'x',
                 base / 'Nextcloud' / 'x', base / 'ownCloud' / 'x', base / 'MEGA' / 'x', base / 'Box' / 'x',
                 base / 'SynologyDrive' / 'x', base / 'Google Drive' / 'x']
        for path in paths:
            with self.subTest(path=str(path)):
                self.assertTrue(hb.senkron_klasoru(path))
                self.assertTrue(merkez.senkron_klasoru(path))
        shared = base / 'paylasim'
        (shared / '.stfolder').mkdir(parents=True)
        self.assertEqual(hb.senkron_klasoru(shared / 'yedek'), 'syncthing')
        self.assertTrue(merkez.senkron_klasoru(shared / 'yedek'))
        self.assertIsNone(hb.senkron_klasoru(base / 'yerel' / 'yedek'))


class SecretPatternTest(unittest.TestCase):
    """Finding 10: password key-value pairs and grouped TCKN."""

    @staticmethod
    def tckn(prefix='123456789'):
        digits = [int(c) for c in prefix]
        digits.append((sum(digits[0:9:2]) * 7 - sum(digits[1:8:2])) % 10)
        digits.append(sum(digits) % 10)
        return ''.join(map(str, digits))

    def test_patterns(self):
        import tempfile
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, True)
        number = self.tckn()
        for text in ('şifre: kuzey123', 'Şifre=guney!42', 'parola: "acme-gizli"', 'pwd=xyz9', 'SIFRE: abc123'):
            with self.subTest(text=text):
                masked, count = secrets.redact('not ' + text + ' son', state)
                self.assertEqual(count, 1)
                self.assertNotIn(text.split(':')[-1].split('=')[-1].strip(' "'), masked)
        for grouped in (number[:3] + ' ' + number[3:6] + ' ' + number[6:9] + ' ' + number[9:],
                        number[:4] + '-' + number[4:8] + '-' + number[8:]):
            masked, count = secrets.redact('kimlik ' + grouped + ' son', state)
            self.assertEqual((masked, count), ('kimlik [TCKN] son', 1))
        bad = number[:-1] + str((int(number[-1]) + 1) % 10)
        self.assertEqual(secrets.redact(bad[:3] + ' ' + bad[3:], state)[1], 0)  # checksum still decides
        for text in ('sifre yok', 'pass: true', 'parola: [REDACTED]'):
            self.assertEqual(secrets.redact(text, state)[1], 0, text)


class SeamMarkerTest(unittest.TestCase):
    """Finding 12: upstream edits carry # HAMZABEYIN: markers."""

    def test_markers(self):
        update = (SCRIPTS / 'beyin_v3_update.py').read_text(encoding='utf-8')
        self.assertIn('# HAMZABEYIN:', update.split('MAX_PACKAGE =')[0])
        for line in (ROOT / 'scripts/beyin_v3.py').read_text(encoding='utf-8').splitlines():
            if 'github.com/' in line and 'docs/v3/' in line:
                self.assertIn('# HAMZABEYIN:', line)


if __name__ == '__main__':
    unittest.main()
