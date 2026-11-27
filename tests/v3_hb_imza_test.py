"""HamzaBeyin HB-02: Ed25519 release signatures (beyin_v3_imza) and the updater's signature gate."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'template/.claude/scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import beyin_v3_imza as imza  # noqa: E402
import beyin_v3_releases as releases  # noqa: E402
import beyin_v3_update as updater  # noqa: E402

# RFC 8032 section 7.1, tests 1-3: (secret, public, message, signature).
RFC8032 = (
    ('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60',
     'd75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a', '',
     'e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b'),
    ('4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb',
     '3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c', '72',
     '92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00'),
    ('c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7',
     'fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025', 'af82',
     '6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a'),
)
SEED = bytes(range(32))
NAME = 'beyin-v3-3.15.101.zip'
DATA = b'synthetic signed ZIP'


class Ed25519Test(unittest.TestCase):
    def test_rfc8032_vectors(self):
        for secret, public, message, signature in RFC8032:
            with self.subTest(public=public[:8]):
                seed, msg = bytes.fromhex(secret), bytes.fromhex(message)
                self.assertEqual(imza.public_key(seed).hex(), public)
                self.assertEqual(imza.sign(seed, msg).hex(), signature)
                self.assertTrue(imza.verify(bytes.fromhex(public), msg, bytes.fromhex(signature)))
                self.assertFalse(imza.verify(bytes.fromhex(public), msg + b'x', bytes.fromhex(signature)))
                bad = bytearray.fromhex(signature); bad[0] ^= 1
                self.assertFalse(imza.verify(bytes.fromhex(public), msg, bytes(bad)))

    def test_malformed_inputs_are_rejected_not_crashing(self):
        public = imza.public_key(SEED)
        good = imza.sign(SEED, b'm')
        self.assertFalse(imza.verify(public[:31], b'm', good))
        self.assertFalse(imza.verify(public, b'm', good[:63]))
        too_big_s = good[:32] + (2 ** 255 - 1).to_bytes(32, 'little')
        self.assertFalse(imza.verify(public, b'm', too_big_s))
        self.assertFalse(imza.verify(b'\xff' * 32, b'm', good))

    def test_embedded_release_key_is_a_valid_point(self):
        self.assertTrue(imza.RELEASE_KEYS)
        for value in imza.RELEASE_KEYS:
            self.assertRegex(value, r'^[0-9a-f]{64}$')
            self.assertIsNotNone(imza._decompress(bytes.fromhex(value)))


class ReleaseSignatureTest(unittest.TestCase):
    keys = (imza.public_key(SEED).hex(),)

    def test_roundtrip_and_every_tamper_fails(self):
        text = imza.sign_release(SEED, NAME, DATA).encode()
        self.assertEqual(imza.verify_release(NAME, DATA, text, keys=self.keys), imza.key_id(imza.public_key(SEED)))
        cases = {
            'paket': (NAME, DATA + b'!', text),
            'ad': ('beyin-v3-3.15.102.zip', DATA, text),
            'anahtar': (NAME, DATA, imza.sign_release(bytes(32), NAME, DATA).encode()),
            'bicim': (NAME, DATA, b'imza ' + text),
            'uzun': (NAME, DATA, text + b' ' * 2000),
            'ikili': (NAME, DATA, b'\xff\xfe'),
        }
        for label, (name, data, signature) in cases.items():
            with self.subTest(label):
                with self.assertRaises(imza.ImzaHatasi):
                    imza.verify_release(name, data, signature, keys=self.keys)

    def test_no_trusted_key_means_no_install(self):
        text = imza.sign_release(SEED, NAME, DATA).encode()
        with self.assertRaises(imza.ImzaHatasi):
            imza.verify_release(NAME, DATA, text, keys=('not-a-key',))
        with self.assertRaises(imza.ImzaHatasi):  # the real embedded key never trusts the test key
            imza.verify_release(NAME, DATA, text)


def release(sig=True, sig_url=None):
    url = releases.WEB + 'download/v3.15.101/' + NAME
    assets = [{'id': 1, 'name': NAME, 'state': 'uploaded', 'browser_download_url': url, 'size': len(DATA),
               'digest': 'sha256:' + hashlib.sha256(DATA).hexdigest()}]
    if sig:
        assets.append({'id': 2, 'name': NAME + '.sig', 'state': 'uploaded',
                       'browser_download_url': sig_url or url + '.sig', 'size': 120})
    return {'id': 9, 'tag_name': 'v3.15.101', 'draft': False, 'prerelease': False,
            'published_at': '2026-11-27T03:00:00Z', 'assets': assets}


class UpdaterGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        keys = patch.object(imza, 'RELEASE_KEYS', (imza.public_key(SEED).hex(),))
        keys.start(); self.addCleanup(keys.stop)

    def download(self, metadata, *responses):
        with patch.object(releases, 'fetch_metadata', return_value=(metadata, None)), \
                patch.object(releases, 'request_bytes', side_effect=list(responses)):
            return updater._download(self.tmp.name)

    def test_signed_package_downloads(self):
        metadata = releases.release_metadata(release())
        self.assertEqual(metadata['signature_url'], releases.WEB + 'download/v3.15.101/' + NAME + '.sig')
        path, version = self.download(metadata, (DATA, {}), (imza.sign_release(SEED, NAME, DATA).encode(), {}))
        self.assertEqual((Path(path).read_bytes(), version), (DATA, '3.15.101'))

    def test_unsigned_or_badly_signed_package_is_refused_before_it_is_written(self):
        unsigned = releases.release_metadata(release(sig=False))
        with self.assertRaisesRegex(ValueError, 'not signed'):
            self.download(unsigned, (DATA, {}))
        signed = releases.release_metadata(release())
        foreign = imza.sign_release(bytes(32), NAME, DATA).encode()
        with self.assertRaisesRegex(ValueError, 'signature invalid'):
            self.download(signed, (DATA, {}), (foreign, {}))
        self.assertFalse((Path(self.tmp.name) / NAME).exists())

    def test_signature_asset_must_come_from_the_release_itself(self):
        with self.assertRaises(releases.ReleaseError):
            releases.release_metadata(release(sig_url='https://github.com/someone/else/releases/download/v3.15.101/x.sig'))


class SigningToolTest(unittest.TestCase):
    def test_cli_creates_key_signs_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed, package = Path(tmp) / 'k' / 'seed', Path(tmp) / NAME
            package.write_bytes(DATA)
            tool = [sys.executable, str(ROOT / 'scripts/hb_release_imzala.py')]
            out = json.loads(subprocess.run(tool + ['anahtar-olustur', '--anahtar', str(seed)], capture_output=True,
                                            text=True, check=True).stdout)
            self.assertRegex(out['acik_anahtar'], r'^[0-9a-f]{64}$')
            again = subprocess.run(tool + ['anahtar-olustur', '--anahtar', str(seed)], capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            subprocess.run(tool + ['imzala', str(package), '--anahtar', str(seed)], capture_output=True, check=True)
            signature = (Path(tmp) / (NAME + '.sig')).read_bytes()
            self.assertEqual(imza.verify_release(NAME, DATA, signature, keys=(out['acik_anahtar'],)), out['anahtar_id'])
            # dogrula checks against the embedded release keys: a throwaway key is not trusted.
            check = subprocess.run(tool + ['dogrula', str(package)], capture_output=True, text=True)
            self.assertEqual(check.returncode, 1)


if __name__ == '__main__':
    unittest.main()
