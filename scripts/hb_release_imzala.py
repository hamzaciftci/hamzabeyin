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


def _owner_only(path: Path) -> None:
    if sys.platform == 'win32':
        # Grant by SID: a bare user name resolves to the computer account when both are equal.
        system = os.environ.get('SYSTEMROOT', r'C:\Windows')
        who = subprocess.run([os.path.join(system, 'System32', 'whoami.exe'), '/user', '/fo', 'csv', '/nh'],
                             capture_output=True, text=True, check=False)
        sid = who.stdout.strip().split(',')[-1].strip('"') if who.returncode == 0 else ''
        if sid.startswith('S-1-'):
            subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r', '*' + sid + ':F'],
                           capture_output=True, check=False)
        path.read_bytes()  # still readable by its owner, or fail loudly now rather than at release time
    else:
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
        seed_path.parent.mkdir(parents=True, exist_ok=True)
        seed = os.urandom(32)
        with open(seed_path, 'x', encoding='ascii') as handle:
            handle.write(seed.hex() + '\n')
        _owner_only(seed_path)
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
