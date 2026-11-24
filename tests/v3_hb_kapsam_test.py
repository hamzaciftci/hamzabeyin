"""HamzaBeyin firm (firma) isolation: docs/hamzabeyin/MIMARI.md section 3 (beyin_v3_kapsam).

Fixture firms only (acme, beta, kendim); no real client data. Every hook run is a real hook
subprocess in an isolated HOME with BEYIN_V3_NO_SPAWN=1.
"""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import clean_environ, isolated_env

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
import beyin_v3 as runtime  # noqa: E402
import beyin_v3_kapsam as kapsam  # noqa: E402
from beyin_v3_sync import SyncEngine  # noqa: E402

COMPANION = '\U0001f52e 850-Companion'
CANARY = 'ACMECANARY7F3Q'  # planted only in firm acme material
REGISTRY = {
    'schema': 1,
    'firmalar': {
        'acme': {'ad': 'Acme Lojistik A.Ş.', 'tur': 'danismanlik', 'izolasyon': 'kati',
                 'projeler': ['acme-tasima-yonetim'], 'klasorler': ['firmalar/acme']},
        'beta': {'ad': 'Beta Gıda', 'izolasyon': 'kati', 'projeler': ['beta-site'],
                 'klasorler': ['firmalar/beta']},
        'kendim': {'ad': 'Kendi Ürünlerim', 'izolasyon': 'acik', 'projeler': ['kendi-urun'],
                   'klasorler': ['firmalar/kendim']},
    },
}
QUERY = 'lojistik ihale stratejisi teklif takvimi'


def frontmatter(fields, body):
    return '---\n' + json.dumps(fields, ensure_ascii=False) + '\n---\n' + body


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'
        self.vault.mkdir()
        self.state = self.root / 'state'
        self.home = self.root / 'home'
        env = isolated_env(self.home)
        self.env = clean_environ(**env)
        self.env.start()
        self.addCleanup(self.env.stop)

    def assertClosed(self, text):
        """Fail-closed (MIMARI.md 3.4): every record with a firm marker (firma field or firmalar/ path)
        is hidden. A note tied to a firm only by its project field cannot be recognized without the
        registry; that documented limit is the only canary allowed here."""
        self.assertNotIn(CANARY, text.replace(CANARY + ' proje alanı', ''))

    def write(self, relative, text):
        path = self.vault / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def registry(self, data=REGISTRY):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        self.write(kapsam.REGISTRY_FILE, text)

    def fixture(self, registry=True):
        if registry:
            self.registry()
        body = ' ihale stratejisi teklif takvimi ve lojistik planı.\n'
        self.write('firmalar/acme/strateji.md', '# Acme strateji\n\nLojistik' + body + CANARY + ' gizli rakam.\n')
        self.write('notes/isler/acme-proje.md', frontmatter(
            {'title': 'Acme proje', 'project': 'acme-tasima-yonetim'},
            '# Proje notu\n\nLojistik' + body + CANARY + ' proje alanı.\n'))
        self.write('notes/isler/acme-alan.md', frontmatter(
            {'title': 'Acme alan', 'firma': 'acme'}, '# Alan notu\n\nLojistik' + body + CANARY + ' firma alanı.\n'))
        self.write('firmalar/beta/plan.md', '# Beta plan\n\nLojistik' + body + 'BETAVISIBLE beta notu.\n')
        self.write('firmalar/beta/beta-site/README.md', '# Beta site\n\nKod deposu klasörü.\n')
        self.write('firmalar/kendim/urun.md', '# Ürün\n\nLojistik' + body + 'OPENFIRMNOTE açık firma.\n')
        self.write('notes/genel/lojistik.md', '# Genel\n\nLojistik' + body + 'GENERALNOTE firmasız.\n')
        self.write('knowledge/index.md', '# Bilgi haritası\n\n'
                   '- [[firmalar/acme/strateji]] ' + CANARY + ' haritada\n'
                   '- [[acme-alan]] ACMEALIASLINE\n'
                   '- [[firmalar/beta/plan]] BETAINDEXLINE\n'
                   '- [[notes/genel/lojistik]] GENERALINDEXLINE\n')
        self.write('notes/genel/ozet.md', '# Lojistik özet\n\nLojistik ihale stratejisi teklif takvimi özeti.\n'
                   '- [[firmalar/acme/strateji]] ' + CANARY + ' bağlantı satırı\n'
                   '  devam satırı ACMECONTINUATION\n'
                   '- [[notes/genel/lojistik]] GENERALLINK satırı\n')
        companion = COMPANION + '/'
        self.write(companion + 'Core.md', '# Core\nCORECANARY kimlik.\n')
        self.write(companion + 'Kurallar.md', '# Kurallar\n- GLOBALRULE her işte geçerli.\n')
        self.write(companion + 'Last-Session.md', '# Son oturum\n\n'
                   '## 2026-11-20 10:00 · acme-tasima-native-android · abcd1234\n' + CANARY + ' devir kartı.\n\n'
                   '## 2026-11-19 09:00 · beta-site · efgh5678\nBETACARD devir kartı.\n\n'
                   '## 2026-11-18 08:00 · hamzabeyin · ijkl9012\nOPENCARD kişisel kart.\n')
        self.write(companion + 'Threads.md', '# Threads\n\n## Aktif\n\n'
                   '### Acme Lojistik ihale\n' + CANARY + ' konu.\n\n'
                   '### Teklif hazırlığı\nMüşteri ACME için ' + CANARY + ' teklif.\n\n'
                   '### Beta Gıda menü\nBETATHREAD konu.\n\n'
                   '### Genel konu\nGENERALTHREAD konu.\n')
        self.write('firmalar/beta/Threads.md', '# Beta konular\n\n## Aktif\n\n### Beta dağıtım\nBETAFIRMTHREAD.\n')
        self.write('firmalar/beta/Kurallar.md', '# Beta kuralları\n- BETAFIRMRULE yalnız beta.\n')
        self.engine = SyncEngine(self.vault, self.state)
        self.engine.sync()
        self.engine.receipt('genel-receipt', 'GENERALRECEIPT genel iş bitti.', ['notes/genel/lojistik.md'], 'codex')
        self.engine.receipt('acme-receipt', CANARY + ' acme işi bitti.', ['firmalar/acme/strateji.md'], 'codex')
        self.engine.sync()
        self.store = runtime.MemoryStore(self.state, self.vault)

    def texts(self, **kwargs):
        result = self.store.retrieve(QUERY, limit=20, budget_chars=40000, **kwargs)
        return json.dumps(result, ensure_ascii=False)

    def hook(self, event, cwd, prompt='', project=None):
        payload = {'hook_event_name': event, 'session_id': 'kapsam-session', 'cwd': str(cwd), 'prompt': prompt}
        if project:
            payload['project'] = project
        env = dict(isolated_env(self.home), BEYIN_UPDATES_OFF='1')
        result = subprocess.run([sys.executable, str(SCRIPTS / 'beyin_v3_hook.py'), '--vault', str(self.vault),
                                 '--state', str(self.state), '--harness', 'codex'],
                                input=json.dumps(payload), env=env, capture_output=True, text=True,
                                encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout or '{}')
        return output.get('hookSpecificOutput', {}).get('additionalContext', '')


class RegistryTest(Base):
    def test_missing_registry_is_empty(self):
        self.assertEqual(kapsam.load_registry(self.vault), {'schema': 1, 'firmalar': {}})
        self.assertIsNone(kapsam.resolve_active_firm(self.vault, project='x'))

    def test_valid_registry_and_lookups(self):
        self.registry()
        registry = kapsam.load_registry(self.vault)
        self.assertEqual(kapsam.firm_of_project(registry, 'ACME-Tasima-Yonetim'), 'acme')
        self.assertIsNone(kapsam.firm_of_project(registry, 'baska'))
        self.assertTrue(kapsam.is_strict(registry, 'acme'))
        self.assertFalse(kapsam.is_strict(registry, 'kendim'))
        self.assertTrue(kapsam.is_strict(registry, 'bilinmeyen'))  # unknown firm fails closed
        self.assertFalse(kapsam.is_strict(registry, None))
        self.assertEqual(kapsam.resolve_active_firm(self.vault, project='beta-site'), 'beta')
        self.assertEqual(kapsam.resolve_active_firm(self.vault, firma='acme'), 'acme')
        with self.assertRaises(kapsam.KapsamHatasi):
            kapsam.resolve_active_firm(self.vault, firma='yok')

    def test_invalid_registries_raise(self):
        def firm(**entry):
            return {'schema': 1, 'firmalar': {'acme': entry}}
        bad = [
            '{not json', '[]', {'schema': 2, 'firmalar': {}}, {'schema': True, 'firmalar': {}},
            {'schema': 1, 'firmalar': []}, {'schema': 1, 'firmalar': {'Acme': {}}},
            {'schema': 1, 'firmalar': {'-x': {}}}, {'schema': 1, 'firmalar': {'a' * 65: {}}},
            firm(izolasyon='gevsek'), firm(projeler='p'), firm(projeler=[1]), firm(klasorler='firmalar/a'),
            firm(klasorler=['/abs']), firm(klasorler=['a\\b']), firm(klasorler=['../x']), firm(klasorler=['C:/x']),
            firm(ad=3),
            {'schema': 1, 'firmalar': {'a': {'projeler': ['p']}, 'b': {'projeler': ['P']}}},
            {'schema': 1, 'firmalar': {'a': {'klasorler': ['f/x']}, 'b': {'klasorler': ['f/x/']}}},
            '{"schema": 1, "schema": 1, "firmalar": {}}',
        ]
        for data in bad:
            with self.subTest(data=data):
                self.registry(data)
                with self.assertRaises(kapsam.KapsamHatasi):
                    kapsam.load_registry(self.vault)

    def test_bom_and_extra_keys_are_accepted(self):
        self.write(kapsam.REGISTRY_FILE, '\ufeff' + json.dumps(dict(REGISTRY, ayarlar={'x': 1})))
        self.assertIn('acme', kapsam.load_registry(self.vault)['firmalar'])

    def test_firm_of_record_order_and_label(self):
        self.registry()
        registry = kapsam.load_registry(self.vault)
        self.assertEqual(kapsam.firm_of_record(registry, {'firma': 'beta', 'project': 'acme-tasima-yonetim',
                                                          'source': 'firmalar/kendim/x.md'}), 'beta')
        self.assertEqual(kapsam.firm_of_record(registry, {'project': 'acme-tasima-yonetim',
                                                          'source': 'firmalar/beta/x.md'}), 'acme')
        self.assertEqual(kapsam.firm_of_record(registry, {'source': 'firmalar/beta/sub/x.md'}), 'beta')
        self.assertEqual(kapsam.firm_of_record(registry, {'source': 'Projeler/beta-site/x.md'}), 'beta')
        self.assertIsNone(kapsam.firm_of_record(registry, {'source': 'notes/x.md'}))
        self.assertEqual(kapsam.firm_of_label(registry, 'acme-tasima-native-android'), 'acme')
        self.assertEqual(kapsam.firm_of_label(registry, 'acme-tasima-yonetim'), 'acme')
        self.assertEqual(kapsam.firm_of_label(registry, 'beta'), 'beta')
        self.assertEqual(kapsam.firm_of_label(registry, 'beta-yeni-is'), 'beta')
        self.assertIsNone(kapsam.firm_of_label(registry, 'hamzabeyin'))
        self.assertIsNone(kapsam.firm_of_label(registry, 'acmex'))


class GateTableTest(Base):
    """MIMARI.md 3.4, cell by cell, through allowed()."""

    def test_table(self):
        self.registry()
        registry = kapsam.load_registry(self.vault)
        strict = {'source': 'firmalar/acme/n.md'}
        open_firm = {'source': 'firmalar/kendim/n.md'}
        none = {'source': 'notes/n.md'}
        for active in (None, 'acme', 'beta', 'kendim'):
            with self.subTest(active=active):
                self.assertTrue(kapsam.allowed(registry, none, active))
                self.assertTrue(kapsam.allowed(registry, open_firm, active))
                self.assertEqual(kapsam.allowed(registry, strict, active), active == 'acme')
                self.assertTrue(kapsam.allowed(registry, strict, active, all_firms=True))
        # Conflicting strict markers are visible to neither firm.
        conflict = {'firma': 'beta', 'source': 'firmalar/acme/n.md'}
        self.assertFalse(kapsam.allowed(registry, conflict, 'acme'))
        self.assertFalse(kapsam.allowed(registry, conflict, 'beta'))
        # A firma field that is not a string, or an unknown firm, never opens.
        self.assertFalse(kapsam.allowed(registry, {'firma': 7, 'source': 'n.md'}, 'acme'))
        self.assertFalse(kapsam.allowed(registry, {'firma': 'yok', 'source': 'n.md'}, None))

    def test_fail_closed_variant(self):
        self.assertFalse(kapsam.allowed_fail_closed({'firma': 'kendim', 'source': 'n.md'}))
        self.assertFalse(kapsam.allowed_fail_closed({'source': 'Firmalar/x/n.md'}))
        self.assertTrue(kapsam.allowed_fail_closed({'source': 'notes/n.md'}))


class RetrievalTest(Base):
    def setUp(self):
        super().setUp()
        self.fixture()

    def test_unscoped_cli_hides_strict_firm_only(self):
        text = self.texts()
        self.assertNotIn(CANARY, text)
        self.assertNotIn('BETAVISIBLE', text)
        self.assertIn('OPENFIRMNOTE', text)
        self.assertIn('GENERALNOTE', text)

    def test_firm_scopes(self):
        beta = self.texts(firma='beta')
        self.assertNotIn(CANARY, beta)
        self.assertIn('BETAVISIBLE', beta)
        self.assertIn('GENERALNOTE', beta)
        self.assertIn('OPENFIRMNOTE', beta)
        acme = self.texts(firma='acme')
        self.assertIn(CANARY, acme)
        self.assertNotIn('BETAVISIBLE', acme)
        # --project of a firm project selects that firm; its other notes stay out (project narrows).
        records, _ = self.store._eligible('internal', 'acme-tasima-yonetim')
        self.assertEqual([r['source'] for r in records], ['notes/isler/acme-proje.md'])
        records, _ = self.store._eligible('internal', 'beta-site')
        self.assertFalse(any(CANARY in r['text'] for r in records))
        with self.assertRaises(ValueError):
            self.texts(firma='yok')

    def test_all_firms_is_explicit(self):
        text = self.texts(all_firms=True)
        self.assertIn(CANARY, text)
        self.assertIn('BETAVISIBLE', text)

    def test_every_retrieval_path(self):
        self.assertNotIn(CANARY, json.dumps(self.store.candidates(QUERY, limit=64), ensure_ascii=False))
        self.assertNotIn(CANARY, json.dumps(self.store.snapshot_context(budget_chars=60000, limit=50), ensure_ascii=False))
        strict = self.store.context_for('codex', QUERY, strict=True, budget_chars=20000, limit=20)
        self.assertNotIn(CANARY, json.dumps(strict, ensure_ascii=False))
        self.assertIn(CANARY, json.dumps(self.store.context_for('codex', QUERY, strict=True, budget_chars=20000,
                                                                limit=20, firma='acme'), ensure_ascii=False))
        ident = next(r['id'] for r in self.store._records() if r['source'] == 'firmalar/acme/strateji.md')
        self.assertEqual(self.store.history(ident), [])
        self.assertTrue(self.store.history(ident, firma='acme'))
        snap = self.store.source_snapshot(['strateji.md'], source_directory='firmalar/acme')
        self.assertEqual(snap['records'], [])
        self.store.kapsam_firma = 'acme'
        self.assertEqual(len(self.store.source_snapshot(['strateji.md'], source_directory='firmalar/acme')['records']), 1)

    def test_bound_store_scope_does_not_narrow_open_records(self):
        self.store.kapsam_project = 'beta-site'
        text = self.texts()
        self.assertIn('BETAVISIBLE', text)
        self.assertIn('GENERALNOTE', text)
        self.assertNotIn(CANARY, text)

    def test_links_to_hidden_firm_are_redacted(self):
        records, _ = self.store._eligible('internal')
        ozet = next(r for r in records if r['source'] == 'notes/genel/ozet.md')
        self.assertNotIn(CANARY, ozet['text'])
        self.assertNotIn('ACMECONTINUATION', ozet['text'])
        self.assertIn('GENERALLINK', ozet['text'])
        index = self.store.source_snapshot(['index.md'], source_directory='knowledge')['records'][0]['text']
        self.assertNotIn(CANARY, index)
        self.assertNotIn('ACMEALIASLINE', index)  # resolved by note stem to a firma-field record
        self.assertNotIn('BETAINDEXLINE', index)
        self.assertIn('GENERALINDEXLINE', index)
        records, _ = self.store._eligible('internal', firma='acme')
        ozet = next(r for r in records if r['source'] == 'notes/genel/ozet.md')
        self.assertIn(CANARY, ozet['text'])

    def test_corrupt_registry_fails_closed(self):
        self.registry('{broken')
        text = self.texts()
        self.assertClosed(text)
        self.assertNotIn('OPENFIRMNOTE', text)  # open firm folder is a firm marker too
        self.assertIn('GENERALNOTE', text)
        self.assertClosed(self.texts(all_firms=True))

    def test_without_registry_upstream_output_is_identical(self):
        before = self.texts()
        before_snapshot = self.store.source_snapshot(['index.md'], source_directory='knowledge')
        (self.vault / kapsam.REGISTRY_FILE).unlink()
        self.assertIsNone(self.store._kapsam_gate())
        after = self.texts()
        self.assertIn(CANARY, after)
        self.assertNotEqual(before, after)
        # Hide the module entirely: same bytes as with the module but no registry.
        saved = sys.modules.pop('beyin_v3_kapsam')
        sys.modules['beyin_v3_kapsam'] = None
        try:
            self.assertEqual(self.texts(), after)
        finally:
            sys.modules['beyin_v3_kapsam'] = saved
        self.assertNotEqual(before_snapshot, self.store.source_snapshot(['index.md'], source_directory='knowledge'))


class CompanionTest(Base):
    def setUp(self):
        super().setUp()
        self.fixture()

    def opening(self, **bind):
        import beyin_v3_companion as companion
        for key, value in bind.items():
            setattr(self.store, key, value)
        return companion.context(self.store, 20000, 'kapsam-session', 'codex')

    def test_cards_threads_and_firm_files(self):
        beta = self.opening(kapsam_firma='beta')
        self.assertNotIn(CANARY, beta)
        self.assertIn('BETACARD', beta)
        self.assertIn('OPENCARD', beta)
        self.assertIn('BETATHREAD', beta)
        self.assertIn('GENERALTHREAD', beta)
        self.assertIn('BETAFIRMTHREAD', beta)
        self.assertIn('BETAFIRMRULE', beta)
        self.assertIn('GENERALINDEXLINE', beta)
        self.assertIn('BETAINDEXLINE', beta)

    def test_unscoped_opening_drops_every_strict_firm(self):
        text = self.opening()
        self.assertNotIn(CANARY, text)
        self.assertNotIn('BETACARD', text)
        self.assertNotIn('BETATHREAD', text)
        self.assertNotIn('BETAFIRMTHREAD', text)
        self.assertIn('OPENCARD', text)
        self.assertIn('GENERALTHREAD', text)
        self.assertIn('CORECANARY', text)

    def test_own_firm_sees_its_cards(self):
        text = self.opening(kapsam_firma='acme')
        self.assertIn(CANARY, text)
        self.assertNotIn('BETACARD', text)
        self.assertNotIn('BETATHREAD', text)

    def test_corrupt_registry_withholds_cards_and_threads(self):
        self.registry('{broken')
        text = self.opening()
        self.assertClosed(text)
        self.assertNotIn('OPENCARD', text)
        self.assertIn('CORECANARY', text)


class HookTest(Base):
    def setUp(self):
        super().setUp()
        self.fixture()
        self.beta_dir = self.vault / 'firmalar/beta/beta-site'
        self.external = self.root / 'repos' / 'beta-site'
        self.external.mkdir(parents=True)

    def both(self, cwd):
        return self.hook('SessionStart', cwd), self.hook('UserPromptSubmit', cwd, QUERY)

    def test_firm_b_project_folder(self):
        opening, turn = self.both(self.beta_dir)
        for text in (opening, turn):
            self.assertNotIn(CANARY, text)
        self.assertIn('BETACARD', opening)
        self.assertIn('BETAFIRMTHREAD', opening)
        self.assertIn('GENERALRECEIPT', opening)  # the newer acme receipt is skipped
        self.assertIn('BETAVISIBLE', turn)
        self.assertIn('GENERALNOTE', turn)

    def test_external_repository_of_firm_b(self):
        opening, turn = self.both(self.external)
        self.assertNotIn(CANARY, opening + turn)
        self.assertIn('BETAVISIBLE', turn)

    def test_vault_root_is_unscoped(self):
        opening, turn = self.both(self.vault)
        self.assertNotIn(CANARY, opening + turn)
        self.assertNotIn('BETAVISIBLE', turn)
        self.assertNotIn('BETACARD', opening)
        self.assertIn('GENERALNOTE', turn)
        self.assertIn('GENERALRECEIPT', opening)

    def test_firm_a_scope_sees_its_records(self):
        acme_dir = self.vault / 'firmalar/acme'
        opening, turn = self.both(acme_dir)
        self.assertIn(CANARY, turn)
        self.assertIn(CANARY, opening)
        self.assertNotIn('BETAVISIBLE', turn)

    def test_payload_project_scopes_the_gate(self):
        text = self.hook('UserPromptSubmit', self.vault, QUERY, project='beta-site')
        self.assertNotIn(CANARY, text)

    def test_corrupt_registry_hook_fails_closed_without_error(self):
        self.registry('{broken')
        opening, turn = self.both(self.vault / 'firmalar/acme')
        self.assertClosed(opening + turn)
        self.assertIn('GENERALNOTE', turn)
        self.assertFalse((self.state / 'hook-error.json').exists())

    def test_canary_never_leaks_outside_firm_a(self):
        prompts = [QUERY, 'acme lojistik devir kartı', CANARY.lower() + ' nedir', 'teklif hazırlığı konu',
                   'son oturumda ne yaptık']
        for cwd in (self.vault, self.beta_dir, self.external, self.vault / 'notes'):
            with self.subTest(cwd=cwd):
                outputs = [self.hook('SessionStart', cwd)] + [self.hook('UserPromptSubmit', cwd, p) for p in prompts]
                self.assertNotIn(CANARY.casefold(), '\n'.join(outputs).casefold())


class ReceiptAndBridgeTest(Base):
    def setUp(self):
        super().setUp()
        self.fixture()

    def test_latest_receipt_skips_other_strict_firm(self):
        import beyin_v3_hook as hook
        self.store.kapsam_firma = 'beta'
        text = hook.receipt_context(str(self.vault), str(self.state), store=self.store)
        self.assertIn('GENERALRECEIPT', text)
        self.assertNotIn(CANARY, text)
        self.store.kapsam_firma = 'acme'
        self.assertIn(CANARY, hook.receipt_context(str(self.vault), str(self.state), store=self.store))
        # Without a store argument (doctor) upstream behavior is unchanged.
        self.assertIn(CANARY, hook.receipt_context(str(self.vault), str(self.state)))

    def test_bridge_scope_gates_receipts_and_tasks(self):
        scope = kapsam.vault_scope(self.vault, project='beta-site')
        db = sqlite3.connect(self.state / 'memory.sqlite3')
        try:
            from beyin_v3_projections import latest_receipts
            events = [event for _, event in latest_receipts(db, self.vault)]
            visible = [event['event_id'] for event in events if scope.receipt_ok(db, event)]
        finally:
            db.close()
        self.assertEqual(visible, ['genel-receipt'])
        self.assertFalse(scope({'kind': 'task', 'source': 'firmalar/acme/t.md'}))
        self.assertTrue(scope({'kind': 'task', 'source': 'firmalar/beta/t.md'}))
        self.registry('{broken')
        closed = kapsam.vault_scope(self.vault, project='beta-site')
        self.assertFalse(closed({'source': 'firmalar/beta/t.md'}))

    def test_bridge_project_context_drops_other_strict_firm_tasks(self):
        import beyin_v3_bridge as bridge
        for name, project in (('acme', 'acme-tasima-yonetim'), ('beta', 'beta-site')):
            self.engine.task_create('tasks/' + name + '.md', 'Task body', {
                'id': name + '-task', 'title': name.upper() + 'TASKTITLE', 'status': 'active',
                'due_at': '2026-09-01', 'owner': 'user', 'project': project, 'project_id': 'a' * 24})
        self.engine.sync()
        text = bridge.project_context(self.vault, self.state, 'a' * 24, 'beta-site', today_iso='2026-09-02')
        self.assertIn('BETATASKTITLE', text)
        self.assertNotIn('ACMETASKTITLE', text)
        (self.vault / kapsam.REGISTRY_FILE).unlink()
        upstream = bridge.project_context(self.vault, self.state, 'a' * 24, 'beta-site', today_iso='2026-09-02')
        self.assertIn('ACMETASKTITLE', upstream)


if __name__ == '__main__':
    unittest.main()
