#!/usr/bin/env python3
"""HamzaBeyin release signing (maintainer machine only).

  python scripts/hb_release_imzala.py anahtar-olustur      # once: creates the private seed, prints the public key
  python scripts/hb_release_imzala.py acik-anahtar         # prints the public key of the existing seed
  python scripts/hb_release_imzala.py imzala dist/beyin-v3-X.Y.Z.zip   # writes <zip>.sig
  python scripts/hb_release_imzala.py dogrula dist/beyin-v3-X.Y.Z.zip  # checks <zip>.sig against RELEASE_KEYS

The seed lives in %USERPROFILE%\\.hamzabeyin\\release-imza\\ed25519.seed (macOS/Linux:
~/.hamzabeyin/release-imza/ed25519.seed), outside the repository, the vault and every sync folder.
Back it up somewhere private (a password manager). Losing it means the next release needs a new key,
and installs that only trust the old key must be updated from source once.
--anahtar FILE selects another seed file (tests).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'template' / '.claude' / 'scripts'))
import beyin_v3_imza as imza  # noqa: E402


def default_seed() -> Path:
    return Path.home() / '.hamzabeyin' / 'release-imza' / 'ed25519.seed'


def _current_sid() -> str:
    system = os.environ.get('SYSTEMROOT', r'C:\Windows')
    who = subprocess.run([os.path.join(system, 'System32', 'whoami.exe'), '/user', '/fo', 'csv', '/nh'],
                         capture_output=True, text=True, check=True)
    sid = who.stdout.strip().split(',')[-1].strip('"')
    if not sid.startswith('S-1-'):
        raise SystemExit('kullanici SID okunamadi; anahtar korunamadi')
    return sid


def _owner_only(path: Path) -> None:
    """Owner-only access, verified. Windows: inheritance removed and only the user's SID granted (by SID:
    a bare user name resolves to the computer account when both are equal), on the file and its folder;
    the file ACL is read back and must hold exactly one entry. POSIX: 0600 file, 0700 folder."""
    if sys.platform == 'win32':
        icacls = os.path.join(os.environ.get('SYSTEMROOT', r'C:\Windows'), 'System32', 'icacls.exe')
        sid = _current_sid()
        subprocess.run([icacls, str(path.parent), '/inheritance:r', '/grant:r', '*' + sid + ':(OI)(CI)F'],
                       capture_output=True, check=True)
        subprocess.run([icacls, str(path), '/inheritance:r', '/grant:r', '*' + sid + ':F'],
                       capture_output=True, check=True)
        listing = subprocess.run([icacls, str(path)], capture_output=True, text=True, check=True).stdout
        entries = [line for line in listing.splitlines()[:-1] if line.strip()]  # last line is the summary
        if len(entries) != 1:
            raise SystemExit('anahtar dosyasinin ACL listesi yalniz sahibine acik degil:\n' + listing)
        path.read_bytes()  # still readable by its owner, or fail loudly now rather than at release time
    else:
        os.chmod(path.parent, 0o700)
        os.chmod(path, 0o600)


def read_seed(path: Path) -> bytes:
    try:
        value = path.read_text(encoding='ascii').strip()
    except OSError:
        raise SystemExit('anahtar bulunamadi: ' + str(path) + ' (once: anahtar-olustur)') from None
    if len(value) != 64:
        raise SystemExit('anahtar dosyasi bozuk: ' + str(path))
    return bytes.fromhex(value)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='HamzaBeyin release imzasi')
    parser.add_argument('eylem', choices=('anahtar-olustur', 'acik-anahtar', 'imzala', 'dogrula'))
    parser.add_argument('paket', nargs='?', type=Path)
    parser.add_argument('--anahtar', type=Path, default=None)
    args = parser.parse_args(argv)
    seed_path = args.anahtar or default_seed()
    if args.eylem == 'anahtar-olustur':
        if seed_path.exists():
            raise SystemExit('anahtar zaten var, ustune yazilmaz: ' + str(seed_path))
        seed_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        seed = os.urandom(32)
        # O_EXCL + 0600: never overwritten and, on POSIX, never readable by others even briefly.
        descriptor = os.open(seed_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w', encoding='ascii') as handle:
            handle.write(seed.hex() + '\n')
        try:
            _owner_only(seed_path)
        except (subprocess.CalledProcessError, SystemExit):
            seed_path.unlink()  # an unprotected key is not kept
            raise
        public = imza.public_key(seed)
        print(json.dumps({'anahtar_dosyasi': str(seed_path), 'acik_anahtar': public.hex(),
                          'anahtar_id': imza.key_id(public),
                          'sonraki_adim': 'acik_anahtar degerini beyin_v3_imza.RELEASE_KEYS icine ekle'}, indent=2))
        return 0
    if args.eylem == 'acik-anahtar':
        public = imza.public_key(read_seed(seed_path))
        print(json.dumps({'acik_anahtar': public.hex(), 'anahtar_id': imza.key_id(public)}, indent=2))
        return 0
    if args.paket is None or not args.paket.is_file():
        raise SystemExit('paket dosyasi gerekli')
    data = args.paket.read_bytes()
    signature_path = args.paket.with_name(args.paket.name + '.sig')
    if args.eylem == 'imzala':
        text = imza.sign_release(read_seed(seed_path), args.paket.name, data)
        imza.verify_release(args.paket.name, data, text.encode('ascii'),
                            keys=(imza.public_key(read_seed(seed_path)).hex(),))
        signature_path.write_text(text, encoding='ascii', newline='\n')
        print(json.dumps({'imza': str(signature_path), 'anahtar_id': text.split()[1]}, indent=2))
        return 0
    try:
        kid = imza.verify_release(args.paket.name, data, signature_path.read_bytes())
    except (OSError, imza.ImzaHatasi) as exc:
        print(json.dumps({'status': 'gecersiz', 'neden': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({'status': 'gecerli', 'anahtar_id': kid}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
