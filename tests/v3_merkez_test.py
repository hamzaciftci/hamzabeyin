"""HamzaBeyin control center (beyin_v3_merkez*) on the local panel's plugin seam.

Real index rows from a fixture vault with two fictional firms: Kuzey Yazılım (strict, `kati`)
and Güney Stüdyo (open, `acik`), their projects, decisions, ideas, research and automations.
Every new endpoint is checked behind the panel's own auth, the firm filter and the per-project
isolation against those rows, and the seam itself: plugin absent, core routes not overridable,
no exception text in a 500.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_web_test import (PRIVATE_NOTE, PRIVATE_TASK, SCRIPTS, SENSITIVE, UNTRUSTED,  # noqa: E402
                         WebFixture as _CoreFixture, web)
import beyin_v3_merkez as merkez  # noqa: E402
import beyin_v3_merkez_ui as merkez_ui  # noqa: E402
import beyin_v3_web_ui as ui  # noqa: E402

KUZEY, GUNEY = 'kuzey-yazilim', 'guney-studyo'
ROUTES = sorted(merkez.GET_ROUTES)
REGISTRY = {'schema': 1, 'firmalar': {
    KUZEY: {'ad': 'Kuzey Yazılım Ltd.', 'tur': 'danismanlik', 'izolasyon': 'kati', 'projeler': ['kuzey-site'],
            'klasorler': ['firmalar/kuzey-yazilim']},
    GUNEY: {'ad': 'Güney Stüdyo', 'tur': 'urun', 'izolasyon': 'acik', 'projeler': ['guney-uygulama'],
            'klasorler': ['firmalar/guney-studyo']},
}}


def query_for(path):
    """A valid query for each route: the detail routes need an id."""
    return {'/api/merkez/proje': '?id=kuzey-site', '/api/merkez/firma': '?id=' + KUZEY,
            '/api/merkez/kayit': '?id=karar-kuzey-2'}.get(path, '')


def note(meta, body):
    return '---\n' + json.dumps(meta, ensure_ascii=False) + '\n---\n' + body + '\n'


class MerkezFixture(_CoreFixture):
    def setUp(self):
        super().setUp()
        self.write('.hamzabeyin.json', json.dumps(REGISTRY, ensure_ascii=False))
        self.write('firmalar/kuzey-yazilim/genel-bakis.md',
                   note({'kind': 'firma', 'title': 'Kuzey Yazılım', 'firma': KUZEY}, 'KUZEYFIRMA genel bakış.'))
        self.write('notes/kuzey-site/genel-bakis.md', note(
            {'kind': 'proje', 'id': 'proje-kuzey-site', 'project': 'kuzey-site', 'firma': KUZEY, 'durum': 'aktif',
             'title': 'Kuzey sitesi'}, 'KUZEYGENEL proje özeti.'))
        self.write('notes/guney-uygulama/genel-bakis.md', note(
            {'kind': 'proje', 'id': 'proje-guney', 'project': 'guney-uygulama', 'title': 'Güney uygulaması'},
            'GUNEYGENEL proje özeti.'))
        self.write('kararlar/kuzey-1.md', note({'kind': 'decision', 'id': 'karar-kuzey-1', 'title': 'KUZEYKARAR eski',
                                                'status': 'degisti', 'project': 'kuzey-site', 'tarih': '2026-10-01'},
                                               'Karar: eski yol.'))
        self.write('kararlar/kuzey-2.md', note({'kind': 'decision', 'id': 'karar-kuzey-2', 'title': 'KUZEYKARAR yeni',
                                                'status': 'aktif', 'project': 'kuzey-site', 'tarih': '2026-11-01',
                                                'supersedes': ['karar-kuzey-1']}, 'Karar: yeni yol.'))
        self.write('kararlar/guney-1.md', note({'kind': 'decision', 'id': 'karar-guney-1', 'title': 'GUNEYKARAR',
                                                'status': 'aktif', 'project': 'guney-uygulama'}, 'Karar: Güney.'))
        self.write('kararlar/gizli.md', note({'kind': 'decision', 'id': 'karar-gizli', 'title': 'GIZLIKARAR',
                                              'status': 'aktif', 'project': 'kuzey-site', 'visibility': 'private'},
                                             'Gizli karar.'))
        # Names firm A's project but belongs to firm B: never on firm A's project page.
        self.write('kararlar/sapma.md', note({'kind': 'decision', 'id': 'karar-sapma', 'title': 'SAPMAKARAR',
                                              'status': 'aktif', 'project': 'kuzey-site', 'firma': GUNEY}, 'Sapma.'))
        self.write('fikirler/saas.md', note({'kind': 'idea', 'id': 'fikir-saas', 'title': 'GUNEYFIKIR', 'tur': 'saas',
                                             'durum': 'ham', 'firma': GUNEY}, 'Fikir.'))
        self.write('fikirler/is.md', note({'kind': 'idea', 'id': 'fikir-is', 'title': 'Serbest fikir', 'tur': 'is',
                                           'durum': 'kabul'}, 'Fikir.'))
        self.write('arastirmalar/pazar.md', note({'kind': 'research', 'id': 'arastirma-kuzey', 'title': 'KUZEYARASTIRMA',
                                                  'konu': 'Pazar', 'kaynaklar': ['notes/a.md', 'notes/b.md'],
                                                  'project': 'kuzey-site'}, 'Bulgular.'))
        self.write('otomasyonlar/yedek.md', note({'kind': 'automation', 'id': 'oto-yedek', 'title': 'Gece yedeği',
                                                  'durum': 'aktif', 'zamanlayici': 'schtasks:Ornek\\Yedek',
                                                  'project': 'guney-uygulama', 'son_sonuc': 'basarili'}, 'Yedek.'))
        self.write('otomasyonlar/plan.md', note({'kind': 'automation', 'id': 'oto-plan', 'title': 'Rapor planı',
                                                 'durum': 'plan'}, 'Plan.'))
        self.write('otomasyonlar/dis.md', note({'kind': 'automation', 'id': 'oto-dis', 'title': 'Dış bildirim',
                                                'durum': 'aktif', 'dis_sistem': True, 'hata_sayisi': 2,
                                                'zamanlayici': 'cron'}, 'Dış.'))
        self.write('🔮 850-Companion/Last-Session.md', '# Last Session\n\n'
                   '## 2026-11-21 11:00 · guney-uygulama · ef567890\nGUNEYOTURUM özeti.\n\n'
                   '## 2026-11-20 10:00 · kuzey-site · abcd1234\nKUZEYOTURUM özeti.\n')
        self.core.run('sync')
        for ident, project in (('gorev-kuzey', 'kuzey-site'), ('gorev-guney', 'guney-uygulama')):
            self.core.run_json('task-create', {'source': f'tasks/{ident}.md', 'text': ident.upper() + ' gövdesi.',
                                               'metadata': {'id': ident, 'title': ident.upper(), 'status': 'active',
                                                            'owner': 'ben', 'project': project}})
        self.cookie, self.csrf = self.login()

    def get(self, path, cookie=None):
        status, body = self.get_json(path, cookie or self.cookie)
        return status, body


class MerkezAuthTest(MerkezFixture):
    def test_every_endpoint_needs_the_panels_session_and_host(self):
        self.assertGreaterEqual(len(ROUTES), 8)
        for path in ROUTES:
            for headers in ({}, {'Cookie': f'beyin_web_{self.server.port}=forged'}):
                response, _ = self.request('GET', path + '?id=kuzey-site', headers)
                self.assertEqual(response.status, 401, (path, headers))
            response, _ = self.request('GET', path, {'Cookie': self.cookie, 'Host': 'evil.example'})
            self.assertEqual(response.status, 403, path)
            response, _ = self.request('GET', path, {'Cookie': self.cookie, 'Origin': 'http://evil.example'})
            self.assertEqual(response.status, 403, path)
            response, _ = self.request('GET', path + query_for(path), {'Cookie': self.cookie})
            self.assertEqual(response.status, 200, path)
            self.assertIn("default-src 'none'", response.getheader('Content-Security-Policy'))

    def test_read_routes_take_no_post_and_post_still_needs_csrf(self):
        response, _ = self.request('POST', '/api/merkez/ozet', self.write_headers(self.cookie, 'yanlis'), {})
        self.assertEqual(response.status, 403)
        response, _ = self.request('POST', '/api/merkez/ozet', self.write_headers(self.cookie, self.csrf), {})
        self.assertEqual(response.status, 404)

    def test_page_loads_plugin_assets_same_origin_and_defers_them_after_app_js(self):
        response, page = self.request('GET', '/', {'Cookie': self.cookie})
        page = page.decode('utf-8')
        self.assertLess(page.index('/app.js'), page.index('/merkez.js'))
        self.assertIn('<script src="/merkez.js" defer></script>', page)
        self.assertIn('<link rel="stylesheet" href="/merkez.css">', page)
        for path, kind in (('/merkez.js', 'text/javascript'), ('/merkez.css', 'text/css')):
            response, body = self.request('GET', path)
            self.assertEqual(response.status, 200)
            self.assertTrue(response.getheader('Content-Type').startswith(kind))
            self.assertIn("default-src 'none'", response.getheader('Content-Security-Policy'))


class MerkezDataTest(MerkezFixture):
    def test_overview_counts_badges_and_health(self):
        status, data = self.get('/api/merkez/ozet')
        self.assertEqual(status, 200, data)
        counts = data['sayilar']
        self.assertEqual(counts['firma'], 2)
        self.assertEqual(counts['acik_gorev'], 3)  # the core fixture's task, plus one per firm
        self.assertEqual(counts['aktif_karar'], 3)  # kuzey-2, guney-1, sapma; never the private one
        self.assertEqual(counts['fikir'], 2)
        self.assertEqual(counts['fikir_durum'], {'ham': 1, 'kabul': 1})
        self.assertEqual(counts['arastirma'], 1)
        self.assertEqual(counts['otomasyon'], {'plan': 1, 'dogrulanmis': 1, 'dogrulanmamis': 0, 'onaysiz': 1,
                                               'duraklatildi': 0, 'hatali': 1})
        self.assertGreaterEqual(counts['proje'], 3)  # two registry projects and `deneme` from a task
        items = {item['id']: item for item in data['son_etkinlik']}
        self.assertTrue(items)
        for item in data['son_etkinlik']:
            for key in ('firma', 'kati', 'kaynak', 'obsidian', 'tur'):
                self.assertIn(key, item)
            self.assertTrue(item['obsidian'].startswith('obsidian://open?vault=vault&file='), item)
        sessions = [card['etiket'] for card in data['son_oturumlar']]
        self.assertEqual(sessions, ['guney-uygulama', 'kuzey-site'])
        self.assertTrue([c for c in data['son_oturumlar'] if c['firma'] == KUZEY][0]['kati'])
        health = data['saglik']
        self.assertEqual(health['kayit_defteri']['durum'], 'gecerli')
        self.assertEqual(health['dizin']['eski'], 0)
        self.assertIn('uyari', health['cihaz'])
        self.assertIn('doktor', health)
        # The slow doctor command is not part of the summary; the page loads /api/doktor separately.
        self.assertEqual(health['doktor'], {'ertelendi': True, 'kaynak': '/api/doktor'})

    def test_every_list_labels_the_firm_and_locks_strict_ones(self):
        status, data = self.get('/api/merkez/kararlar')
        self.assertEqual(status, 200)
        by_id = {d['id']: d for d in data['kararlar']}
        self.assertEqual((by_id['karar-kuzey-2']['firma'], by_id['karar-kuzey-2']['kati']), (KUZEY, True))
        self.assertEqual((by_id['karar-guney-1']['firma'], by_id['karar-guney-1']['kati']), (GUNEY, False))
        self.assertEqual(by_id['karar-sapma']['firma'], GUNEY)
        self.assertEqual(by_id['karar-kuzey-2']['kaynak'], 'kararlar/kuzey-2.md')
        self.assertEqual(by_id['karar-kuzey-2']['obsidian'], 'obsidian://open?vault=vault&file=kararlar%2Fkuzey-2')
        status, data = self.get('/api/merkez/firmalar')
        firms = {f['id']: f for f in data['firmalar']}
        self.assertEqual((firms[KUZEY]['kati'], firms[GUNEY]['kati']), (True, False))
        self.assertEqual(firms[KUZEY]['ad'], 'Kuzey Yazılım Ltd.')
        projects = {p['id']: p for p in data['projeler']}
        self.assertEqual((projects['kuzey-site']['firma'], projects['kuzey-site']['acik_gorev']), (KUZEY, 1))
        self.assertEqual(projects['kuzey-site']['baslik'], 'Kuzey sitesi')
        self.assertIsNone(projects['deneme']['firma'])
        self.assertIn('deneme', [p['id'] for p in data['firmasiz']])

    def test_firm_filter_applies_to_every_list(self):
        for path, key in (('/api/merkez/kararlar', 'kararlar'), ('/api/merkez/fikirler', 'fikirler'),
                          ('/api/merkez/arastirmalar', 'arastirmalar'), ('/api/merkez/otomasyonlar', 'otomasyonlar')):
            for firm in (KUZEY, GUNEY):
                status, data = self.get(path + '?firma=' + firm)
                self.assertEqual(status, 200, (path, data))
                self.assertEqual({item['firma'] for item in data[key]} - {firm}, set(), (path, firm))
        status, data = self.get('/api/merkez/kararlar?firma=' + KUZEY)
        self.assertEqual(sorted(d['id'] for d in data['kararlar']), ['karar-kuzey-1', 'karar-kuzey-2'])
        status, data = self.get('/api/merkez/ozet?firma=' + GUNEY)
        self.assertEqual(status, 200)
        text = json.dumps(data, ensure_ascii=False)
        for marker in ('KUZEYKARAR', 'KUZEYARASTIRMA', 'KUZEYOTURUM', 'GORAV-KUZEY', 'GOREV-KUZEY'):
            self.assertNotIn(marker, text)
        self.assertEqual([c['etiket'] for c in data['son_oturumlar']], ['guney-uygulama'])
        self.assertEqual(data['sayilar']['firma'], 1)
        self.assertEqual(data['sayilar']['acik_gorev'], 1)
        for bad in ('yok-boyle', '../x'):
            status, data = self.get('/api/merkez/kararlar?firma=' + bad)
            self.assertEqual(status, 400, bad)
            self.assertEqual(data['mesaj'], 'Bilinmeyen firma')

    def test_project_page_of_firm_a_never_includes_firm_b(self):
        status, data = self.get('/api/merkez/proje?id=kuzey-site')
        self.assertEqual(status, 200, data)
        self.assertEqual((data['firma'], data['kati']), (KUZEY, True))
        self.assertIn('KUZEYGENEL', data['genel_bakis']['metin'])
        self.assertEqual([t['id'] for t in data['acik_gorevler']], ['gorev-kuzey'])
        self.assertEqual(sorted(d['id'] for d in data['kararlar']), ['karar-kuzey-1', 'karar-kuzey-2'])
        self.assertEqual([a['id'] for a in data['arastirmalar']], ['arastirma-kuzey'])
        self.assertEqual([c['etiket'] for c in data['son_oturumlar']], ['kuzey-site'])
        text = json.dumps(data, ensure_ascii=False)
        for marker in ('GUNEY', 'SAPMAKARAR', 'GIZLIKARAR', GUNEY, 'guney-uygulama'):
            self.assertNotIn(marker, text)
        status, data = self.get('/api/merkez/proje?id=guney-uygulama')
        self.assertEqual(status, 200)
        text = json.dumps(data, ensure_ascii=False)
        self.assertNotIn('KUZEY', text)
        self.assertNotIn(KUZEY, text)
        self.assertEqual([o['id'] for o in data['otomasyonlar']], ['oto-yedek'])
        for unknown in ('', 'yok-boyle'):
            self.assertEqual(self.get('/api/merkez/proje?id=' + unknown)[0], 404)

    def test_firm_page_is_scoped_to_that_firm(self):
        status, data = self.get('/api/merkez/firma?id=' + KUZEY)
        self.assertEqual(status, 200, data)
        self.assertEqual((data['kati'], data['izolasyon']), (True, 'kati'))
        self.assertEqual([p['id'] for p in data['projeler']], ['kuzey-site'])
        self.assertIn('KUZEYFIRMA', data['genel_bakis']['metin'])
        text = json.dumps(data, ensure_ascii=False)
        for marker in ('GUNEY', 'SAPMAKARAR', 'GIZLIKARAR'):
            self.assertNotIn(marker, text)
        status, data = self.get('/api/merkez/firma?id=' + GUNEY)
        self.assertEqual(status, 200)
        # Sapma also names a strict Kuzey project, so the gate keeps it out of Güney's own scope;
        # only the explicit all-firms list shows it, labelled with its firma field.
        self.assertEqual([d['id'] for d in data['kararlar']], ['karar-guney-1'])
        status, listed = self.get('/api/merkez/kararlar?firma=' + GUNEY)
        self.assertEqual(sorted(d['id'] for d in listed['kararlar']), ['karar-guney-1', 'karar-sapma'])
        self.assertNotIn('KUZEY', json.dumps(data, ensure_ascii=False))
        self.assertEqual(self.get('/api/merkez/firma?id=yok')[0], 404)

    def test_decision_log_keeps_the_supersede_chain(self):
        status, data = self.get('/api/merkez/kararlar')
        by_id = {d['id']: d for d in data['kararlar']}
        old, new = by_id['karar-kuzey-1'], by_id['karar-kuzey-2']
        self.assertTrue(old['degisti'])
        self.assertEqual(old['sonraki'], [{'id': 'karar-kuzey-2', 'baslik': 'KUZEYKARAR yeni'}])
        self.assertEqual(new['onceki'], [{'id': 'karar-kuzey-1', 'baslik': 'KUZEYKARAR eski'}])
        self.assertEqual(data['durumlar'], {'degisti': 1, 'aktif': 3})
        status, data = self.get('/api/merkez/kararlar?durum=aktif')
        self.assertNotIn('karar-kuzey-1', [d['id'] for d in data['kararlar']])
        self.assertNotIn('karar-gizli', [d['id'] for d in data['kararlar']])

    def test_preview_follows_the_lists_rules(self):
        status, data = self.get('/api/merkez/kayit?id=karar-kuzey-2')  # strict firm, all-firms owner view
        self.assertEqual((status, data['firma'], data['kati']), (200, KUZEY, True))
        self.assertIn('yeni yol', data['metin'])
        status, data = self.get('/api/merkez/kayit?id=karar-kuzey-1')  # decision history stays readable
        self.assertEqual(status, 200)
        self.assertIn('eski yol', data['metin'])
        for hidden in ('karar-gizli', self.ids['notes/gizli.md'], self.ids['notes/disaridan.md'], 'gizli-gorev', '', 'yok'):
            status, data = self.get('/api/merkez/kayit?id=' + hidden)
            self.assertEqual(status, 404, hidden)
            self.assertNotIn('metin', data)
        # A note retired by another note (not a decision) is not served as history.
        self.write('notes/eski.md', note({'id': 'not-eski'}, 'ESKINOT'))
        self.write('notes/yeni.md', note({'id': 'not-yeni', 'supersedes': ['not-eski']}, 'Yeni not.'))
        self.core.run('sync')
        self.assertEqual(self.get('/api/merkez/kayit?id=not-eski')[0], 404)

    def test_ideas_by_type_and_status_and_research_sources(self):
        status, data = self.get('/api/merkez/fikirler')
        self.assertEqual((data['durumlar'], data['turler']), ({'ham': 1, 'kabul': 1}, {'saas': 1, 'is': 1}))
        status, data = self.get('/api/merkez/arastirmalar')
        [item] = data['arastirmalar']
        self.assertEqual((item['konu'], item['kaynak_sayisi'], item['kaynaklar']), ('Pazar', 2, ['notes/a.md', 'notes/b.md']))

    def test_automations_separate_verified_jobs_from_plans(self):
        status, data = self.get('/api/merkez/otomasyonlar')
        by_id = {o['id']: o for o in data['otomasyonlar']}
        self.assertEqual(by_id['oto-yedek']['sinif'], 'dogrulanmis')
        self.assertEqual(by_id['oto-plan']['sinif'], 'plan')
        external = by_id['oto-dis']
        self.assertEqual((external['sinif'], external['dis_sistem'], external['onay'], external['hatali']),
                         ('onaysiz', True, False, True))
        self.assertEqual(data['otomasyonlar'][0]['id'], 'oto-yedek')  # verified jobs first

    def test_private_untrusted_and_kasa_class_content_never_reaches_any_view(self):
        dumps = []
        for path in ROUTES:
            status, data = self.get(path + query_for(path))
            self.assertEqual(status, 200, path)
            dumps.append(json.dumps(data, ensure_ascii=False))
        text = '\n'.join(dumps)
        for secret in (PRIVATE_NOTE, PRIVATE_TASK, UNTRUSTED, SENSITIVE, 'GIZLIKARAR', 'karar-gizli'):
            self.assertNotIn(secret, text)

    def test_an_unreadable_registry_withholds_every_firm_marked_record(self):
        self.write('.hamzabeyin.json', '{bozuk')
        status, data = self.get('/api/merkez/ozet')
        self.assertEqual(status, 200)
        self.assertEqual(data['saglik']['kayit_defteri']['durum'], 'gecersiz')
        text = json.dumps(data, ensure_ascii=False)
        for marker in ('KUZEYFIRMA', 'firmalar/', 'Kuzey sitesi', 'GUNEYFIKIR', 'SAPMAKARAR'):
            self.assertNotIn(marker, text)
        status, data = self.get('/api/merkez/fikirler')
        self.assertEqual([f['id'] for f in data['fikirler']], ['fikir-is'])
        self.assertEqual(self.get('/api/merkez/firma?id=' + KUZEY)[0], 400)
        self.assertEqual(self.get('/api/merkez/kararlar?firma=' + KUZEY)[0], 400)
        status, data = self.get('/api/merkez/firmalar')
        self.assertEqual((status, data['kayit_defteri'], data['firmalar']), (200, 'gecersiz', []))

    def test_a_missing_registry_is_upstream_behaviour(self):
        (self.vault / '.hamzabeyin.json').unlink()
        status, data = self.get('/api/merkez/ozet')
        self.assertEqual((status, data['saglik']['kayit_defteri']['durum']), (200, 'yok'))
        status, data = self.get('/api/merkez/fikirler')
        self.assertEqual(sorted(f['id'] for f in data['fikirler']), ['fikir-is', 'fikir-saas'])


class MerkezFallbackReaderTest(MerkezDataTest):
    """The same views when the registry module cannot be imported: the MIMARI 3.2 reader stands in."""

    def setUp(self):
        patcher = patch.object(merkez, '_gate_module', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def test_the_fallback_reader_is_reported(self):
        self.assertEqual(self.get('/api/merkez/ozet')[1]['saglik']['kayit_defteri']['modul'], 'yedek okuyucu')


class MerkezReadOnlyTest(MerkezFixture):
    read_only = True

    def test_views_work_in_read_only_mode(self):
        for path in ('/api/merkez/ozet', '/api/merkez/kararlar'):
            self.assertEqual(self.get(path)[0], 200)


def _fresh_web(plugin):
    """A separate copy of the panel module, imported with `plugin` as beyin_v3_merkez (None: absent)."""
    spec = importlib.util.spec_from_file_location('beyin_web_merkez_kopya', SCRIPTS / 'beyin_v3_web.py')
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'beyin_v3_merkez': plugin}):
        spec.loader.exec_module(module)
    return module


class MerkezSeamTest(MerkezFixture):
    def serve(self, module):
        server = module.WebServer(0, module.Core(self.vault, self.state, self.core.cli))
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.addCleanup(stop)
        self.server, self.host = server, f'127.0.0.1:{server.port}'
        return self.login()

    def test_without_the_plugin_the_core_panel_is_unchanged(self):
        bare = _fresh_web(None)
        self.assertEqual((bare.PLUGIN_GET, bare.PLUGIN_POST, bare.PLUGIN_ASSETS), ({}, {}, []))
        self.assertEqual(sorted(bare.STATIC), ['/app.css', '/app.js'])
        cookie, _ = self.serve(bare)
        response, page = self.request('GET', '/', {'Cookie': cookie})
        self.assertEqual(response.status, 200)
        self.assertNotIn(b'merkez', page)
        self.assertEqual(self.request('GET', '/merkez.js')[0].status, 404)
        self.assertEqual(self.get_json('/api/merkez/ozet', cookie)[0], 404)
        status, tasks = self.get_json('/api/gorevler', cookie)
        self.assertEqual(status, 200)
        self.assertIn('acik-gorev', [t['id'] for t in tasks['gorevler']])

    def test_a_broken_plugin_import_leaves_the_core_panel(self):
        class Broken(types.ModuleType):
            def __getattr__(self, name):
                raise RuntimeError('bozuk eklenti')
        bare = _fresh_web(Broken('beyin_v3_merkez'))
        self.assertEqual((bare.PLUGIN_GET, sorted(bare.STATIC)), ({}, ['/app.css', '/app.js']))

    def test_core_routes_and_files_cannot_be_overridden(self):
        evil = types.ModuleType('beyin_v3_merkez')
        evil.GET_ROUTES = {'/api/durum': lambda core, q: {'ezildi': True}, '/api/gorevler': lambda core, q: {},
                           '/api/merkez/deneme': lambda core, q: {'tamam': True}}
        evil.POST_ROUTES = {'/api/gorev': lambda core, d: {'ezildi': True}, '/api/merkez/yaz': lambda core, d: {'yazdi': 1}}
        evil.STATIC = {'/app.js': 'alert(1)', '/../kacak.js': 'x', '/eklenti.js': '// tamam', '/x.html': '<p>'}
        module = _fresh_web(evil)
        self.assertEqual(sorted(module.PLUGIN_GET), ['/api/merkez/deneme'])
        self.assertEqual(sorted(module.PLUGIN_POST), ['/api/merkez/yaz'])
        self.assertEqual(module.STATIC['/app.js'][1], ui.APP_JS)
        self.assertEqual(module.PLUGIN_ASSETS, ['/eklenti.js'])
        cookie, csrf = self.serve(module)
        status, data = self.get_json('/api/durum', cookie)
        self.assertEqual(status, 200)
        self.assertIn('surum', data)
        self.assertNotIn('ezildi', data)
        self.assertEqual(self.get_json('/api/merkez/deneme', cookie), (200, {'tamam': True}))
        response, body = self.request('POST', '/api/gorev', self.write_headers(cookie, csrf), {'baslik': ''})
        self.assertEqual(response.status, 400, body)  # the core handler, not the plugin's
        response, _ = self.request('POST', '/api/merkez/yaz', self.write_headers(cookie, 'yanlis'), {})
        self.assertEqual(response.status, 403)
        response, body = self.request('POST', '/api/merkez/yaz', self.write_headers(cookie, csrf), {})
        self.assertEqual((response.status, json.loads(body)), (200, {'yazdi': 1}))
        self.assertEqual(self.request('GET', '/app.js')[1].decode('utf-8'), ui.APP_JS)
        # Even a table that bypassed the prefix filter cannot replace a core route at dispatch.
        with patch.object(module, 'PLUGIN_GET', {'/api/durum': lambda core, q: {'ezildi': True}}):
            status, data = self.get_json('/api/durum', cookie)
        self.assertNotIn('ezildi', data)

    def test_read_only_mode_refuses_plugin_writes_too(self):
        evil = types.ModuleType('beyin_v3_merkez')
        evil.POST_ROUTES = {'/api/merkez/yaz': lambda core, d: {'yazdi': 1}}
        module = _fresh_web(evil)
        server = module.WebServer(0, module.Core(self.vault, self.state, self.core.cli), read_only=True)
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=5)))
        self.server, self.host = server, f'127.0.0.1:{server.port}'
        cookie, csrf = self.login()
        response, _ = self.request('POST', '/api/merkez/yaz', self.write_headers(cookie, csrf), {})
        self.assertEqual(response.status, 403)

    def test_an_unexpected_error_never_sends_its_text(self):
        def explode(core, query):
            raise RuntimeError(r'C:\gizli\yol SIZINTI7731')

        def refuse(core, query):
            raise merkez.MerkezHatasi(409, 'Açıklanmış ret')
        with patch.object(web, 'PLUGIN_GET', {'/api/merkez/patla': explode, '/api/merkez/ret': refuse}):
            response, body = self.request('GET', '/api/merkez/patla', {'Cookie': self.cookie})
            self.assertEqual(response.status, 500)
            text = body.decode('utf-8')
            for leaked in ('SIZINTI7731', 'RuntimeError', 'gizli', 'Traceback'):
                self.assertNotIn(leaked, text)
            reference = re.search(r'kayıt ([0-9a-f]{8})', json.loads(body)['mesaj']).group(1)
            log = (self.state / 'web' / 'hata.log').read_text(encoding='utf-8')
            self.assertIn(reference, log)
            self.assertIn('SIZINTI7731', log)
            self.assertEqual(self.get('/api/merkez/ret'), (409, {'hata': 409, 'mesaj': 'Açıklanmış ret'}))
        # A core route that fails unexpectedly gets the same treatment.
        with patch.object(web.Core, 'receipts', side_effect=ValueError('SIZINTI-CORE C:\\x')):
            response, body = self.request('GET', '/api/makbuzlar', {'Cookie': self.cookie})
        self.assertEqual(response.status, 500)
        self.assertNotIn(b'SIZINTI-CORE', body)


class MerkezAssetTest(unittest.TestCase):
    def test_script_and_style_are_safe_and_load_nothing_from_the_network(self):
        assets = merkez_ui.MERKEZ_JS + merkez_ui.MERKEZ_CSS
        self.assertNotRegex(assets, r'(?i)https?://|//[a-z0-9.-]+\.[a-z]{2,}/|@import|url\(')
        self.assertNotRegex(merkez_ui.MERKEZ_JS, r'innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function|document\.write')
        self.assertNotRegex(merkez_ui.MERKEZ_JS, r'\.style\.|setAttribute\(.style')
        self.assertNotRegex(assets, '[–—â]')
        self.assertIn("indexOf('obsidian://open?') !== 0", merkez_ui.MERKEZ_JS)  # only server-built Obsidian links
        self.assertIn('prefers-color-scheme: light', merkez_ui.MERKEZ_CSS)
        page = ui.index_page('x', False, ['/merkez.css', '/merkez.js'])
        self.assertNotRegex(page, r'<script>|<style|\sstyle=|\son[a-z]+=')
        for text in ('Merkez', 'Firmalar & Projeler', 'Kararlar', 'Fikirler', 'Araştırmalar', 'Otomasyonlar',
                     'Yükleniyor', 'Yeniden dene', 'Obsidian'):
            self.assertIn(text, merkez_ui.MERKEZ_JS)

    def test_plugin_modules_never_name_the_panel_module(self):
        for path in (SCRIPTS / 'beyin_v3_merkez.py', SCRIPTS / 'beyin_v3_merkez_ui.py'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'beyin_v3_web\b')

    def test_seams_are_marked_for_upstream_merges(self):
        self.assertGreaterEqual((SCRIPTS / 'beyin_v3_web.py').read_text(encoding='utf-8').count('# HAMZABEYIN'), 5)
        self.assertGreaterEqual((SCRIPTS / 'beyin_v3_web_ui.py').read_text(encoding='utf-8').count('HAMZABEYIN'), 2)

    def test_sync_folder_detection(self):
        self.assertEqual(merkez.senkron_klasoru(Path('C:/Users/x/OneDrive - Firma/state')), 'OneDrive - Firma')
        self.assertEqual(merkez.senkron_klasoru(Path('/Users/x/Library/Mobile Documents/state')), 'Mobile Documents')
        self.assertEqual(merkez.senkron_klasoru(Path('/home/x/Dropbox/state')), 'Dropbox')
        self.assertIsNone(merkez.senkron_klasoru(Path('/home/x/.local/state/beyin-v3/abc')))
        self.assertIsNone(merkez.senkron_klasoru(Path('/home/x/Megan/boxer/state')))


class RunningRecordAclTest(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt' and os.environ.get('USERNAME'), 'Windows ACL only')
    def test_running_record_is_owner_only_and_still_readable(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            server = types.SimpleNamespace(port=7399, token='t' * 20, read_only=False)
            web.write_running(Path(temp), server)
            path = Path(temp) / 'web' / web.RUNNING
            self.assertEqual(web.read_running(Path(temp))['token'], 't' * 20)
            icacls = Path(os.environ.get('SystemRoot') or r'C:\Windows') / 'System32' / 'icacls.exe'
            listing = subprocess.run([str(icacls), str(path)], capture_output=True, text=True, errors='replace').stdout
            self.assertNotIn('(I)', listing)  # no inherited entries left


if __name__ == '__main__':
    unittest.main()
