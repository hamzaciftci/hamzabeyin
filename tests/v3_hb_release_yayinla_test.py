"""HamzaBeyin scripts/hb_release_yayinla.py: the draft is signed and published only when it is safe.

`gh` and the network are mocked; nothing is published.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
import beyin_v3_imza as imza  # noqa: E402

spec = importlib.util.spec_from_file_location('hb_release_yayinla', ROOT / 'scripts/hb_release_yayinla.py')
yayin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(yayin)

VERSION = '3.15.199'
NAME = 'beyin-v3-' + VERSION + '.zip'
HEAD = 'c0ffee' * 6 + 'c0ff'


def zip_bytes(files):
    import io, zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in files:
            archive.writestr(name, data)
    return buffer.getvalue()


DATA = zip_bytes([('manifest.json', b'{}'), ('scripts/install_v3.py', b'# kurgu')])
SEED = bytes(range(32))


class FakeGh:
    def __init__(self, draft=True, assets=(NAME, NAME + '.sha256'), checksum=None):
        self.draft, self.assets, self.calls, self.target = draft, list(assets), [], HEAD
        self.checksum = checksum or (hashlib.sha256(DATA).hexdigest() + '  ' + NAME + '\n')

    def __call__(self, *args, capture=True):
        self.calls.append(args)
        if args[:2] == ('release', 'view'):
            return json.dumps({'isDraft': self.draft, 'assets': [{'name': n} for n in self.assets],
                               'tagName': 'v' + VERSION, 'targetCommitish': self.target, 'url': 'x'})
        if args[:2] == ('release', 'download'):
            folder = Path(args[args.index('--dir') + 1])
            (folder / NAME).write_bytes(DATA)
            (folder / (NAME + '.sha256')).write_text(self.checksum, encoding='ascii')
            return ''
        if args[:2] == ('release', 'upload'):
            self.uploaded = Path(args[3]).read_text(encoding='ascii')  # gh release upload <tag> <file>
            return ''
        if args[:2] == ('release', 'edit'):
            return ''
        raise AssertionError(args)


class YayinlaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name)
        seed = home / '.hamzabeyin' / 'release-imza' / 'ed25519.seed'
        seed.parent.mkdir(parents=True)
        seed.write_text(SEED.hex() + '\n', encoding='ascii')
        for patcher in (patch.object(Path, 'home', return_value=home),
                        patch.object(imza, 'RELEASE_KEYS', (imza.public_key(SEED).hex(),)),
                        patch.object(yayin, 'local_head', return_value=(HEAD, True)),
                        patch.object(yayin, 'rebuild', return_value=DATA)):
            patcher.start(); self.addCleanup(patcher.stop)

    def test_plan_lists_every_blocker(self):
        cases = {
            'taslak degil': FakeGh(draft=False),
            'eksik varlik': FakeGh(assets=(NAME,)),
            'zaten yuklu': FakeGh(assets=(NAME, NAME + '.sha256', NAME + '.sig')),
        }
        for needle, fake in cases.items():
            with self.subTest(needle), patch.object(yayin, 'gh', fake):
                report = yayin.plan(VERSION)
                self.assertEqual(report['status'], 'engel')
                self.assertTrue(any(needle in e for e in report['engeller']), report)
        with patch.object(yayin, 'gh', FakeGh()), patch.object(imza, 'RELEASE_KEYS', ('00' * 32,)):
            self.assertTrue(any('RELEASE_KEYS' in e for e in yayin.plan(VERSION)['engeller']))
        other = FakeGh(); other.target = 'f' * 40  # drafted from another commit
        with patch.object(yayin, 'gh', other):
            self.assertTrue(any('commit' in e for e in yayin.plan(VERSION)['engeller']))
        with patch.object(yayin, 'gh', FakeGh()), patch.object(yayin, 'local_head', return_value=(HEAD, False)):
            self.assertTrue(any('commit edilmemis' in e for e in yayin.plan(VERSION)['engeller']))
        with patch.object(yayin, 'gh', FakeGh()):
            self.assertEqual(yayin.plan(VERSION)['status'], 'plan')

    def test_publish_signs_the_exact_ci_bytes_then_verifies_through_the_updater(self):
        fake = FakeGh()
        with patch.object(yayin, 'gh', fake), \
                patch.object(yayin, 'verify_published', return_value={'guncelleyici': 'gecti'}) as verify:
            report = yayin.publish(VERSION)
        self.assertEqual(report['status'], 'yayinlandi')
        imza.verify_release(NAME, DATA, fake.uploaded.encode('ascii'))
        order = [c[1] for c in fake.calls if c[0] == 'release']
        self.assertEqual(order[-3:], ['download', 'upload', 'edit'])
        edit = [c for c in fake.calls if c[:2] == ('release', 'edit')][0]
        self.assertIn('--draft=false', edit)
        verify.assert_called_once_with(VERSION, DATA)

    def test_draft_contents_must_match_a_local_rebuild(self):
        fake = FakeGh()
        tampered = zip_bytes([('manifest.json', b'{}'), ('scripts/install_v3.py', b'# kotu')])
        with patch.object(yayin, 'gh', fake), patch.object(yayin, 'rebuild', return_value=tampered),                 self.assertRaisesRegex(yayin.YayinHatasi, 'yerelde derlenen'):
            yayin.publish(VERSION)
        self.assertFalse(any(c[:2] in (('release', 'upload'), ('release', 'edit')) for c in fake.calls))
        # Same contents with different ZIP timestamps are accepted.
        self.assertTrue(yayin.same_contents(DATA, zip_bytes([('manifest.json', b'{}'), ('scripts/install_v3.py', b'# kurgu')])))

    def test_checksum_mismatch_stops_before_anything_is_uploaded(self):
        fake = FakeGh(checksum='0' * 64 + '  ' + NAME + '\n')
        with patch.object(yayin, 'gh', fake), self.assertRaises(yayin.YayinHatasi):
            yayin.publish(VERSION)
        self.assertFalse(any(c[:2] in (('release', 'upload'), ('release', 'edit')) for c in fake.calls))


if __name__ == '__main__':
    unittest.main()
