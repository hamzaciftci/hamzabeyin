"""HamzaBeyin çalışma sistemi kurulumu (`beyin_v3_worksystem.py`).

Yalnız geçici HOME / CLAUDE_CONFIG_DIR / CODEX_HOME / HAMZABEYIN_HOME kullanır; kullanıcının
gerçek istemci ayarlarına dokunmaz.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'template/.claude/scripts/beyin_v3_worksystem.py'
sys.path.insert(0, str(SCRIPT.parent))
import beyin_v3_worksystem as ws  # noqa: E402


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.vault = base / 'vault'
        self.vault.mkdir()
        (self.vault / 'beyin.py').write_bytes(('# test\n').encode('utf-8'))
        self.claude = base / 'claude-config'
        self.codex = base / 'codex-home'
        self.env = {'HOME': str(base / 'home'), 'USERPROFILE': str(base / 'home'),
                    'CLAUDE_CONFIG_DIR': str(self.claude), 'CODEX_HOME': str(self.codex),
                    'HAMZABEYIN_HOME': str(base / 'hb')}
        self.python = str(base / 'python.exe')
        Path(self.python).write_bytes(b'')

    def install(self, apply=True, clients=('claude', 'codex')):
        return ws.install(self.vault, list(clients), self.python, apply=apply, env=self.env)

    def results(self, report):
        return {Path(a['path']).relative_to(Path(self.tmp.name)).as_posix(): a['result'] for a in report['actions']}


class ContentTest(unittest.TestCase):
    def test_frontmatter_is_valid_and_names_match(self):
        items = list(ws.SKILLS.items()) + list(ws.AGENTS.items())
        for name, text in items:
            with self.subTest(name=name):
                match = re.match(r'---\n(.*?)\n---\n', text, re.S)
                self.assertIsNotNone(match)
                fields = dict(line.split(': ', 1) for line in match.group(1).splitlines())
                self.assertEqual(fields['name'], name)
                self.assertTrue(name.startswith('hamza-'))
                # YAML düz skaler: değer içinde ': ' ya da ' #' olmamalı
                self.assertNotIn(': ', fields['description'])
                self.assertNotIn(' #', fields['description'])
                self.assertLess(len(fields['description']), 1024)

    def test_agent_models_are_aliases(self):
        models = {name: re.search(r'^model: (\S+)$', text, re.M).group(1) for name, text in ws.AGENTS.items()}
        self.assertEqual(models, {'hamza-builder': 'opus', 'hamza-routine': 'sonnet', 'hamza-reviewer': 'opus'})
        self.assertIn('Hiçbir kaynak dosyayı değiştirme', ws.AGENTS['hamza-reviewer'])

    def test_no_separate_memory_store_and_no_machine_paths(self):
        source = SCRIPT.read_bytes().decode('utf-8')
        self.assertNotIn('.hamza-brain/', source.split('"""', 2)[2])
        self.assertIsNone(re.search(r'[A-Za-z]:(\\\\|\\|/)Users', source))
        self.assertNotIn('OneDrive', source)
        for text in list(ws.SKILLS.values()) + list(ws.AGENTS.values()):
            self.assertNotIn('.worksystem/', text)

    def test_crosscheck_merged_into_verify(self):
        self.assertNotIn('hamza-crosscheck', ws.SKILLS)
        self.assertIn('codex exec --sandbox read-only', ws.SKILLS['hamza-verify'])
        self.assertIn('claude -p --agent hamza-reviewer', ws.SKILLS['hamza-verify'])


class InstallTest(Fixture):
    def test_plan_writes_nothing(self):
        report = self.install(apply=False)
        self.assertEqual(report['conflicts'], 0)
        self.assertFalse(self.claude.exists())
        self.assertFalse(self.codex.exists())
        self.assertFalse(Path(self.env['HAMZABEYIN_HOME']).exists())

    def test_install_writes_native_locations_and_status_is_clean(self):
        report = self.install()
        self.assertEqual(report['conflicts'], 0)
        for name in ws.SKILLS:
            self.assertTrue((self.claude / 'skills' / name / 'SKILL.md').is_file())
            self.assertTrue((self.codex / 'skills' / name / 'SKILL.md').is_file())
        for name in ws.AGENTS:
            self.assertTrue((self.claude / 'agents' / (name + '.md')).is_file())
        self.assertFalse((self.codex / 'agents').exists())
        claude_md = (self.claude / 'CLAUDE.md').read_bytes().decode('utf-8')
        agents_md = (self.codex / 'AGENTS.md').read_bytes().decode('utf-8')
        self.assertEqual(claude_md, agents_md)
        self.assertIn(str(self.vault.resolve()), claude_md)
        self.assertIn(self.python if os.name != 'nt' else Path(self.python).as_posix(), claude_md)
        status = ws.status(env=self.env)
        self.assertEqual(status['problems'], [])
        self.assertTrue(all(item['state'] == 'tamam' for item in status['items']))

    def test_companion_rules_path_is_in_global_block(self):
        companion = self.vault / '🔮 Arkadaş'
        companion.mkdir()
        for name in ('Core.md', 'Kurallar.md'):
            (companion / name).write_bytes(b'# x\n')
        self.install(clients=['codex'])
        text = (self.codex / 'AGENTS.md').read_bytes().decode('utf-8')
        self.assertIn(str((companion / 'Kurallar.md').resolve()), text)
        self.assertNotIn('Kişisel çalışma tercihleri', ws.instruction_block(self.tmp.name, 'py'))

    def test_reinstall_is_idempotent(self):
        self.install()
        report = self.install()
        self.assertEqual(set(self.results(report).values()), {'ayni'})

    def test_existing_instructions_are_kept_and_backed_up(self):
        self.claude.mkdir(parents=True)
        original = '# graphify\n- kullanıcı bölümü\r\n'
        (self.claude / 'CLAUDE.md').write_bytes((original).encode('utf-8'))
        report = self.install(clients=['claude'])
        text = (self.claude / 'CLAUDE.md').read_bytes().decode('utf-8')
        self.assertTrue(text.startswith(original))
        self.assertEqual(text.count(ws.BLOCK_START), 1)
        action = next(a for a in report['actions'] if a['path'].endswith('CLAUDE.md'))
        self.assertEqual(Path(action['yedek']).read_bytes().decode('utf-8'), original)
        # Blok güncellenince kullanıcı bölümü yine korunur, ikinci yedek alınmaz
        self.install(clients=['claude'])
        backups = list((Path(self.env['HAMZABEYIN_HOME']) / 'calisma-sistemi' / 'yedek').iterdir())
        self.assertEqual(len(backups), 1)

    def test_user_skill_with_same_name_is_never_overwritten(self):
        mine = self.claude / 'skills' / 'hamza-goal' / 'SKILL.md'
        mine.parent.mkdir(parents=True)
        mine.write_bytes(('kullanıcının kendi skill\'i\n').encode('utf-8'))
        report = self.install(clients=['claude'])
        self.assertEqual(report['conflicts'], 1)
        self.assertEqual(mine.read_bytes().decode('utf-8'), 'kullanıcının kendi skill\'i\n')
        removed = ws.uninstall(['claude'], apply=True, env=self.env)
        self.assertNotIn(ws.key(mine), {a['path'] for a in removed['actions']})
        self.assertTrue(mine.exists())

    def test_owned_file_is_upgraded_but_user_edit_is_kept(self):
        self.install(clients=['claude'])
        path = self.claude / 'agents' / 'hamza-routine.md'
        path.write_bytes(('kullanıcı düzenledi\n').encode('utf-8'))
        status = ws.status(env=self.env)
        self.assertIn('degismis', {i['state'] for i in status['items'] if i['path'] == str(path)})
        report = self.install(clients=['claude'])
        self.assertEqual(self.results(report)[path.relative_to(Path(self.tmp.name)).as_posix()], 'cakisma')
        self.assertEqual(path.read_bytes().decode('utf-8'), 'kullanıcı düzenledi\n')

    def test_old_owned_content_is_updated(self):
        self.install(clients=['codex'])
        manifest_path, manifest = ws.load_manifest(self.env)
        path = self.codex / 'skills' / 'hamza-status' / 'SKILL.md'
        old = 'eski sürüm\n'
        path.write_bytes((old).encode('utf-8'))
        manifest['clients']['codex']['files'][ws.key(path)] = ws.digest(old)
        manifest_path.write_bytes((json.dumps(manifest)).encode('utf-8'))
        report = self.install(clients=['codex'])
        self.assertIn('guncelle', report['actions'][[a['path'] for a in report['actions']].index(str(path))]['result'])
        self.assertEqual(path.read_bytes().decode('utf-8'), ws.SKILLS['hamza-status'])

    def test_broken_markers_are_a_conflict(self):
        self.codex.mkdir(parents=True)
        broken = 'not\n' + ws.BLOCK_START + '\nyarım kalmış\n'
        (self.codex / 'AGENTS.md').write_bytes((broken).encode('utf-8'))
        report = self.install(clients=['codex'])
        self.assertEqual(report['conflicts'], 1)
        self.assertEqual((self.codex / 'AGENTS.md').read_bytes().decode('utf-8'), broken)

    def test_missing_vault_is_rejected(self):
        with self.assertRaises(ws.WorksystemError):
            ws.install(self.vault / 'yok', ['claude'], self.python, env=self.env)


class UninstallTest(Fixture):
    def test_uninstall_removes_only_owned_content(self):
        self.claude.mkdir(parents=True)
        (self.claude / 'CLAUDE.md').write_bytes(('# benim\n').encode('utf-8'))
        other = self.claude / 'skills' / 'graphify' / 'SKILL.md'
        other.parent.mkdir(parents=True)
        other.write_bytes(('x\n').encode('utf-8'))
        self.install()
        report = ws.uninstall(['claude', 'codex'], apply=True, env=self.env)
        self.assertNotIn('korundu', {a['result'] for a in report['actions']})
        self.assertEqual((self.claude / 'CLAUDE.md').read_bytes().decode('utf-8'), '# benim\n')
        self.assertFalse((self.codex / 'AGENTS.md').exists())  # kurulumun yarattığı dosya
        self.assertTrue(other.exists())
        self.assertFalse((self.claude / 'skills' / 'hamza-goal').exists())
        self.assertFalse((self.claude / 'agents').exists())
        self.assertEqual(ws.load_manifest(self.env)[1]['clients'], {})
        self.assertIn('kurulu değil', ws.status(env=self.env)['problems'])

    def test_uninstall_preview_changes_nothing(self):
        self.install(clients=['claude'])
        before = sorted(p.as_posix() for p in self.claude.rglob('*'))
        ws.uninstall(['claude'], apply=False, env=self.env)
        self.assertEqual(before, sorted(p.as_posix() for p in self.claude.rglob('*')))


class ReviewRegressionTest(Fixture):
    """Bağımsız incelemede bulunan hata modları (H1, H2, M1–M4, L1–L3, L5)."""

    def roundtrip(self, original):
        self.codex.mkdir(parents=True, exist_ok=True)
        path = self.codex / 'AGENTS.md'
        path.write_bytes(original)
        self.assertEqual(self.install(clients=['codex'])['conflicts'], 0)
        self.assertEqual(self.install(clients=['codex'])['conflicts'], 0)
        ws.uninstall(['codex'], apply=True, env=self.env)
        return path.read_bytes()

    def test_outside_content_returns_byte_for_byte(self):
        for original in (b'# a\r\nb', b'x\n\n', b'\n\n', b'x', b'# a\r\n', 'çalış\n'.encode('utf-8')):
            with self.subTest(original=original):
                self.assertEqual(self.roundtrip(original), original)
                ws.uninstall(['codex'], apply=True, env=self.env)

    def test_crlf_file_gets_crlf_block(self):
        self.codex.mkdir(parents=True)
        (self.codex / 'AGENTS.md').write_bytes(b'# a\r\n')
        self.install(clients=['codex'])
        data = (self.codex / 'AGENTS.md').read_bytes()
        self.assertNotIn(b'\n', data.replace(b'\r\n', b''))
        self.assertEqual(ws.status(env=self.env)['problems'], [])

    def test_edited_block_is_neither_overwritten_nor_deleted(self):
        self.install(clients=['claude'])
        path = self.claude / 'CLAUDE.md'
        edited = path.read_bytes().decode('utf-8').replace('Türkçe iletişim', 'Türkçe iletişim (elle)')
        path.write_bytes(edited.encode('utf-8'))
        self.assertIn('degismis', {i['state'] for i in ws.status(env=self.env)['items'] if i['path'] == str(path)})
        report = self.install(clients=['claude'])
        self.assertEqual(self.results(report)['claude-config/CLAUDE.md'], 'cakisma')
        self.assertEqual(path.read_bytes().decode('utf-8'), edited)
        removed = ws.uninstall(['claude'], apply=True, env=self.env)
        self.assertIn('korundu', {a['result'] for a in removed['actions'] if a['path'] == ws.key(path)})
        self.assertEqual(path.read_bytes().decode('utf-8'), edited)

    def test_non_utf8_instruction_file_is_a_conflict_not_a_crash(self):
        self.claude.mkdir(parents=True)
        utf16 = '# benim\n'.encode('utf-16')
        (self.claude / 'CLAUDE.md').write_bytes(utf16)
        report = self.install(clients=['claude'])
        self.assertEqual(self.results(report)['claude-config/CLAUDE.md'], 'cakisma')
        self.assertEqual((self.claude / 'CLAUDE.md').read_bytes(), utf16)
        self.assertIn('bozuk', {i['state'] for i in ws.status(env=self.env)['items']})

    @unittest.skipIf(os.name != 'nt', 'salt okunur dosya davranışı Windows özniteliğiyle sınanır')
    def test_write_error_is_reported_and_manifest_still_saved(self):
        self.claude.mkdir(parents=True)
        locked = self.claude / 'CLAUDE.md'
        locked.write_bytes(b'# benim\n')
        os.chmod(locked, 0o444)
        self.addCleanup(os.chmod, locked, 0o666)
        report = self.install(clients=['claude'])
        self.assertEqual(self.results(report)['claude-config/CLAUDE.md'], 'hata')
        self.assertEqual(locked.read_bytes(), b'# benim\n')
        owned = ws.load_manifest(self.env)[1]['clients']['claude']['files']
        self.assertEqual(len(owned), len(ws.SKILLS) + len(ws.AGENTS))

    def test_shared_client_root_is_rejected(self):
        self.env['CODEX_HOME'] = self.env['CLAUDE_CONFIG_DIR']
        with self.assertRaises(ws.WorksystemError):
            self.install(apply=False)
        with self.assertRaises(ws.WorksystemError):
            ws.uninstall(['claude'], env=self.env)

    def test_path_owned_by_other_client_is_a_conflict(self):
        self.install(clients=['claude'])
        self.env['CODEX_HOME'] = self.env['CLAUDE_CONFIG_DIR']
        self.env['CLAUDE_CONFIG_DIR'] = str(Path(self.tmp.name) / 'baska')
        report = self.install(clients=['codex'])
        skill_results = {a['result'] for a in report['actions'] if a['kind'] == 'file'}
        self.assertEqual(skill_results, {'cakisma'})
        self.env['CLAUDE_CONFIG_DIR'] = str(self.claude)
        self.env['CODEX_HOME'] = str(self.codex)
        claude_items = [i for i in ws.status(env=self.env)['items'] if i['client'] == 'claude']
        self.assertEqual({i['state'] for i in claude_items}, {'tamam'})
        ws.uninstall(['codex'], apply=True, env=self.env)
        self.assertTrue(all((self.claude / 'skills' / n / 'SKILL.md').exists() for n in ws.SKILLS))

    def test_malformed_manifest_is_a_clean_error(self):
        path = Path(self.env['HAMZABEYIN_HOME']) / 'calisma-sistemi' / ws.MANIFEST_NAME
        path.parent.mkdir(parents=True)
        for bad in ({'schema': 1, 'clients': {'claude': []}},
                    {'schema': 1, 'clients': {'claude': {'files': []}}},
                    {'schema': 1, 'clients': {'cursor': {}}}):
            with self.subTest(bad=bad):
                path.write_bytes(json.dumps(bad).encode('utf-8'))
                with self.assertRaises(ws.WorksystemError):
                    self.install(apply=False)
                with self.assertRaises(ws.WorksystemError):
                    ws.uninstall(['claude'], env=self.env)

    def test_running_operation_lock_blocks_a_second_apply(self):
        with ws.Lock(self.env):
            with self.assertRaises(ws.WorksystemError):
                self.install()
        self.assertEqual(self.install()['conflicts'], 0)

    def test_duplicate_clients_are_ignored(self):
        self.assertEqual(ws.parse_clients('claude,claude, codex'), ['claude', 'codex'])

    @unittest.skipIf(os.name != 'nt', 'Windows yolları büyük/küçük harfe duyarsız')
    def test_path_case_does_not_break_ownership(self):
        self.install(clients=['codex'])
        self.env['CODEX_HOME'] = self.env['CODEX_HOME'].upper()
        report = self.install(clients=['codex'])
        self.assertEqual(set(self.results_upper(report)), {'ayni'})

    def results_upper(self, report):
        return [a['result'] for a in report['actions']]

    def test_preexisting_empty_folder_survives_uninstall(self):
        (self.claude / 'agents').mkdir(parents=True)
        self.install(clients=['claude'])
        ws.uninstall(['claude'], apply=True, env=self.env)
        self.assertTrue((self.claude / 'agents').is_dir())
        self.assertFalse((self.claude / 'skills').exists())  # kurulumun açtığı klasör


class ProjectLinkTest(Fixture):
    def test_crlf_project_and_remove_roundtrip(self):
        project = Path(self.tmp.name) / 'proje'
        project.mkdir()
        original = b'# P\r\nline'
        (project / 'CLAUDE.md').write_bytes(original)
        report = ws.link_project(project, 'kurgu', apply=True, env=self.env)
        self.assertTrue((project / 'CLAUDE.md').read_bytes().startswith(b'@AGENTS.md\r\n\r\n# P'))
        self.assertEqual(len(report['yedek']), 1)
        ws.link_project(project, 'kurgu', apply=True, remove=True, env=self.env)
        self.assertFalse((project / 'AGENTS.md').exists())
        self.assertEqual((project / 'CLAUDE.md').read_bytes(), original)

    def link_roundtrip(self, agents=None, claude=None):
        project = Path(self.tmp.name) / ('p-' + str(abs(hash((agents, claude)))))
        project.mkdir()
        if agents is not None:
            (project / 'AGENTS.md').write_bytes(agents)
        if claude is not None:
            (project / 'CLAUDE.md').write_bytes(claude)
        ws.link_project(project, 'kurgu', apply=True, env=self.env)
        again = ws.link_project(project, 'kurgu', apply=True, env=self.env)
        self.assertEqual({a['result'] for a in again['actions']}, {'ayni'})
        ws.link_project(project, 'kurgu', apply=True, remove=True, env=self.env)
        read = lambda n: (project / n).read_bytes() if (project / n).exists() else None  # noqa: E731
        return read('AGENTS.md'), read('CLAUDE.md')

    def test_link_remove_is_byte_for_byte(self):
        cases = [(None, None), (b'# x', None), (b'# x\r\n', b'# c\r\n'), (b'kendi\n', b'# c\n'),
                 (None, b'@AGENTS.md\n'), (None, b'# P\r\nline'), (b'x\n\n', b'@AGENTS.md\n\n# c\n')]
        for agents, claude in cases:
            with self.subTest(agents=agents, claude=claude):
                self.assertEqual(self.link_roundtrip(agents, claude), (agents, claude))

    def test_strict_firm_project_id_warns(self):
        (self.vault / '.hamzabeyin.json').write_bytes(json.dumps(
            {'schema': 1, 'firmalar': {'ornek-firma': {'izolasyon': 'kati', 'projeler': ['ornek-site']}}}).encode('utf-8'))
        self.install(clients=['claude'])
        project = Path(self.tmp.name) / 'p2'
        project.mkdir()
        self.assertIn('uyari', ws.link_project(project, 'ornek-site', env=self.env))
        self.assertNotIn('uyari', ws.link_project(project, 'kendi-projem', env=self.env))


    def test_link_adds_block_and_import_without_losing_content(self):
        project = Path(self.tmp.name) / 'proje'
        project.mkdir()
        (project / 'CLAUDE.md').write_bytes(('# Proje kuralları\n').encode('utf-8'))
        ws.link_project(project, 'kurgu-site', apply=True)
        claude = (project / 'CLAUDE.md').read_bytes().decode('utf-8')
        self.assertTrue(claude.startswith('@AGENTS.md\n'))
        self.assertIn('# Proje kuralları', claude)
        agents = (project / 'AGENTS.md').read_bytes().decode('utf-8')
        self.assertIn('--project kurgu-site', agents)
        self.assertNotIn(str(self.vault), agents)  # public depoya makine yolu girmez
        again = ws.link_project(project, 'kurgu-site', apply=True)
        self.assertEqual({a['result'] for a in again['actions']}, {'ayni'})

    def test_bad_project_id_is_rejected(self):
        with self.assertRaises(ws.WorksystemError):
            ws.link_project(self.tmp.name, '../kaçış')


class CliTest(Fixture):
    def run_cli(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE_', 'CODEX_', 'HAMZABEYIN_'))}
        env.update(self.env, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, env=env, timeout=60)

    def test_cli_plan_install_status(self):
        plan = self.run_cli('plan', '--vault', str(self.vault))
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertFalse(self.claude.exists())
        done = self.run_cli('install', '--vault', str(self.vault), '--apply')
        self.assertEqual(done.returncode, 0, done.stderr)
        status = self.run_cli('status')
        self.assertEqual(status.returncode, 0, status.stdout)
        self.assertEqual(json.loads(status.stdout.decode('utf-8'))['problems'], [])
        bad = self.run_cli('install', '--vault', str(self.vault), '--client', 'cursor')
        self.assertEqual(bad.returncode, 1)
        self.assertIn('bilinmeyen', bad.stderr.decode('utf-8'))


if __name__ == '__main__':
    unittest.main()
