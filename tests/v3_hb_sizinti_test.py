"""HamzaBeyin leak guard (scripts/hb_sizinti_kontrol.py) and its git hook installer.

Every secret-shaped value is assembled at runtime so this file never matches the guard itself.
Offline only: git runs against temporary local repositories.
"""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from v3_package_helpers import ROOT, isolated_env

SCANNER = ROOT / 'scripts/hb_sizinti_kontrol.py'
HOOKS = ROOT / 'scripts/hb_git_hooks_kur.py'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


guard = load('hb_sizinti_kontrol', SCANNER)
hooks = load('hb_git_hooks_kur', HOOKS)

GH_TOKEN = 'gh' + 'p_' + 'A1b2C3d4' * 5
SK_KEY = 's' + 'k-' + 'proj-' + 'Zx9' * 8
AWS_KEY = 'AK' + 'IA' + 'ABCDEFGH12345678'
SLACK = 'xo' + 'xb-' + '123456789012-abcdefghij'
PEM = '-----BEGIN ' + 'RSA PRIVATE KEY-----'
JWT = 'ey' + 'J' + 'hbGciOiJIUzI1NiJ9' + '.ey' + 'J' + 'zdWIiOiIxMjM0NTY3ODkwIn0' + '.' + 'abcdefghijklmnop'
MAIL = 'gercek.kisi' + '@' + 'firma-ornek.com.tr'
PROFILE = 'C:' + '\\Users\\' + 'mehmetk' + '\\Documents\\x.md'


def kinds(text, **kw):
    return [hit[2] for hit in guard.scan_text('f.md', text, **kw)]


class PatternTest(unittest.TestCase):
    def test_every_secret_shape_is_found_and_masked(self):
        for value, kind in ((GH_TOKEN, 'github-token'), (SK_KEY, 'api-key'), (AWS_KEY, 'aws-key'),
                            (SLACK, 'slack-token'), (PEM, 'private-key'), (JWT, 'jwt'), (MAIL, 'email'),
                            (PROFILE, 'windows-profile-path')):
            with self.subTest(kind=kind):
                hits = guard.scan_text('notes/a.md', 'once\nx = "' + value + '"\n')
                self.assertEqual([(h[0], h[1], h[2]) for h in hits], [('notes/a.md', 2, kind)])
                self.assertNotIn(value, hits[0][3])

    def test_allowlisted_addresses_and_placeholders_pass(self):
        clean = '\n'.join([
            'Co-Authored-By: Claude <noreply' + '@anthropic.com>',
            '12345+someone' + '@users.noreply.github.com', 'ali' + '@example.com', 'x' + '@sub.example.org',
            'a' + '@host.test', 'git' + '@github.com:owner/repo.git', '@CLAUDE.md ve @AGENTS.md',
            'https://user:pass' + '@github.com/a', 'actions/checkout@11d5960a326750d5838078e36cf38b85af677262',
            'C:' + '\\Users\\<kullanici>\\AppData', 'C:/Users/%USERNAME%/x', 'C:' + '\\Users\\Public\\x',
            'react@18.3.1', 'sk-short'])
        self.assertEqual(guard.scan_text('ok.md', clean), [])

    def test_inline_marker_skips_only_its_line(self):
        text = 'fixture = "' + GH_TOKEN + '"  # ' + guard.MARKER + '\nleak = "' + GH_TOKEN + '"\n'
        self.assertEqual([h[1] for h in guard.scan_text('t.py', text)], [2])

    def test_precise_allowlist_matches_path_kind_and_value_hash(self):
        digest = guard.value_hash(SK_KEY)
        allow = {('tests/fixture_*.py', 'api-key', digest)}
        line = 'k = "' + SK_KEY + '"\n'
        self.assertEqual(guard.scan_text('tests/fixture_a.py', line, allow=allow), [])
        self.assertEqual(len(guard.scan_text('src/real.py', line, allow=allow)), 1)
        other = 'k = "' + SK_KEY + 'X"\n'
        self.assertEqual(len(guard.scan_text('tests/fixture_a.py', other, allow=allow)), 1)
        # Pre-push names files "<commit>:<path>"; the allowlist still applies to the path part only.
        self.assertEqual(guard.scan_text('c7b559dcda:tests/fixture_a.py', line, allow=allow), [])
        hits = guard.scan_text('c7b559dcda:src/real.py', line, allow=allow)
        self.assertEqual((len(hits), hits[0][0]), (1, 'c7b559dcda:src/real.py'))


class LocalWordsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_turkish_aware_casefold(self):
        for a, b in (('İSTANBUL', 'istanbul'), ('ISPARTA', 'ısparta'), ('Işık', 'IŞIK'), ('ÇİÇEK', 'çiçek')):
            with self.subTest(a=a):
                self.assertEqual(guard.fold(a), guard.fold(b))

    def test_word_list_is_read_from_localappdata_and_xdg_locations(self):
        local = self.root / 'local' / 'hamzabeyin'; local.mkdir(parents=True)
        (local / guard.WORDS_NAME).write_text('\ufeff# yorum\nGizliFirma\n\n  Kızılırmak Proje  \n', encoding='utf-8')
        home = self.root / 'home'; config = home / '.config' / 'hamzabeyin'; config.mkdir(parents=True)
        (config / guard.WORDS_NAME).write_text('ozel-kod\n', encoding='utf-8')
        paths = guard.word_list_paths({'LOCALAPPDATA': str(self.root / 'local'), 'HOME': str(home)})
        words = guard.load_words(paths)
        self.assertEqual(sorted(words), sorted([guard.fold('GizliFirma'), guard.fold('Kızılırmak Proje'), 'ozel-kod']))
        text = 'Toplanti: GIZLIFIRMA ile.\nKIZILIRMAK PROJE taslagi\nnormal satir\nOZEL-KOD\n'
        self.assertEqual([h[1] for h in guard.scan_text('n.md', text, words=words)], [1, 2, 4])
        self.assertTrue(all(h[2] == 'local-word' for h in guard.scan_text('n.md', text, words=words)))

    def test_missing_word_list_is_not_an_error(self):
        self.assertEqual(guard.load_words([self.root / 'yok.txt']), [])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = isolated_env(self.root / 'home')

    def run_cli(self, *args, cwd=None, stdin=None):
        return subprocess.run([sys.executable, str(SCANNER), *map(str, args)], cwd=cwd or self.root,
                              env=self.env, input=stdin, capture_output=True, text=True, encoding='utf-8')

    def test_tree_scan_reports_file_line_and_exit_code(self):
        tree = self.root / 'tree'; (tree / 'docs').mkdir(parents=True)
        (tree / 'docs' / 'a.md').write_text('temiz\n', encoding='utf-8')
        self.assertEqual(self.run_cli('--tree', tree, '--repo', tree).returncode, 0)
        (tree / 'docs' / 'b.md').write_text('satir\nanahtar: ' + GH_TOKEN + '\n', encoding='utf-8')
        (tree / 'bin.dat').write_bytes(b'\0' + GH_TOKEN.encode())
        result = self.run_cli('--tree', tree, '--repo', tree)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ['docs/b.md:2: github-token: ' + guard.mask(GH_TOKEN)])
        self.assertNotIn(GH_TOKEN, result.stdout + result.stderr)

    def test_local_word_list_from_isolated_profile_is_used(self):
        words = Path(self.env['LOCALAPPDATA']) / 'hamzabeyin'; words.mkdir(parents=True)
        (words / guard.WORDS_NAME).write_text('İkizler Holding\n', encoding='utf-8')
        tree = self.root / 'tree'; tree.mkdir()
        (tree / 'n.md').write_text('ikizler holding toplantisi\n', encoding='utf-8')
        self.assertEqual(self.run_cli('--tree', tree, '--repo', tree).returncode, 1)
        self.assertEqual(self.run_cli('--tree', tree, '--repo', tree, '--no-local-words').returncode, 0)

    def test_upstream_derived_tree_is_clean_with_the_shipped_allowlist(self):
        targets = [ROOT / name for name in ('template', 'scripts', 'tests', 'docs/v3', 'beyin.md', 'README.md',
                                            '.github')]
        result = self.run_cli('--tree', *targets, '--repo', ROOT, '--no-local-words', cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(shutil.which('git'), 'git not available')
class GitHookTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = dict(isolated_env(self.root / 'home'), GIT_CONFIG_NOSYSTEM='1',
                        GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='t' + '@example.com',
                        GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='t' + '@example.com')
        self.env['PATH'] = os.environ.get('PATH', '')
        self.repo = self.root / 'repo'
        self.git('init', '-q', '-b', 'main', str(self.repo), cwd=self.root)
        (self.repo / 'scripts').mkdir()
        shutil.copy2(SCANNER, self.repo / 'scripts' / SCANNER.name)

    def git(self, *args, cwd=None, check=True):
        result = subprocess.run(['git', *args], cwd=cwd or self.repo, env=self.env, capture_output=True,
                                text=True, encoding='utf-8')
        if check and result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        return result

    def test_staged_mode_reads_the_index_not_the_working_copy(self):
        note = self.repo / 'a.md'
        note.write_text('anahtar ' + AWS_KEY + '\n', encoding='utf-8')
        self.git('add', 'a.md')
        note.write_text('temiz\n', encoding='utf-8')
        result = subprocess.run([sys.executable, str(SCANNER), '--staged', '--repo', str(self.repo), '--no-local-words'],
                                env=self.env, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('a.md:1: aws-key', result.stdout)

    def test_installed_hooks_block_commit_and_push(self):
        written = hooks.install(self.repo)
        self.assertEqual(sorted(Path(p).name for p in written), ['pre-commit', 'pre-push'])
        body = (self.repo / '.git/hooks/pre-commit').read_text(encoding='utf-8')
        self.assertIn(Path(sys.executable).as_posix(), body)
        self.assertNotIn('\r\n', body)
        (self.repo / 'ok.md').write_text('temiz\n', encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-q', '-m', 'temiz')
        (self.repo / 'leak.md').write_text('profil ' + PROFILE + '\n', encoding='utf-8')
        self.git('add', 'leak.md')
        blocked = self.git('commit', '-q', '-m', 'sizinti', check=False)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn('leak.md:1: windows-profile-path', blocked.stdout + blocked.stderr)
        self.git('commit', '-q', '--no-verify', '-m', 'atlatildi')
        remote = self.root / 'remote.git'
        self.git('init', '-q', '--bare', str(remote), cwd=self.root)
        self.git('remote', 'add', 'origin', str(remote))
        pushed = self.git('push', '-q', 'origin', 'main', check=False)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertIn('leak.md:1: windows-profile-path', pushed.stdout + pushed.stderr)
        self.assertEqual(self.git('ls-remote', str(remote)).stdout.strip(), '')

    def test_foreign_hook_is_kept_unless_forced_and_restored_on_uninstall(self):
        hook = self.repo / '.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\necho mine\n', encoding='utf-8')
        with self.assertRaises(SystemExit):
            hooks.install(self.repo)
        hooks.install(self.repo, force=True)
        self.assertTrue((self.repo / '.git/hooks/pre-commit.hb-yedek').exists())
        hooks.uninstall(self.repo)
        self.assertEqual(hook.read_text(encoding='utf-8'), '#!/bin/sh\necho mine\n')
        self.assertFalse((self.repo / '.git/hooks/pre-push').exists())

    def test_push_reports_a_private_commit_email(self):
        (self.repo / 'ok.md').write_text('temiz\n', encoding='utf-8')
        self.git('add', '.')
        env = dict(self.env, GIT_AUTHOR_EMAIL=MAIL)
        subprocess.run(['git', 'commit', '-q', '-m', 'x'], cwd=self.repo, env=env, check=True, capture_output=True)
        head = self.git('rev-parse', 'HEAD').stdout.strip()
        result = subprocess.run([sys.executable, str(SCANNER), '--push', '--repo', str(self.repo), '--no-local-words'],
                                input=f'refs/heads/main {head} refs/heads/main {"0" * 40}\n', env=self.env,
                                capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 1)
        self.assertIn('commit-email', result.stdout)
        self.assertNotIn(MAIL, result.stdout)


if __name__ == '__main__':
    unittest.main()
