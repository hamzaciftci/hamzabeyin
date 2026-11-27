"""HamzaBeyin `beyin.py hb` kayit komutlari: firma, proje, karar, fikir, arastirma, otomasyon, doktor, cihaz.

Yalniz kurgusal firma/proje adlari kullanilir. Her test kendi gecici vault/state/HOME klasorunu kullanir.
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / 'tests'))
from v3_package_helpers import clean_environ, isolated_env  # noqa: E402

spec = importlib.util.spec_from_file_location('beyin_v3_cli_hb_kayit_test', ROOT / 'scripts/beyin_v3.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import beyin_v3_hamzabeyin as hb  # noqa: E402
from beyin_v3_sync import parse  # noqa: E402


class HbFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home = base / 'home'
        env = clean_environ(**isolated_env(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.vault = base / 'vault'
        self.vault.mkdir()
        self.state = base / 'state'

    def hb(self, *args, code=0):
        result, actual = cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', 'hb', *map(str, args)],
                                  return_result=True)
        self.assertEqual(actual, code, result)
        return result

    def fail_hb(self, *args, contains=None):
        result, code = cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', 'hb', *map(str, args)],
                                return_result=True)
        self.assertNotEqual(code, 0, result)
        if contains:
            self.assertIn(contains, json.dumps(result, ensure_ascii=False))
        return result

    def meta(self, source):
        return parse((self.vault / source).read_text(encoding='utf-8'))[0]

    def registry(self):
        return json.loads((self.vault / '.hamzabeyin.json').read_text(encoding='utf-8'))

    def context(self, query, *extra):
        result, code = cli.main(['--vault', str(self.vault), '--state', str(self.state), '--json', 'context', query, *extra],
                                return_result=True)
        self.assertEqual(code, 0, result)
        return {record.get('source') for record in result['records']}


class FirmaProjeTest(HbFixture):
    def test_firma_ekle_writes_registry_and_note_through_engine(self):
        result = self.hb('firma', 'ekle', 'kurgu-danismanlik', '--ad', 'Kurgu Danismanlik A.S.', '--tur', 'danismanlik')
        self.assertEqual(result['firma']['izolasyon'], 'kati')
        self.assertTrue(result['not_olusturuldu'])
        firma = self.registry()['firmalar']['kurgu-danismanlik']
        self.assertEqual(firma['klasorler'], ['firmalar/kurgu-danismanlik'])
        meta = self.meta('firmalar/kurgu-danismanlik/genel-bakis.md')
        self.assertEqual((meta['kind'], meta['firma']), ('firma', 'kurgu-danismanlik'))
        # Engine projection readback: the note is indexed.
        self.assertTrue((self.state / 'memory.sqlite3').is_file())
        acik = self.hb('firma', 'ekle', 'kendi-urun', '--ad', 'Kendi Urun', '--tur', 'kendi')
        self.assertEqual(acik['firma']['izolasyon'], 'acik')
        liste = self.hb('firma', 'liste')
        self.assertEqual([f['id'] for f in liste['firmalar']], ['kendi-urun', 'kurgu-danismanlik'])
        goster = self.hb('firma', 'goster', 'kendi-urun')
        self.assertEqual(goster['not'], 'firmalar/kendi-urun/genel-bakis.md')

    def test_firma_refusals(self):
        self.hb('firma', 'ekle', 'ornek-marka', '--ad', 'Ornek Marka', '--tur', 'marka')
        self.fail_hb('firma', 'ekle', 'ornek-marka', '--ad', 'X', '--tur', 'marka', contains='zaten var')
        self.fail_hb('firma', 'ekle', 'Buyuk-Harf', '--ad', 'X', '--tur', 'marka')
        self.fail_hb('firma', 'ekle', 'ozel-firma', '--ad', 'X', '--tur', 'diger', contains='hassas')
        self.fail_hb('firma', 'ekle', 'diger-firma', '--ad', 'X', '--tur', 'diger', '--klasor', '../disari', contains='goreli')
        self.fail_hb('firma', 'ekle', 'diger-firma', '--ad', 'X', '--tur', 'diger', '--klasor', 'musteriler/a', contains='hassas')
        self.fail_hb('firma', 'goster', 'yok-firma', contains='bulunamadi')

    def test_firma_guncelle_and_invalid_registry_is_never_overwritten(self):
        self.hb('firma', 'ekle', 'ornek-magaza', '--ad', 'Ornek Magaza', '--tur', 'magaza')
        result = self.hb('firma', 'guncelle', 'ornek-magaza', '--izolasyon', 'acik', '--klasor', 'magaza-notlari')
        self.assertTrue(result['not_guncellendi'])
        self.assertEqual(self.registry()['firmalar']['ornek-magaza']['izolasyon'], 'acik')
        self.assertEqual(self.meta('firmalar/ornek-magaza/genel-bakis.md')['izolasyon'], 'acik')
        self.assertEqual(self.hb('firma', 'guncelle', 'ornek-magaza')['eylem'], 'degismedi')
        # A second firm claiming the same folder makes the registry invalid: refused, file unchanged.
        self.hb('firma', 'ekle', 'ikinci-firma', '--ad', 'Ikinci', '--tur', 'diger')
        before = (self.vault / '.hamzabeyin.json').read_bytes()
        self.fail_hb('firma', 'guncelle', 'ikinci-firma', '--klasor', 'magaza-notlari')
        self.assertEqual((self.vault / '.hamzabeyin.json').read_bytes(), before)
        (self.vault / '.hamzabeyin.json').write_text('{"schema": 1, "firmalar": [}', encoding='utf-8')
        broken = (self.vault / '.hamzabeyin.json').read_bytes()
        self.fail_hb('firma', 'ekle', 'ucuncu', '--ad', 'U', '--tur', 'diger')
        self.assertEqual((self.vault / '.hamzabeyin.json').read_bytes(), broken)
        doktor = self.hb('doktor', code=1)
        self.assertTrue(any('kayit defteri gecersiz' in s for s in doktor['sorunlar']))

    def test_proje_ekle_never_overwrites_existing_overview_and_binds_scope(self):
        self.hb('firma', 'ekle', 'kurgu-ajans', '--ad', 'Kurgu Ajans', '--tur', 'danismanlik')
        result = self.hb('proje', 'ekle', 'kurgu-site', '--ad', 'Kurgu Site', '--firma', 'kurgu-ajans',
                         '--repo', 'https://example.com/kurgu-site.git')
        self.assertTrue(result['not_olusturuldu'])
        self.assertEqual(result['proje_kapsami'], 'eklendi')
        meta = self.meta('notes/kurgu-site/genel-bakis.md')
        self.assertEqual((meta['kind'], meta['project'], meta['firma'], meta['durum']), ('proje', 'kurgu-site', 'kurgu-ajans', 'aktif'))
        self.assertEqual(self.registry()['firmalar']['kurgu-ajans']['projeler'], ['kurgu-site'])
        scopes = json.loads((self.vault / '.beyin-projects.json').read_text(encoding='utf-8'))
        self.assertEqual(scopes['folders']['notes/kurgu-site'], 'kurgu-site')
        # An existing hand-written overview is preserved byte for byte.
        (self.vault / 'notes/eski-proje').mkdir(parents=True)
        human = '---\ntitle: Eski proje\n---\nElle yazilmis genel bakis.\n'
        (self.vault / 'notes/eski-proje/genel-bakis.md').write_text(human, encoding='utf-8')
        result = self.hb('proje', 'ekle', 'eski-proje', '--firma', 'kurgu-ajans')
        self.assertTrue(result['not_korundu'])
        self.assertFalse(result['not_olusturuldu'])
        self.assertEqual((self.vault / 'notes/eski-proje/genel-bakis.md').read_text(encoding='utf-8'), human)
        self.fail_hb('proje', 'ekle', 'kurgu-site', '--firma', 'kurgu-ajans', contains='zaten')
        self.fail_hb('proje', 'ekle', 'yeni', '--firma', 'yok-firma', contains='kayit defterinde yok')
        liste = self.hb('proje', 'liste')
        self.assertEqual({p['id']: p['firma'] for p in liste['projeler']}, {'eski-proje': 'kurgu-ajans', 'kurgu-site': 'kurgu-ajans'})
        self.assertEqual(self.hb('proje', 'goster', 'kurgu-site')['proje']['repo'], 'https://example.com/kurgu-site.git')

    def test_proje_ekle_firmless_existing_note_only_binds_scope(self):
        # The fix hb doktor suggests for an unregistered notes/<id> folder must work without a firm.
        (self.vault / 'notes/kisisel-arac').mkdir(parents=True)
        human = '---\ntitle: Kisisel arac\n---\nElle yazilmis.\n'
        (self.vault / 'notes/kisisel-arac/genel-bakis.md').write_text(human, encoding='utf-8')
        self.hb('firma', 'ekle', 'kurgu-ajans', '--ad', 'Kurgu Ajans', '--tur', 'danismanlik')
        uyarilar = ' '.join(self.hb('doktor')['uyarilar'])
        self.assertIn('notes/kisisel-arac', uyarilar)
        result = self.hb('proje', 'ekle', 'kisisel-arac', '--ad', 'Kisisel Arac')
        self.assertEqual((result['firma'], result['not_korundu'], result['not_olusturuldu'], result['proje_kapsami']),
                         (None, True, False, 'eklendi'))
        self.assertEqual((self.vault / 'notes/kisisel-arac/genel-bakis.md').read_text(encoding='utf-8'), human)
        self.assertEqual(self.registry()['firmalar']['kurgu-ajans'].get('projeler', []), [])
        self.assertNotIn('notes/kisisel-arac', ' '.join(self.hb('doktor')['uyarilar']).split('firmaya bagli')[0])

    def test_proje_bagla_moves_between_firms(self):
        self.hb('firma', 'ekle', 'firma-a', '--ad', 'A', '--tur', 'danismanlik')
        self.hb('firma', 'ekle', 'firma-b', '--ad', 'B', '--tur', 'kendi')
        self.hb('proje', 'ekle', 'tasinan', '--firma', 'firma-a', '--kapsam-yok')
        result = self.hb('proje', 'bagla', 'tasinan', '--firma', 'firma-b', '--durum', 'beklemede')
        self.assertEqual((result['onceki_firma'], result['firma']), ('firma-a', 'firma-b'))
        registry = self.registry()['firmalar']
        self.assertEqual((registry['firma-a']['projeler'], registry['firma-b']['projeler']), ([], ['tasinan']))
        meta = self.meta('notes/tasinan/genel-bakis.md')
        self.assertEqual((meta['firma'], meta['durum']), ('firma-b', 'beklemede'))
        self.hb('proje', 'bagla', 'tasinan', '--firmasiz')
        self.assertNotIn('firma', self.meta('notes/tasinan/genel-bakis.md'))
        self.assertEqual(self.registry()['firmasiz_projeler'], ['tasinan'])
        self.fail_hb('proje', 'bagla', 'yok-proje', '--firma', 'firma-a', contains='bulunamadi')

    def test_deliberately_firmless_project_silences_doktor_and_firm_link_clears_it(self):
        self.hb('firma', 'ekle', 'kuzey', '--ad', 'Kuzey', '--tur', 'danismanlik')
        self.hb('proje', 'ekle', 'kisisel-arac', '--kapsam-yok')
        # Elle yazilmis (kind proje olmayan) ama proje kapsaminda duran bir not da isaretlenebilir.
        (self.vault / 'notes/elle-proje').mkdir(parents=True)
        (self.vault / 'notes/elle-proje/genel-bakis.md').write_text('# Elle\n', encoding='utf-8')
        (self.vault / '.beyin-projects.json').write_text(json.dumps({'folders': {'notes/elle-proje': 'elle-proje'}}),
                                                         encoding='utf-8')
        kod = 1 if hb.cihaz_kontrol(self.vault, self.state)['sorunlar'] else 0
        uyari = ' '.join(self.hb('doktor', code=kod)['uyarilar'])
        self.assertIn('kisisel-arac', uyari)
        self.assertIn('elle-proje', uyari)
        self.assertIn('--firmasiz', uyari)
        self.hb('proje', 'bagla', 'kisisel-arac', '--firmasiz')
        self.hb('proje', 'bagla', 'elle-proje', '--firmasiz')
        self.hb('proje', 'bagla', 'elle-proje', '--firmasiz')  # ikinci kez: tekrar eklenmez
        self.assertEqual(self.registry()['firmasiz_projeler'], ['elle-proje', 'kisisel-arac'])
        self.assertEqual((self.vault / 'notes/elle-proje/genel-bakis.md').read_text(encoding='utf-8'), '# Elle\n')
        doktor = self.hb('doktor', code=kod)
        self.assertNotIn('firmaya bagli olmayan', ' '.join(doktor['uyarilar']))
        self.assertEqual(doktor['bilincli_firmasiz'], ['elle-proje', 'kisisel-arac'])
        # Firmaya baglaninca bilincli firmasiz listesinden cikar.
        self.hb('proje', 'bagla', 'kisisel-arac', '--firma', 'kuzey')
        self.assertEqual(self.registry()['firmasiz_projeler'], ['elle-proje'])
        self.assertEqual(self.registry()['firmalar']['kuzey']['projeler'], ['kisisel-arac'])
        self.assertEqual(self.hb('doktor', code=kod)['bilincli_firmasiz'], ['elle-proje'])

    def test_inconsistent_or_malformed_firmless_list_is_reported_not_fatal(self):
        self.hb('firma', 'ekle', 'kuzey', '--ad', 'Kuzey', '--tur', 'danismanlik')
        self.hb('proje', 'ekle', 'ortak', '--firma', 'kuzey', '--kapsam-yok')
        data = self.registry()
        data['firmasiz_projeler'] = ['ortak']
        (self.vault / '.hamzabeyin.json').write_text(json.dumps(data), encoding='utf-8')
        kod = 1 if hb.cihaz_kontrol(self.vault, self.state)['sorunlar'] else 0
        doktor = self.hb('doktor', code=kod)
        self.assertTrue(any('hem firmasiz isaretli hem firma kuzey' in u for u in doktor['uyarilar']), doktor['uyarilar'])
        self.assertEqual(doktor['bilincli_firmasiz'], [])
        # Izolasyon kapisi listeyi okumaz: kapsam modulu projeyi hala kati firmaya ait sayar.
        import beyin_v3_kapsam as kapsam
        self.assertEqual(kapsam.firm_of_project(kapsam.load_registry(self.vault), 'ortak'), 'kuzey')
        self.assertTrue(kapsam.is_strict(kapsam.load_registry(self.vault), 'kuzey'))
        # Harf farki celiskiyi gizlemez.
        data['firmasiz_projeler'] = ['ORTAK']
        (self.vault / '.hamzabeyin.json').write_text(json.dumps(data), encoding='utf-8')
        doktor = self.hb('doktor', code=kod)
        self.assertTrue(any('hem firmasiz isaretli hem firma kuzey' in u for u in doktor['uyarilar']), doktor['uyarilar'])
        self.assertEqual(doktor['bilincli_firmasiz'], [])
        # Bozuk bicim: doktor uyarir, yazan komutlar reddeder (sessizce ezmez).
        self.hb('proje', 'ekle', 'baska', '--kapsam-yok')
        for bozuk in ('ortak', {'bozuk': 1}, ['ortak', 3]):
            data['firmasiz_projeler'] = bozuk
            (self.vault / '.hamzabeyin.json').write_text(json.dumps(data), encoding='utf-8')
            doktor = self.hb('doktor', code=kod)
            self.assertTrue(any('firmasiz_projeler gecersiz' in u for u in doktor['uyarilar']), doktor['uyarilar'])
            self.fail_hb('proje', 'bagla', 'baska', '--firmasiz', contains='firmasiz_projeler gecersiz')
            self.assertEqual(self.registry()['firmasiz_projeler'], bozuk)

    def test_firmless_mark_keeps_the_unmapped_folder_warning_and_proje_ekle_clears_it(self):
        self.hb('firma', 'ekle', 'kuzey', '--ad', 'Kuzey', '--tur', 'danismanlik')
        # Kapsamda olmayan, kind proje olmayan dagnik bir klasor: isaretlense de eslenmemis uyarisi kalir.
        (self.vault / 'notes/daginik').mkdir(parents=True)
        (self.vault / 'notes/daginik/genel-bakis.md').write_text('# Daginik\n', encoding='utf-8')
        self.hb('proje', 'bagla', 'daginik', '--firmasiz')
        kod = 1 if hb.cihaz_kontrol(self.vault, self.state)['sorunlar'] else 0
        self.assertIn('notes/daginik', ' '.join(self.hb('doktor', code=kod)['uyarilar']))
        # proje ekle --firma, projeyi bilincli firmasiz listesinden cikarir.
        self.hb('proje', 'ekle', 'daginik', '--firma', 'kuzey', '--kapsam-yok')
        self.assertEqual(self.registry()['firmasiz_projeler'], [])
        self.assertNotIn('hem firmasiz', ' '.join(self.hb('doktor', code=kod)['uyarilar']))


class KararTest(HbFixture):
    def setUp(self):
        super().setUp()
        self.hb('firma', 'ekle', 'kurgu-holding', '--ad', 'Kurgu Holding', '--tur', 'danismanlik')
        self.hb('proje', 'ekle', 'kurgu-panel', '--firma', 'kurgu-holding')

    def test_supersede_chain_and_firm_derived_from_project(self):
        first = self.hb('karar', 'ekle', '--baslik', 'Veritabani secimi', '--karar', 'SQLite kullan',
                        '--gerekce', 'Tek dosya, yerel', '--alternatif', 'PostgreSQL', '--alternatif', 'Dosya',
                        '--proje', 'kurgu-panel', '--kaynak', 'notes/kurgu-panel/genel-bakis.md', '--id', 'k-veritabani')
        meta = self.meta(first['source'])
        self.assertEqual((meta['kind'], meta['status'], meta['project'], meta['firma']),
                         ('decision', 'aktif', 'kurgu-panel', 'kurgu-holding'))
        self.assertEqual(meta['kaynaklar'], ['notes/kurgu-panel/genel-bakis.md'])
        body = (self.vault / first['source']).read_text(encoding='utf-8')
        for heading in ('## Karar', '## Gerekce', '## Alternatifler', '## Sonuc'):
            self.assertIn(heading, body)
        second = self.hb('karar', 'degistir', 'k-veritabani', '--karar', 'PostgreSQL kullan', '--gerekce', 'Cok kullanici')
        self.assertTrue(second['eski_guncellendi'])
        old = self.meta('kararlar/k-veritabani.md')
        self.assertEqual((old['status'], old['yerine']), ('degisti', second['yeni']))
        new = self.meta(second['source'])
        self.assertEqual((new['supersedes'], new['status'], new['firma']), (['k-veritabani'], 'aktif', 'kurgu-holding'))
        third = self.hb('karar', 'degistir', second['yeni'], '--karar', 'Bulut veritabani', '--yeni-id', 'k-veritabani-3')
        # Strict firm records: goster/gecmis need the explicit scope, exactly like liste.
        self.fail_hb('karar', 'gecmis', 'k-veritabani', contains='kapsami disinda')
        chain = self.hb('karar', 'gecmis', 'k-veritabani', '--firma', 'kurgu-holding')
        self.assertEqual([item['id'] for item in chain['zincir']], ['k-veritabani', second['yeni'], 'k-veritabani-3'])
        self.assertEqual(chain['guncel'], 'k-veritabani-3')
        self.assertEqual(self.hb('karar', 'gecmis', 'k-veritabani-3', '--tum-firmalar')['zincir'], chain['zincir'])
        self.fail_hb('karar', 'degistir', 'k-veritabani', '--karar', 'tekrar', contains='yalniz aktif')
        aktif = self.hb('karar', 'liste', '--firma', 'kurgu-holding', '--durum', 'aktif')
        self.assertEqual([r['id'] for r in aktif['kayitlar']], [third['yeni']])
        self.fail_hb('karar', 'goster', 'k-veritabani', contains='kapsami disinda')
        self.assertEqual(self.hb('karar', 'goster', 'k-veritabani', '--firma', 'kurgu-holding')['karar']['status'], 'degisti')

    def test_karar_refusals_and_strict_listing(self):
        self.fail_hb('karar', 'ekle', '--baslik', 'X', '--karar', 'Y', '--kaynak', 'notes/yok.md', contains='bulunamadi')
        self.fail_hb('karar', 'ekle', '--baslik', 'X', '--karar', 'Y', '--kaynak', '../disari.md', contains='goreli')
        self.fail_hb('karar', 'ekle', '--baslik', 'X', '--karar', 'Y', '--firma', 'yok-firma', contains='kayit defterinde yok')
        self.hb('firma', 'ekle', 'baska-firma', '--ad', 'Baska', '--tur', 'danismanlik')
        self.fail_hb('karar', 'ekle', '--baslik', 'X', '--karar', 'Y', '--proje', 'kurgu-panel', '--firma', 'baska-firma',
                     contains='celisiyor')
        self.hb('karar', 'ekle', '--baslik', 'Gizli plan', '--karar', 'Z', '--proje', 'kurgu-panel')
        self.hb('karar', 'ekle', '--baslik', 'Genel kural', '--karar', 'Her zaman test')
        unscoped = self.hb('karar', 'liste')
        self.assertEqual([r['title'] for r in unscoped['kayitlar']], ['Genel kural'])
        self.assertEqual(unscoped['kapsam_disi'], 1)
        self.assertEqual(len(self.hb('karar', 'liste', '--tum-firmalar')['kayitlar']), 2)
        self.assertEqual(len(self.hb('karar', 'liste', '--firma', 'baska-firma')['kayitlar']), 0)
        self.fail_hb('karar', 'goster', 'k-yok', contains='bulunamadi')

    def test_context_flags_reach_the_firm_gate(self):
        self.hb('karar', 'ekle', '--baslik', 'Zeplin rengi', '--karar', 'Zeplin mor olacak', '--proje', 'kurgu-panel')
        source = next(iter((self.vault / 'kararlar').glob('*.md'))).relative_to(self.vault).as_posix()
        self.assertNotIn(source, self.context('zeplin mor'))
        self.assertIn(source, self.context('zeplin mor', '--firma', 'kurgu-holding'))
        self.assertIn(source, self.context('zeplin mor', '--tum-firmalar'))


class FikirArastirmaTest(HbFixture):
    def test_fikir_lifecycle_appends_dated_history(self):
        result = self.hb('fikir', 'ekle', '--baslik', 'Kurgu abonelik kutusu', '--tur', 'saas', '--not', 'ilk dusunce')
        meta = self.meta(result['source'])
        self.assertEqual((meta['kind'], meta['tur'], meta['durum']), ('idea', 'saas', 'ham'))
        self.hb('fikir', 'guncelle', result['id'], '--durum', 'degerlendiriliyor', '--not', 'pazar arastirmasi')
        body = (self.vault / result['source']).read_text(encoding='utf-8')
        self.assertIn('## Gecmis', body)
        self.assertIn('durum ham -> degerlendiriliyor; pazar arastirmasi', body)
        self.assertEqual(self.meta(result['source'])['durum'], 'degerlendiriliyor')
        self.assertEqual([r['id'] for r in self.hb('fikir', 'liste', '--durum', 'degerlendiriliyor')['kayitlar']], [result['id']])
        self.assertEqual(self.hb('fikir', 'liste', '--tur', 'is')['kayitlar'], [])
        self.fail_hb('fikir', 'guncelle', result['id'], contains='guncellenecek alan yok')
        self.fail_hb('fikir', 'ekle', '--baslik', 'X', '--tur', 'uydurma')
        second = self.hb('fikir', 'ekle', '--baslik', 'Kurgu abonelik kutusu', '--tur', 'is')
        self.assertNotEqual(second['id'], result['id'])

    def test_arastirma_accepts_urls_and_existing_refs(self):
        (self.vault / 'notes').mkdir()
        (self.vault / 'notes/kaynak.md').write_text('Kaynak notu\n', encoding='utf-8')
        result = self.hb('arastirma', 'ekle', '--baslik', 'Rakip analizi', '--konu', 'kurgu pazar',
                         '--kaynak', 'https://example.com/rapor', '--kaynak', 'notes/kaynak.md', '--ozet', 'Uc rakip var')
        meta = self.meta(result['source'])
        self.assertEqual((meta['kind'], meta['konu']), ('research', 'kurgu pazar'))
        self.assertEqual(meta['kaynaklar'], ['https://example.com/rapor', 'notes/kaynak.md'])
        self.fail_hb('arastirma', 'ekle', '--baslik', 'X', '--konu', 'Y', '--kaynak', 'notes/yok.md', contains='bulunamadi')
        self.fail_hb('arastirma', 'ekle', '--baslik', 'X', '--konu', 'Y', '--kaynak', 'ftp://example.com/a', contains='kaynak')
        self.assertEqual(self.hb('arastirma', 'liste')['sayi'], 1)


class OtomasyonTest(HbFixture):
    def ekle(self, *extra):
        return self.hb('otomasyon', 'ekle', 'gunluk-rapor', '--amac', 'Gunluk ozet uret', '--zamanlayici-tur', 'schtasks',
                       '--zamanlayici-ad', 'HB Gunluk Rapor', '--siklik', 'gunluk 09:00', '--yetki', 'vault-okuma', *extra)

    def test_aktif_requires_real_scheduler_verification(self):
        result = self.ekle()
        self.assertEqual(result['durum'], 'plan')
        meta = self.meta('otomasyonlar/gunluk-rapor.md')
        for field in ('amac', 'calisma_alani', 'yetkiler', 'siklik', 'durum', 'zamanlayici', 'dis_sistem', 'yetki_onayi',
                      'son_calisma', 'son_sonuc', 'hata_sayisi', 'fayda'):
            self.assertIn(field, meta)
        self.fail_hb('otomasyon', 'guncelle', 'gunluk-rapor', '--durum', 'aktif', contains='dogrula')
        missing = subprocess.CompletedProcess([], 1, '', 'ERROR: The system cannot find the file specified.')
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', return_value=missing) as run:
            result = self.hb('otomasyon', 'dogrula', 'gunluk-rapor', '--aktif-et')
        self.assertEqual(run.call_args[0][0], ['schtasks', '/Query', '/TN', 'HB Gunluk Rapor', '/FO', 'LIST'])
        self.assertEqual(run.call_args[1]['timeout'], hb.KOMUT_SURESI)
        self.assertFalse(result['bulundu'])
        self.assertEqual(result['durum'], 'plan')
        found = subprocess.CompletedProcess([], 0, 'TaskName: \\HB Gunluk Rapor\nStatus: Ready\n', '')
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', return_value=found):
            result = self.hb('otomasyon', 'dogrula', 'gunluk-rapor', '--aktif-et')
        self.assertTrue(result['bulundu'])
        self.assertEqual(self.meta('otomasyonlar/gunluk-rapor.md')['durum'], 'aktif')
        self.assertEqual(self.hb('doktor', code=self.cihaz_kodu())['sorunlar'], self.cihaz_sorunlari())
        # A later failed verification never leaves it active.
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', return_value=missing):
            self.assertEqual(self.hb('otomasyon', 'dogrula', 'gunluk-rapor')['durum'], 'plan')
        # Hand-edited "aktif" without verification is reported by doktor.
        self.hb('otomasyon', 'ekle', 'elle-aktif', '--amac', 'X', '--zamanlayici-tur', 'cron', '--zamanlayici-ad', 'elle')
        path = self.vault / 'otomasyonlar/elle-aktif.md'
        path.write_text(path.read_text(encoding='utf-8').replace('"durum": "plan"', '"durum": "aktif"'), encoding='utf-8')
        self.assertTrue(any('elle-aktif' in s for s in self.hb('doktor', code=1)['sorunlar']))

    def cihaz_sorunlari(self):
        return ['cihaz: ' + s for s in hb.cihaz_kontrol(self.vault, self.state)['sorunlar']]

    def cihaz_kodu(self):
        return 1 if self.cihaz_sorunlari() else 0

    def test_dis_sistem_requires_explicit_consent(self):
        self.ekle('--dis-sistem', 'evet')
        found = subprocess.CompletedProcess([], 0, 'TaskName: HB Gunluk Rapor\n', '')
        with patch.object(hb.sys, 'platform', 'win32'), patch.object(hb.subprocess, 'run', return_value=found):
            result = self.hb('otomasyon', 'dogrula', 'gunluk-rapor', '--aktif-et')
        self.assertEqual(result['durum'], 'plan')
        self.assertIn('yetki onayi', result['aktif_edilmedi'])
        self.fail_hb('otomasyon', 'guncelle', 'gunluk-rapor', '--durum', 'aktif', contains='yetki onayi')
        self.fail_hb('otomasyon', 'guncelle', 'gunluk-rapor', '--yetki-onayi-kim', 'Kurgu Kisi', contains='birlikte')
        result = self.hb('otomasyon', 'guncelle', 'gunluk-rapor', '--durum', 'aktif', '--yetki-onayi-kim', 'Kurgu Kisi',
                         '--yetki-onayi-kapsam', 'yalniz e-posta taslagi')
        self.assertEqual(result['durum'], 'aktif')
        onay = self.meta('otomasyonlar/gunluk-rapor.md')['yetki_onayi']
        self.assertEqual((onay['kim'], onay['kapsam']), ('Kurgu Kisi', 'yalniz e-posta taslagi'))
        self.assertTrue(onay['ne_zaman'])
        # Changing the scheduler invalidates the verification and drops it back to plan.
        result = self.hb('otomasyon', 'guncelle', 'gunluk-rapor', '--zamanlayici-ad', 'Baska Gorev')
        self.assertEqual(result['durum'], 'plan')

    def test_claude_scheduled_and_other_schedulers(self):
        self.hb('otomasyon', 'ekle', 'bulut-gorev', '--amac', 'X', '--zamanlayici-tur', 'claude-scheduled', '--zamanlayici-ad', 'g1')
        with patch.object(hb.subprocess, 'run') as run:
            result = self.hb('otomasyon', 'dogrula', 'bulut-gorev', '--aktif-et')
        run.assert_not_called()
        self.assertEqual(result['durum'], 'plan')
        self.assertIn('dogrulanamaz', result['not'])
        listing = subprocess.CompletedProcess([], 0, 'PID\tStatus\tLabel\n-\t0\tcom.kurgu.hb\n', '')
        with patch.object(hb.subprocess, 'run', return_value=listing):
            self.assertTrue(hb.zamanlayici_sorgula('launchd', 'com.kurgu.hb', 'darwin')['bulundu'])
            self.assertFalse(hb.zamanlayici_sorgula('launchd', 'com.kurgu', 'darwin')['bulundu'])
        crontab = subprocess.CompletedProcess([], 0, '# hb-yedek eski\n0 9 * * * python3 beyin.py hb yedek al # hb-yedek\n', '')
        with patch.object(hb.subprocess, 'run', return_value=crontab):
            self.assertTrue(hb.zamanlayici_sorgula('cron', 'hb yedek al', 'linux')['bulundu'])
            self.assertFalse(hb.zamanlayici_sorgula('cron', 'eski', 'linux')['bulundu'])
        with patch.object(hb.subprocess, 'run', side_effect=subprocess.TimeoutExpired('x', 1)):
            self.assertFalse(hb.zamanlayici_sorgula('cron', 'a', 'linux')['bulundu'])
        self.assertFalse(hb.zamanlayici_sorgula('schtasks', 'a', 'linux')['bulundu'])

    def test_calisma_records_results(self):
        self.ekle()
        self.hb('otomasyon', 'calisma', 'gunluk-rapor', '--sonuc', 'hata', '--ozet', 'ag yok')
        result = self.hb('otomasyon', 'calisma', 'gunluk-rapor', '--sonuc', 'ok', '--ozet', 'rapor yazildi')
        self.assertEqual(result['hata_sayisi'], 1)
        meta = self.meta('otomasyonlar/gunluk-rapor.md')
        self.assertEqual(meta['son_sonuc'], {'durum': 'ok', 'ozet': 'rapor yazildi'})
        self.assertEqual(meta['hata_sayisi'], 1)
        self.assertTrue(meta['son_calisma'])
        body = (self.vault / 'otomasyonlar/gunluk-rapor.md').read_text(encoding='utf-8')
        self.assertEqual(body.count(' hata: ag yok'), 1)
        self.assertIn(' ok: rapor yazildi', body)
        self.assertEqual([r['id'] for r in self.hb('otomasyon', 'liste', '--durum', 'plan')['kayitlar']], ['gunluk-rapor'])
        self.fail_hb('otomasyon', 'ekle', 'gunluk-rapor', '--amac', 'tekrar', contains='zaten var')
        self.fail_hb('otomasyon', 'calisma', 'yok', '--sonuc', 'ok', '--ozet', 'x', contains='bulunamadi')


class ProjeDurumTest(HbFixture):
    def test_brief_collects_project_records_through_the_firm_gate(self):
        self.hb('firma', 'ekle', 'kurgu-a', '--ad', 'Kurgu A', '--tur', 'danismanlik')
        self.hb('firma', 'ekle', 'kurgu-b', '--ad', 'Kurgu B', '--tur', 'danismanlik')
        self.hb('proje', 'ekle', 'proje-a', '--firma', 'kurgu-a', '--ad', 'Proje A')
        self.hb('proje', 'ekle', 'proje-b', '--firma', 'kurgu-b')
        sync = hb.Baglam(self.vault, self.state, cli.load_sync).sync
        sync.task_create('tasks/a-acik.md', 'Acik is', {'id': 'a-acik', 'status': 'active', 'owner': 'Kurgu', 'project': 'proje-a'})
        sync.task_create('tasks/a-bitti.md', 'Bitti', {'id': 'a-bitti', 'status': 'done', 'owner': 'Kurgu', 'project': 'proje-a'})
        sync.task_create('tasks/b-acik.md', 'B isi', {'id': 'b-acik', 'status': 'active', 'owner': 'Kurgu', 'project': 'proje-b'})
        self.hb('karar', 'ekle', '--baslik', 'A karari', '--karar', 'Evet', '--proje', 'proje-a', '--id', 'k-a')
        self.hb('karar', 'ekle', '--baslik', 'B karari', '--karar', 'Hayir', '--proje', 'proje-b', '--id', 'k-b')
        sync.receipt('kurgu-a-1', 'Proje A ilerledi', ['notes/proje-a/genel-bakis.md'], 'manual')
        sync.receipt('kurgu-karisik', 'Karisik', ['notes/proje-a/genel-bakis.md', 'notes/proje-b/genel-bakis.md'], 'manual')
        companion = self.vault / 'Companion'
        companion.mkdir()
        (companion / 'Last-Session.md').write_text(
            '# Last Session\n\n## 2026-11-20 10:00 · proje-a · abcd1234\nproje-a icin tasarim bitti.\n\n'
            '## 2026-11-19 10:00 · proje-b · efgh5678\nproje-a ile proje-b karsilastirildi.\n\n'
            '## 2026-11-18 10:00 · genel\nBaska konu.\n', encoding='utf-8')
        brief = self.hb('proje', 'durum', 'proje-a')
        self.assertEqual(brief['firma'], 'kurgu-a')
        self.assertEqual(brief['genel_bakis']['source'], 'notes/proje-a/genel-bakis.md')
        self.assertEqual([t['id'] for t in brief['acik_gorevler']], ['a-acik'])
        self.assertEqual([d['id'] for d in brief['aktif_kararlar']], ['k-a'])
        self.assertEqual(len(brief['son_receiptler']), 1)
        self.assertIn('Proje A ilerledi', brief['son_receiptler'][0]['ozet'])
        self.assertEqual(len(brief['last_session_kartlari']), 1)
        self.assertIn('tasarim bitti', brief['last_session_kartlari'][0])
        self.fail_hb('proje', 'durum', 'yok-proje', contains='bulunamadi')


class DoktorCihazTest(HbFixture):
    def test_doktor_reports_mapping_gaps(self):
        (self.vault / 'notes/kayitsiz').mkdir(parents=True)
        (self.vault / 'notes/kisiler').mkdir(parents=True)
        self.hb('proje', 'ekle', 'firmasiz-proje', '--kapsam-yok')
        registry = {'schema': 1, 'firmalar': {'bos-firma': {'ad': 'Bos', 'tur': 'danismanlik', 'izolasyon': 'kati',
                                                             'projeler': ['hayalet'], 'klasorler': []}}}
        (self.vault / '.hamzabeyin.json').write_text(json.dumps(registry), encoding='utf-8')
        result = self.hb('doktor', code=1 if hb.cihaz_kontrol(self.vault, self.state)['sorunlar'] else 0)
        text = '\n'.join(result['uyarilar'])
        self.assertIn('notes/kayitsiz', text)
        self.assertNotIn('notes/kisiler', text)
        self.assertIn('firmasiz-proje', text)
        self.assertIn('bos-firma icin klasorler bos', text)
        self.assertIn('hayalet', text)

    def test_cihaz_kontrol_flags_sync_folder_state_and_foreign_pin(self):
        result = hb.cihaz_kontrol(self.vault, self.state)
        self.assertEqual(result['status'], 'ok', result)
        (self.vault / '.beyin-runtime.json').write_text(json.dumps({'state': '/Users/kurgu/yok/state', 'schema': 1}), encoding='utf-8')
        synced = Path(self.tmp.name) / 'OneDrive' / 'state'
        result = hb.cihaz_kontrol(self.vault, synced)
        self.assertEqual(result['status'], 'sorunlu')
        self.assertTrue(any('senkron klasorunde' in s for s in result['sorunlar']))
        self.assertTrue(any('bu cihazda yok' in s for s in result['sorunlar']))
        code_result, code = cli.main(['--vault', str(self.vault), '--state', str(synced), '--json', 'hb', 'cihaz', 'kontrol'],
                                     return_result=True)
        self.assertEqual(code, 1)
        for key in ('cihaz', 'isletim_sistemi', 'python', 'vault', 'state', 'runtime_pini'):
            self.assertIn(key, code_result)

    def test_cihaz_kontrol_warns_about_msix_virtualized_state(self):
        packaged = Path(os.environ['LOCALAPPDATA']) / 'Packages' / 'Kurgu.App_abc' / 'LocalCache' / 'Local' / 'beyin-v3' / 'k'
        packaged.mkdir(parents=True)
        (self.vault / '.beyin-runtime.json').write_text(json.dumps({'state': str(packaged), 'schema': 1}), encoding='utf-8')
        result = hb.cihaz_kontrol(self.vault, packaged)
        self.assertTrue(result['runtime_pini']['msix_sanal'])
        self.assertTrue(result['state_msix_sanal'])
        self.assertEqual(sum('MSIX' in w for w in result['uyarilar']), 1)
        self.assertTrue(any('hb_state_tasi.py' in w for w in result['uyarilar']))  # the permanent fix is named
        self.assertTrue(hb.msix_sanal('C:/Users/kullanici/AppData/Local/Packages/Kurgu_x/LocalCache/Local/a'))
        self.assertFalse(hb.msix_sanal('C:/Users/kullanici/AppData/Local/beyin-v3/a'))

    def test_msix_detection_survives_a_differently_written_localappdata(self):
        # CI: state resolve() edilir (/var -> /private/var, RUNNER~1 -> uzun ad), %LOCALAPPDATA% ham kalir.
        local = Path(os.environ['LOCALAPPDATA'])
        packaged = local / 'Packages' / 'Kurgu.App_abc' / 'LocalCache' / 'Local' / 'beyin-v3' / 'k'
        packaged.mkdir(parents=True)
        aliases = [str(local.parent / 'yok' / '..' / local.name)]
        link = Path(self.tmp.name) / 'yerel-baglanti'
        try:
            link.symlink_to(local, target_is_directory=True)
            aliases.append(str(link))
        except (OSError, NotImplementedError):
            pass  # Windows'ta symlink ayricaligi yoksa '..' yazimi ayni hatayi kapsar
        for alias in aliases:
            with self.subTest(alias=alias), patch.dict(os.environ, {'LOCALAPPDATA': alias}):
                self.assertTrue(hb.msix_sanal(packaged))
                self.assertTrue(hb.msix_sanal(Path(alias) / 'Packages' / 'Kurgu.App_abc' / 'LocalCache'))
                self.assertTrue(hb.cihaz_kontrol(self.vault, packaged)['state_msix_sanal'])
                self.assertFalse(hb.msix_sanal(local / 'beyin-v3' / 'k'))

    def test_cli_subprocess_prints_json_and_exit_code(self):
        env = isolated_env(self.home)
        run = subprocess.run([sys.executable, str(ROOT / 'scripts/beyin_v3.py'), '--vault', str(self.vault), '--state',
                              str(self.state), '--json', 'hb', 'firma', 'ekle', 'kurgu-x', '--ad', 'Kurgu X', '--tur', 'kendi'],
                             capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['firma']['izolasyon'], 'acik')
        run = subprocess.run([sys.executable, str(ROOT / 'scripts/beyin_v3.py'), '--vault', str(self.vault), '--state',
                              str(self.state), '--json', 'hb', 'firma', 'ekle', 'kurgu-x', '--ad', 'Kurgu X', '--tur', 'kendi'],
                             capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
        self.assertEqual(run.returncode, 1)
        self.assertIn('zaten var', json.loads(run.stderr)['message'])
        self.assertNotIn('Traceback', run.stderr)


if __name__ == '__main__':
    unittest.main()
