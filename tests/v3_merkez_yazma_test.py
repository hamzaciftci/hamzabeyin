"""Write actions of the HamzaBeyin control center: decisions, ideas and automation runs.

Every write runs the `hb` command behind the panel's own POST rules (Origin, session, JSON,
X-Beyin-CSRF, read-only 403). On top of that the plugin checks input, the panel's firm filter as
a write scope (fail-closed on an unreadable registry) and the sha256 of the file the page showed:
a record that changed meanwhile is a 409 and stays as it was. The fixture is the control center's
own: Kuzey Yazılım (strict) and Güney Stüdyo (open), fictional firms only.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_merkez_test import GUNEY, KUZEY, MerkezFixture  # noqa: E402
import beyin_v3_merkez as merkez  # noqa: E402
import beyin_v3_merkez_ui as merkez_ui  # noqa: E402

WRITES = sorted(merkez.POST_ROUTES)


def parse(text):
    """(frontmatter dict, body) of a note the engine wrote."""
    assert text.startswith('---\n'), text[:40]
    head, body = text[4:].split('\n---\n', 1)
    head = head.strip()
    if head.startswith('{'):
        return json.loads(head), body
    meta = {}
    for line in head.splitlines():
        key, _, value = line.partition(':')
        meta[key.strip()] = value.strip()
    return meta, body


class YazmaFixture(MerkezFixture):
    def post(self, path, body, csrf=None):
        response, raw = self.request('POST', path, self.write_headers(self.cookie, csrf or self.csrf), body)
        try:
            data = json.loads(raw.decode('utf-8'))
        except ValueError:
            data = {}
        return response.status, data

    def read(self, relative):
        return (self.vault / relative).read_text(encoding='utf-8')

    def sha(self, relative):
        return hashlib.sha256((self.vault / relative).read_bytes()).hexdigest()

    def listed(self, path, key, ident, firma=None):
        status, data = self.get(path + ('?firma=' + firma if firma else ''))
        self.assertEqual(status, 200, data)
        return next((item for item in data[key] if item['id'] == ident), None)

    def files(self, folder):
        return sorted(p.relative_to(self.vault).as_posix() for p in (self.vault / folder).rglob('*.md'))


class MerkezYazmaTest(YazmaFixture):
    def test_add_a_decision_through_hb(self):
        before = self.files('kararlar')
        status, data = self.post('/api/merkez/karar/ekle', {
            'baslik': 'Önbellek seçimi', 'karar': 'Yerel SQLite önbelleği kullan.\n\nİkinci paragraf.',
            'gerekce': 'Tek dosya, yedeği kolay.', 'alternatifler': ['Redis', '  Dosya sistemi  ', ''],
            'proje': 'guney-uygulama', 'kaynaklar': ['notes/acik.md'], 'etiketler': ['altyapi']})
        self.assertEqual(status, 200, data)
        self.assertEqual(data['durum'], 'eklendi')
        self.assertTrue(data['id'].startswith('k-'), data)
        self.assertEqual(data['kaynak'], 'kararlar/' + data['id'] + '.md')
        self.assertEqual(sorted(set(self.files('kararlar')) - set(before)), [data['kaynak']])
        meta, body = parse(self.read(data['kaynak']))
        self.assertEqual((meta['kind'], meta['title'], meta['status']), ('decision', 'Önbellek seçimi', 'aktif'))
        self.assertEqual((meta['project'], meta['firma']), ('guney-uygulama', GUNEY))  # the project's firm
        self.assertEqual(meta['kaynaklar'], ['notes/acik.md'])
        self.assertEqual(meta['tags'], ['altyapi'])
        for text in ('Yerel SQLite önbelleği kullan.', 'İkinci paragraf.', 'Tek dosya, yedeği kolay.',
                     '- Redis', '- Dosya sistemi', '[[notes/acik]]'):
            self.assertIn(text, body)
        self.assertEqual(data['sha256'], self.sha(data['kaynak']))
        item = self.listed('/api/merkez/kararlar', 'kararlar', data['id'])  # indexed right away
        self.assertEqual((item['firma'], item['durum'], item['sha256']), (GUNEY, 'aktif', data['sha256']))

    def test_supersede_a_decision_keeps_the_old_record(self):
        item = self.listed('/api/merkez/kararlar', 'kararlar', 'karar-guney-1')
        self.assertEqual(item['sha256'], self.sha('kararlar/guney-1.md'))
        status, data = self.post('/api/merkez/karar/degistir', {
            'id': 'karar-guney-1', 'sha256': item['sha256'], 'karar': 'Yeni yol: PostgreSQL.',
            'gerekce': 'Çok kullanıcı.'})
        self.assertEqual(status, 200, data)
        self.assertEqual((data['durum'], data['eski'], data['eski_guncellendi']), ('degistirildi', 'karar-guney-1', True))
        new_meta, new_body = parse(self.read(data['kaynak']))
        self.assertEqual((new_meta['supersedes'], new_meta['status']), (['karar-guney-1'], 'aktif'))
        self.assertEqual((new_meta['project'], new_meta['title']), ('guney-uygulama', 'GUNEYKARAR'))
        self.assertIn('Yeni yol: PostgreSQL.', new_body)
        old_meta, old_body = parse(self.read('kararlar/guney-1.md'))  # never deleted
        self.assertEqual((old_meta['status'], old_meta['yerine']), ('degisti', data['id']))
        self.assertIn('Karar: Güney.', old_body)
        self.assertIn('Durum: degisti -> [[' + data['id'] + ']]', old_body)
        status, listed = self.get('/api/merkez/kararlar')
        by_id = {d['id']: d for d in listed['kararlar']}
        self.assertEqual(by_id[data['id']]['onceki'], [{'id': 'karar-guney-1', 'baslik': 'GUNEYKARAR'}])
        self.assertTrue(by_id['karar-guney-1']['degisti'])

    def test_a_decision_that_changed_meanwhile_is_a_409_and_stays(self):
        item = self.listed('/api/merkez/kararlar', 'kararlar', 'karar-guney-1')
        self.write('kararlar/guney-1.md', self.read('kararlar/guney-1.md') + 'Obsidian’da eklenen satır.\n')
        before = self.files('kararlar')
        status, data = self.post('/api/merkez/karar/degistir', {'id': 'karar-guney-1', 'sha256': item['sha256'],
                                                                'karar': 'Yeni yol.'})
        self.assertEqual(status, 409, data)
        self.assertIn('değişti', data['mesaj'])
        self.assertEqual(self.files('kararlar'), before)  # no new decision written either
        self.assertEqual(parse(self.read('kararlar/guney-1.md'))[0]['status'], 'aktif')
        # A revision the page never saw is a conflict too, and writes nothing.
        status, data = self.post('/api/merkez/karar/degistir', {'id': 'karar-kuzey-2', 'sha256': '0' * 64, 'karar': 'x'})
        self.assertEqual(status, 409, data)
        self.assertEqual(self.files('kararlar'), before)
        # Edited outside and not yet synced, the record is out of the view: without the revision the
        # page saw, the answer stays a plain 404.
        self.assertEqual(self.post('/api/merkez/karar/degistir', {'id': 'karar-guney-1', 'sha256': '1' * 64,
                                                                  'karar': 'x'})[0], 404)

    def test_hb_refusals_come_back_as_a_readable_400(self):
        item = self.listed('/api/merkez/kararlar', 'kararlar', 'karar-kuzey-1')
        status, data = self.post('/api/merkez/karar/degistir', {'id': 'karar-kuzey-1', 'sha256': item['sha256'],
                                                                'karar': 'Yeniden.'})
        self.assertEqual(status, 400, data)
        self.assertIn('aktif', data['mesaj'])
        for ref in ('../disari.md', 'notes/yok-boyle.md', 'C:/x.md'):
            status, data = self.post('/api/merkez/karar/ekle', {'baslik': 'Kaynaklı', 'karar': 'Metin.', 'kaynaklar': [ref]})
            self.assertEqual(status, 400, (ref, data))
            self.assertIn('kaynak', data['mesaj'])
        self.assertEqual(self.files('kararlar'), ['kararlar/gizli.md', 'kararlar/guney-1.md', 'kararlar/kuzey-1.md',
                                                  'kararlar/kuzey-2.md', 'kararlar/sapma.md'])

    def test_add_and_update_an_idea(self):
        status, data = self.post('/api/merkez/fikir/ekle', {'baslik': 'Kurgu abonelik kutusu', 'tur': 'saas',
                                                            'aciklama': 'Aylık kutu.', 'not': 'ilk düşünce',
                                                            'firma': GUNEY})
        self.assertEqual(status, 200, data)
        meta, body = parse(self.read(data['kaynak']))
        self.assertEqual((meta['kind'], meta['tur'], meta['durum'], meta['firma']), ('idea', 'saas', 'ham', GUNEY))
        self.assertIn('Aylık kutu.', body)
        self.assertIn('ilk düşünce', body)
        item = self.listed('/api/merkez/fikirler', 'fikirler', 'fikir-saas')
        status, data = self.post('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'sha256': item['sha256'],
                                                                'durum': 'degerlendiriliyor', 'not': 'pazar araştırması'})
        self.assertEqual(status, 200, data)
        self.assertEqual((data['durum'], data['yazildi']), ('guncellendi', True))
        meta, body = parse(self.read('fikirler/saas.md'))
        self.assertEqual((meta['durum'], meta['tur']), ('degerlendiriliyor', 'saas'))
        self.assertIn('durum ham -> degerlendiriliyor; pazar araştırması', body)
        self.assertEqual(self.listed('/api/merkez/fikirler', 'fikirler', 'fikir-saas')['durum'], 'degerlendiriliyor')
        # The revision the page saw is now old: a second change with it is refused.
        status, data = self.post('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'sha256': item['sha256'], 'durum': 'red'})
        self.assertEqual(status, 409, data)
        self.assertEqual(parse(self.read('fikirler/saas.md'))[0]['durum'], 'degerlendiriliyor')

    def test_record_an_automation_run(self):
        item = self.listed('/api/merkez/otomasyonlar', 'otomasyonlar', 'oto-plan')
        status, data = self.post('/api/merkez/otomasyon/calisma', {'id': 'oto-plan', 'sha256': item['sha256'],
                                                                   'sonuc': 'hata', 'ozet': 'rapor   yazılamadı'})
        self.assertEqual(status, 200, data)
        self.assertEqual((data['durum'], data['sonuc'], data['hata_sayisi']), ('kaydedildi', 'hata', 1))
        meta, body = parse(self.read('otomasyonlar/plan.md'))
        self.assertEqual(meta['son_sonuc'], {'durum': 'hata', 'ozet': 'rapor yazılamadı'})
        self.assertEqual((meta['hata_sayisi'], meta['durum']), (1, 'plan'))
        self.assertTrue(meta['son_calisma'])
        self.assertIn('## Calismalar', body)
        self.assertIn('hata: rapor yazılamadı', body)
        listed = self.listed('/api/merkez/otomasyonlar', 'otomasyonlar', 'oto-plan')
        self.assertTrue(listed['hatali'])
        status, data = self.post('/api/merkez/otomasyon/calisma', {'id': 'oto-plan', 'sha256': listed['sha256'],
                                                                   'sonuc': 'ok', 'ozet': 'tamam'})
        self.assertEqual((status, data['hata_sayisi']), (200, 1), data)
        self.assertEqual(parse(self.read('otomasyonlar/plan.md'))[0]['son_sonuc']['durum'], 'ok')

    def test_session_variables_are_out_of_view_and_restored(self):
        item = self.listed('/api/merkez/otomasyonlar', 'otomasyonlar', 'oto-plan')
        seen = []
        original = self.core.cli.main

        def spy(argv, return_result=False):
            seen.append(os.environ.get('CLAUDE_CODE_SESSION_ID'))
            return original(argv, return_result=return_result)
        with patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': 'ajan-oturumu'}), patch.object(self.core.cli, 'main', spy):
            status, data = self.post('/api/merkez/otomasyon/calisma', {'id': 'oto-plan', 'sha256': item['sha256'],
                                                                       'sonuc': 'ok', 'ozet': 'tamam'})
            self.assertEqual(os.environ.get('CLAUDE_CODE_SESSION_ID'), 'ajan-oturumu')
        self.assertEqual(status, 200, data)
        self.assertEqual(seen, [None])

    def test_every_write_needs_csrf_and_origin(self):
        self.assertEqual(len(WRITES), 5)
        before = {folder: self.files(folder) for folder in ('kararlar', 'fikirler', 'otomasyonlar')}
        body = {'baslik': 'X', 'karar': 'Y', 'tur': 'is', 'id': 'oto-plan', 'sha256': self.sha('otomasyonlar/plan.md'),
                'sonuc': 'ok', 'ozet': 'z'}
        for path in WRITES:
            for csrf in ('yanlis', None):
                headers = self.write_headers(self.cookie, csrf or '')
                if csrf is None:
                    headers.pop('X-Beyin-CSRF', None)
                response, _ = self.request('POST', path, headers, body)
                self.assertEqual(response.status, 403, (path, csrf))
            response, _ = self.request('POST', path, self.write_headers(self.cookie, self.csrf, Origin=None), body)
            self.assertEqual(response.status, 403, path)
            response, _ = self.request('POST', path, {'Content-Type': 'application/json', 'Origin': 'http://' + self.host,
                                                      'X-Beyin-CSRF': self.csrf}, body)
            self.assertEqual(response.status, 401, path)
        self.assertEqual({folder: self.files(folder) for folder in before}, before)
        self.assertNotIn('son_calisma', parse(self.read('otomasyonlar/plan.md'))[0])

    def test_bad_input_is_a_400(self):
        sha = self.sha('fikirler/saas.md')
        cases = [
            ('/api/merkez/karar/ekle', {'karar': 'Metin.'}, 'Başlık'),
            ('/api/merkez/karar/ekle', {'baslik': 'B'}, 'Karar metni'),
            ('/api/merkez/karar/ekle', {'baslik': 'B' * 161, 'karar': 'K'}, '160'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'K', 'alternatifler': 'tek metin'}, 'liste'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'Satır\n## Sonuc\nsahte'}, 'başlık satırı'),
            # Git merge markers would make sync refuse the note and hb senkron stop.
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'a\n<<<<<<< HEAD\nb'}, 'birleştirme işareti'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'a', 'gerekce': 'x\n  =======  \ny'}, 'birleştirme işareti'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'a\n>>>>>>>'}, 'birleştirme işareti'),
            ('/api/merkez/fikir/ekle', {'baslik': 'F', 'tur': 'is', 'aciklama': '>>>>>>> dal'}, 'birleştirme işareti'),
            ('/api/merkez/karar/ekle', {'baslik': ['B'], 'karar': 'K'}, 'metin'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'K', 'proje': '../x'}, 'Proje'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'K', 'firma': 'yok-boyle'}, 'Bilinmeyen firma'),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'K', 'etiketler': ['e'] * 3 + ['f' * 41]}, '40'),
            ('/api/merkez/fikir/ekle', {'baslik': 'F', 'tur': 'kripto'}, 'Fikir türü'),
            ('/api/merkez/fikir/ekle', {'baslik': 'F'}, 'Fikir türü'),
            ('/api/merkez/fikir/ekle', {'baslik': 'F', 'tur': 'is', 'durum': 'belki'}, 'Fikir durumu'),
            ('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'sha256': sha}, 'Güncellenecek alan yok'),
            ('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'durum': 'kabul'}, 'sha256'),
            ('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'sha256': 'abc', 'durum': 'kabul'}, 'sha256'),
            ('/api/merkez/fikir/guncelle', {'id': 'Fikir Saas', 'sha256': sha, 'durum': 'kabul'}, 'kimliği'),
            ('/api/merkez/otomasyon/calisma', {'id': 'oto-plan', 'sha256': sha, 'sonuc': 'belki', 'ozet': 'x'}, 'sonucu'),
            ('/api/merkez/otomasyon/calisma', {'id': 'oto-plan', 'sha256': sha, 'sonuc': 'ok'}, 'Özet'),
            ('/api/merkez/otomasyon/calisma', {'id': 'oto-plan', 'sha256': sha, 'sonuc': 'ok', 'ozet': 'o' * 501}, '500'),
        ]
        before = {folder: self.files(folder) for folder in ('kararlar', 'fikirler', 'otomasyonlar')}
        for path, body, words in cases:
            status, data = self.post(path, body)
            self.assertEqual(status, 400, (path, body, data))
            self.assertIn(words, data['mesaj'], (path, body))
        self.assertEqual({folder: self.files(folder) for folder in before}, before)
        self.assertEqual(self.sha('fikirler/saas.md'), sha)
        status, data = self.post('/api/merkez/otomasyon/calisma', {'id': 'oto-yok', 'sha256': sha, 'sonuc': 'ok', 'ozet': 'x'})
        self.assertEqual(status, 404, data)
        # A private record is not in this view, so it is not writable through it either.
        status, data = self.post('/api/merkez/karar/degistir', {'id': 'karar-gizli', 'sha256': self.sha('kararlar/gizli.md'),
                                                                'karar': 'x'})
        self.assertEqual(status, 404, data)
        # A record of another kind is not that kind's target.
        status, data = self.post('/api/merkez/fikir/guncelle', {'id': 'karar-guney-1', 'sha256': self.sha('kararlar/guney-1.md'),
                                                                'durum': 'kabul'})
        self.assertEqual(status, 404, data)
        response, _ = self.request('POST', '/api/merkez/karar/ekle', self.write_headers(self.cookie, self.csrf), raw=b'[1]')
        self.assertEqual(response.status, 400)


class MerkezYazmaKapsamTest(YazmaFixture):
    def test_a_firm_filter_refuses_another_firms_project_or_record(self):
        refused = [
            ('/api/merkez/karar/ekle', {'baslik': 'Sızma', 'karar': 'K', 'proje': 'kuzey-site', 'suzgec': GUNEY}),
            ('/api/merkez/karar/ekle', {'baslik': 'Sızma', 'karar': 'K', 'firma': KUZEY, 'suzgec': GUNEY}),
            ('/api/merkez/karar/ekle', {'baslik': 'Sızma', 'karar': 'K', 'suzgec': GUNEY,
                                        'kaynaklar': ['firmalar/kuzey-yazilim/genel-bakis.md']}),
            ('/api/merkez/fikir/ekle', {'baslik': 'Sızma', 'tur': 'is', 'proje': 'kuzey-site', 'suzgec': GUNEY}),
            ('/api/merkez/fikir/ekle', {'baslik': 'Sızma', 'tur': 'is', 'firma': GUNEY, 'suzgec': KUZEY}),
            ('/api/merkez/karar/degistir', {'id': 'karar-kuzey-2', 'sha256': self.sha('kararlar/kuzey-2.md'),
                                            'karar': 'K', 'suzgec': GUNEY}),
            # Güney's own record, but it names strict Kuzey's project: not written under Güney's filter.
            ('/api/merkez/karar/degistir', {'id': 'karar-sapma', 'sha256': self.sha('kararlar/sapma.md'),
                                            'karar': 'K', 'suzgec': GUNEY}),
            ('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'sha256': self.sha('fikirler/saas.md'),
                                            'durum': 'red', 'suzgec': KUZEY}),
            ('/api/merkez/otomasyon/calisma', {'id': 'oto-yedek', 'sha256': self.sha('otomasyonlar/yedek.md'),
                                               'sonuc': 'ok', 'ozet': 'x', 'suzgec': KUZEY}),
        ]
        before = {folder: self.files(folder) for folder in ('kararlar', 'fikirler', 'otomasyonlar')}
        hashes = {name: self.sha(name) for name in ('kararlar/kuzey-2.md', 'kararlar/sapma.md', 'fikirler/saas.md',
                                                    'otomasyonlar/yedek.md')}
        for path, body in refused:
            status, data = self.post(path, body)
            self.assertEqual(status, 403, (path, body, data))
            self.assertIn('süzgeci', data['mesaj'])
        self.assertEqual({folder: self.files(folder) for folder in before}, before)
        self.assertEqual({name: self.sha(name) for name in hashes}, hashes)
        self.assertEqual(self.post('/api/merkez/fikir/ekle', {'baslik': 'F', 'tur': 'is', 'suzgec': 'yok-boyle'})[0], 400)

    def test_an_unsynced_source_is_judged_by_its_own_frontmatter(self):
        # Written after the last sync: not in the index, so only the file itself can tell its firm.
        self.write('notes/taslak-kuzey.md', '---\n' + json.dumps({'title': 'Taslak', 'firma': KUZEY}) + '\n---\nKuzey taslağı.\n')
        self.write('notes/taslak-proje.md', '---\n' + json.dumps({'title': 'Taslak', 'project': 'kuzey-site'}) + '\n---\nProje.\n')
        self.write('notes/taslak-guney.md', '---\n' + json.dumps({'title': 'Taslak', 'firma': GUNEY}) + '\n---\nGüney.\n')
        self.write('notes/bozuk.md', '---\n{"title": "yarım"\nfrontmatter kapanmadı\n')
        before = self.files('kararlar')
        for ref in ('notes/taslak-kuzey.md', 'notes/taslak-proje.md'):
            status, data = self.post('/api/merkez/karar/ekle', {'baslik': 'Sızma', 'karar': 'K', 'suzgec': GUNEY,
                                                                'kaynaklar': [ref]})
            self.assertEqual(status, 403, (ref, data))
            self.assertIn('süzgeci', data['mesaj'])
        for ref in ('notes/bozuk.md', 'notes/yok-boyle.md', '../disari.md'):  # undecidable: fail closed
            status, data = self.post('/api/merkez/karar/ekle', {'baslik': 'Sızma', 'karar': 'K', 'suzgec': GUNEY,
                                                                'kaynaklar': [ref]})
            self.assertEqual(status, 400, (ref, data))
            self.assertIn('belirlenemedi', data['mesaj'])
        self.assertEqual(self.files('kararlar'), before)
        status, data = self.post('/api/merkez/karar/ekle', {'baslik': 'Güney kaynaklı', 'karar': 'K', 'suzgec': GUNEY,
                                                            'kaynaklar': ['notes/taslak-guney.md', 'notes/acik.md']})
        self.assertEqual(status, 200, data)
        self.assertEqual(parse(self.read(data['kaynak']))[0]['kaynaklar'], ['notes/taslak-guney.md', 'notes/acik.md'])
        # Without a filter the owner's all-firms view may cite any vault file, as hb itself allows.
        status, data = self.post('/api/merkez/karar/ekle', {'baslik': 'Serbest kaynaklı', 'karar': 'K',
                                                            'kaynaklar': ['notes/taslak-kuzey.md']})
        self.assertEqual(status, 200, data)

    def test_a_firm_filter_allows_its_own_and_unaffiliated_records(self):
        status, data = self.post('/api/merkez/karar/ekle', {'baslik': 'Kuzey kararı', 'karar': 'K', 'proje': 'kuzey-site',
                                                            'suzgec': KUZEY})
        self.assertEqual(status, 200, data)
        self.assertEqual(parse(self.read(data['kaynak']))[0]['firma'], KUZEY)
        status, data = self.post('/api/merkez/fikir/ekle', {'baslik': 'Serbest', 'tur': 'is', 'suzgec': KUZEY})
        self.assertEqual(status, 200, data)
        self.assertNotIn('firma', parse(self.read(data['kaynak']))[0])
        status, data = self.post('/api/merkez/fikir/guncelle', {'id': 'fikir-is', 'sha256': self.sha('fikirler/is.md'),
                                                                'durum': 'uygulandi', 'suzgec': KUZEY})
        self.assertEqual(status, 200, data)
        status, data = self.post('/api/merkez/karar/degistir', {'id': 'karar-kuzey-2', 'sha256': self.sha('kararlar/kuzey-2.md'),
                                                                'karar': 'Daha yeni yol.', 'suzgec': KUZEY})
        self.assertEqual(status, 200, data)
        self.assertEqual(parse(self.read(data['kaynak']))[0]['project'], 'kuzey-site')
        # Without a filter the owner's all-firms panel may write to a strict firm's record too.
        status, data = self.post('/api/merkez/otomasyon/calisma', {'id': 'oto-yedek', 'sha256': self.sha('otomasyonlar/yedek.md'),
                                                                   'sonuc': 'ok', 'ozet': 'gece yedeği alındı'})
        self.assertEqual(status, 200, data)

    def test_an_unreadable_registry_refuses_firm_marked_writes(self):
        saas = self.sha('fikirler/saas.md')
        self.write('.hamzabeyin.json', '{bozuk')
        refused = [
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'K', 'proje': 'guney-uygulama'}),
            ('/api/merkez/karar/ekle', {'baslik': 'B', 'karar': 'K', 'firma': GUNEY}),
            ('/api/merkez/fikir/ekle', {'baslik': 'F', 'tur': 'is', 'suzgec': GUNEY}),
            ('/api/merkez/fikir/guncelle', {'id': 'fikir-saas', 'sha256': saas, 'durum': 'red'}),
            # hb itself refuses a new record while its registry cannot be read.
            ('/api/merkez/fikir/ekle', {'baslik': 'F', 'tur': 'is'}),
        ]
        before = {folder: self.files(folder) for folder in ('kararlar', 'fikirler')}
        for path, body in refused:
            status, data = self.post(path, body)
            self.assertEqual(status, 400, (path, body, data))
        self.assertEqual({folder: self.files(folder) for folder in before}, before)
        self.assertEqual(self.sha('fikirler/saas.md'), saas)
        # A record without any firm marker is still the owner's to update.
        status, data = self.post('/api/merkez/fikir/guncelle', {'id': 'fikir-is', 'sha256': self.sha('fikirler/is.md'),
                                                                'not': 'kayıt defteri bozukken'})
        self.assertEqual(status, 200, data)


class MerkezYazmaSaltOkunurTest(YazmaFixture):
    read_only = True

    def test_read_only_mode_refuses_every_write(self):
        bodies = {
            '/api/merkez/karar/ekle': {'baslik': 'B', 'karar': 'K'},
            '/api/merkez/karar/degistir': {'id': 'karar-guney-1', 'sha256': self.sha('kararlar/guney-1.md'), 'karar': 'K'},
            '/api/merkez/fikir/ekle': {'baslik': 'F', 'tur': 'is'},
            '/api/merkez/fikir/guncelle': {'id': 'fikir-is', 'sha256': self.sha('fikirler/is.md'), 'durum': 'red'},
            '/api/merkez/otomasyon/calisma': {'id': 'oto-plan', 'sha256': self.sha('otomasyonlar/plan.md'),
                                              'sonuc': 'ok', 'ozet': 'x'},
        }
        self.assertEqual(sorted(bodies), WRITES)
        before = {folder: self.files(folder) for folder in ('kararlar', 'fikirler', 'otomasyonlar')}
        hashes = {name: self.sha(name) for name in ('kararlar/guney-1.md', 'fikirler/is.md', 'otomasyonlar/plan.md')}
        for path, body in bodies.items():
            status, data = self.post(path, body)
            self.assertEqual(status, 403, (path, data))
            self.assertIn('salt okunur', data['mesaj'])
        self.assertEqual({folder: self.files(folder) for folder in before}, before)
        self.assertEqual({name: self.sha(name) for name in hashes}, hashes)


class MerkezYazmaArayuzTest(unittest.TestCase):
    def test_forms_are_turkish_hidden_in_read_only_and_send_the_revision(self):
        js = merkez_ui.MERKEZ_JS
        for text in ('Karar ekle', 'Değiştir', 'Fikir ekle', 'Durumu güncelle', 'Çalışma sonucu gir', 'Kaydet', 'Vazgeç'):
            self.assertIn(text, js)
        for path in WRITES:
            self.assertIn("'" + path + "'", js)
        self.assertIn('B.saltOkunur', js)
        self.assertIn('sha256: o.sha256', js)
        self.assertIn('suzgec:', js)
        self.assertNotRegex(js, r'innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function|\.style\.')
        self.assertNotRegex(js + merkez_ui.MERKEZ_CSS, '[–—â]')


if __name__ == '__main__':
    unittest.main()
