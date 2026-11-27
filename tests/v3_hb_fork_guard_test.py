"""HAMZABEYIN fork guard: the update channel, install recipe and packaging stay on the fork.

An upstream merge that restores the avenoxai release source, the upstream install links, or a
narrower package glob turns this test red. Offline only; no network calls.
"""
import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from v3_package_helpers import ROOT, isolated_env, run_python

SCRIPTS = ROOT / 'template/.claude/scripts'
sys.path.insert(0, str(SCRIPTS))
import beyin_v3_releases as releases  # noqa: E402
import beyin_v3_update as updater  # noqa: E402

FORK = 'hamzaciftci/hamzabeyin'
UPSTREAM = 'avenoxai'
# Fork runtime modules added next to the upstream ones; they must ship with every package.
FORK_MODULES = ('beyin_v3_kapsam.py', 'beyin_v3_hamzabeyin.py', 'beyin_v3_merkez.py', 'beyin_v3_merkez_ui.py')


def text(relative):
    return (ROOT / relative).read_text(encoding='utf-8')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


class ReleaseChannelGuardTest(unittest.TestCase):
    def test_release_repo_is_the_fork_and_everything_derives_from_it(self):
        self.assertEqual(releases.RELEASE_REPO, FORK)
        self.assertEqual(releases.OFFICIAL, 'https://api.github.com/repos/' + FORK + '/releases/latest')
        self.assertEqual(releases.WEB, 'https://github.com/' + FORK + '/releases/')
        self.assertEqual(releases.OFFICIAL_WEBS, (releases.WEB,))
        self.assertEqual(releases.USER_AGENT, 'hamzabeyin-updater')

    def test_release_repo_cannot_be_redirected_from_the_environment(self):
        hostile = {name: 'evil/evil' for name in (
            'BEYIN_RELEASE_REPO', 'HAMZABEYIN_RELEASE_REPO', 'RELEASE_REPO', 'BEYIN_V3_RELEASE_REPO',
            'BEYIN_RELEASE_URL', 'BEYIN_UPDATE_URL', 'GITHUB_REPOSITORY')}
        with patch.dict(os.environ, hostile):
            fresh = load('beyin_v3_releases_env_probe', SCRIPTS / 'beyin_v3_releases.py')
        self.assertEqual(fresh.RELEASE_REPO, FORK)
        self.assertEqual(fresh.OFFICIAL_WEBS, ('https://github.com/' + FORK + '/releases/',))
        source = text('template/.claude/scripts/beyin_v3_releases.py')
        line = next(l for l in source.splitlines() if l.startswith('RELEASE_REPO'))
        self.assertEqual(line, "RELEASE_REPO = '" + FORK + "'")

    def test_updater_and_release_modules_never_name_upstream(self):
        for relative in ('template/.claude/scripts/beyin_v3_releases.py', 'template/.claude/scripts/beyin_v3_update.py'):
            with self.subTest(relative=relative):
                self.assertNotIn(UPSTREAM, text(relative).lower())
        self.assertFalse(hasattr(updater, 'OFFICIAL'), 'dead upstream constant came back in beyin_v3_update.py')

    def test_no_packaged_runtime_file_points_at_an_upstream_release_source(self):
        packaged = [ROOT / 'scripts' / n for n in ('install_v3.py', 'beyin_v3.py', 'beyin_entry.py')]
        packaged += sorted(SCRIPTS.glob('beyin_v3*.py'))
        pattern = re.compile(r'(api\.github\.com/repos/|github\.com/)avenoxai/[^/\s\'"]+/(releases|blob)', re.I)
        for path in packaged:
            with self.subTest(path=path.name):
                self.assertIsNone(pattern.search(path.read_text(encoding='utf-8')))

    def test_upstream_release_metadata_is_rejected(self):
        for slug in ('avenoxai/avenoxbeyin', 'avenoxai/beyin'):
            url = 'https://github.com/' + slug + '/releases/download/v9.0.0/beyin-v3-9.0.0.zip'
            release = {'id': 1, 'tag_name': 'v9.0.0', 'draft': False, 'prerelease': False,
                       'published_at': '2026-11-01T00:00:00Z',
                       'assets': [{'id': 2, 'name': 'beyin-v3-9.0.0.zip', 'state': 'uploaded',
                                   'browser_download_url': url, 'size': 10, 'digest': 'sha256:' + '0' * 64}]}
            with self.subTest(slug=slug), self.assertRaisesRegex(releases.ReleaseError, 'invalid_asset'):
                releases.release_metadata(release)

    def test_release_workflow_publishes_and_checks_the_fork(self):
        workflow = text('.github/workflows/release.yml')
        self.assertIn("r.RELEASE_REPO == os.environ['GITHUB_REPOSITORY']", workflow)
        self.assertNotIn('AvenoxBeyin v$VERSION', workflow)
        # HB-02: CI only drafts; the signed publish happens on the maintainer machine (hb_release_yayinla.py).
        self.assertIn('--draft', workflow)
        self.assertNotRegex(workflow, r'(?i)draft\W{0,3}(=|:)\W{0,3}false|make_latest|--latest|releases/[^\s]*/latest')


class InstallRecipeGuardTest(unittest.TestCase):
    def test_agent_recipe_installs_only_fork_releases(self):
        recipe = text('beyin.md')
        for needle in ('https://api.github.com/repos/' + FORK + '/releases/latest',
                       'https://github.com/' + FORK + '/releases/latest',
                       'https://github.com/' + FORK + '/releases/download/vX.Y.Z/beyin-v3-X.Y.Z.zip',
                       'Yalniz `' + FORK + '` deposunun'):
            self.assertIn(needle, recipe)
        self.assertNotRegex(recipe, r'avenoxai/[^/\s`]+/releases')
        self.assertNotRegex(recipe, r'repos/avenoxai')
        self.assertNotIn('avenox.lol', recipe)

    def test_readme_and_update_guide_download_from_the_fork(self):
        readme = text('README.md')
        self.assertIn('https://github.com/' + FORK + '/releases/latest', readme)
        self.assertIn('https://raw.githubusercontent.com/' + FORK + '/main/beyin.md', readme)
        self.assertNotRegex(readme, r'avenoxai/[^/\s)]+/releases')
        self.assertNotIn('avenox.io/beyin.md', readme)
        guide = text('docs/v3/UPDATE.md')
        self.assertIn('https://github.com/' + FORK + '/releases/latest', guide)
        self.assertNotRegex(guide, r'avenoxai/[^/\s)]+/releases/latest')

    def test_upstream_attribution_and_copyright_stay_intact(self):
        self.assertIn('Copyright (c) 2026 Avenox', text('LICENSE'))
        for relative in ('README.md', 'beyin.md'):
            with self.subTest(relative=relative):
                body = text(relative)
                self.assertIn('avenoxai/avenoxbeyin', body)
                self.assertIn('MIT', body)


class VersionSchemeGuardTest(unittest.TestCase):
    def test_version_uses_the_fork_scheme_and_has_release_notes(self):
        value = text('VERSION').strip()
        major, minor, patch_ = releases.version(value)
        self.assertGreaterEqual(patch_, 100, 'fork versions are <upstream MAJOR.MINOR>.1xx')
        self.assertEqual(updater.version(value), (major, minor, patch_))
        self.assertTrue((ROOT / 'docs/v3/releases' / (value + '.md')).is_file())

    def test_fork_version_sorts_above_its_upstream_base(self):
        self.assertGreater(releases.version('3.15.100'), releases.version('3.15.0'))
        self.assertGreater(releases.version('3.15.101'), releases.version('3.15.100'))
        self.assertGreater(releases.version('3.16.100'), releases.version('3.16.0'))


class ForkModulePackagingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_fork_module_names_fit_every_packaging_rule(self):
        installer_source = text('scripts/install_v3.py')
        builder_source = text('scripts/build_v3_release.py')
        # Both the builder and the installer pick runtime modules up by this glob.
        self.assertIn("glob('beyin_v3*.py')", builder_source)
        self.assertIn('glob("beyin_v3*.py")', installer_source)
        self.assertIn("glob('beyin_v3*.py')", installer_source)  # package_defaults unlisted-module check
        for name in FORK_MODULES:
            with self.subTest(name=name):
                self.assertTrue(fnmatch.fnmatchcase(name, 'beyin_v3*.py'))
                self.assertTrue(updater.allowed('template/.claude/scripts/' + name))

    def test_present_fork_modules_are_in_the_built_package_and_install_plan(self):
        builder = load('beyin_hb_builder', ROOT / 'scripts/build_v3_release.py')
        package = self.root / 'beyin-v3-3.15.100.zip'
        builder.build(package, '3.15.100')
        with zipfile.ZipFile(package) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read('manifest.json'))
        updater.validate_package(package)
        present = [name for name in FORK_MODULES if (SCRIPTS / name).is_file()]
        for name in present:
            with self.subTest(name=name):
                self.assertIn('template/.claude/scripts/' + name, names)
                self.assertIn('template/.claude/scripts/' + name, manifest['files'])
        for path in SCRIPTS.glob('beyin_v3*.py'):
            self.assertIn('template/.claude/scripts/' + path.name, names)
        vault = self.root / 'vault'; vault.mkdir()
        env = isolated_env(self.root / 'home')
        result = run_python(ROOT / 'scripts/install_v3.py', ['--vault', vault, '--state', self.root / 'state', '--plan'], ROOT, env)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
        planned = set(json.loads(result.stdout)['write'])
        for name in present:
            with self.subTest(plan=name):
                self.assertIn('.claude/scripts/' + name, planned)
        for path in SCRIPTS.glob('beyin_v3*.py'):
            self.assertIn('.claude/scripts/' + path.name, planned)


if __name__ == '__main__':
    unittest.main()
