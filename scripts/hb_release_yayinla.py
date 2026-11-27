#!/usr/bin/env python3
"""HamzaBeyin: sign and publish the draft release that CI built and verified (maintainer machine).

Flow (security HB-02, KARARLAR T-22):
  1. CI: `gh workflow run release.yml -f publish=true` builds the package, runs the full test matrix
     and the upgrade/rollback checks, and creates release v<VERSION> as a DRAFT with the ZIP and .sha256.
  2. Here: python scripts/hb_release_yayinla.py            # plan: what will be signed and published
           python scripts/hb_release_yayinla.py --uygula   # sign, upload .sig, publish, verify
     The script downloads the draft's exact bytes, checks them against the .sha256 CI wrote, signs them
     with the local key (~/.hamzabeyin/release-imza/ed25519.seed), refuses if that key is not one of
     the keys embedded in beyin_v3_imza.RELEASE_KEYS, uploads <zip>.sig, publishes the release as
     latest, and finally downloads it again through the real updater path (beyin_v3_update._download:
     size, digest, .sha256 and signature) from the public API.
Requires an authenticated `gh` CLI. Nothing is overwritten: an existing .sig or a non-draft release stops it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'template' / '.claude' / 'scripts'))
sys.path.insert(0, str(ROOT / 'scripts'))
import beyin_v3_imza as imza  # noqa: E402
import beyin_v3_releases as releases  # noqa: E402


class YayinHatasi(RuntimeError):
    pass


def gh(*args, capture=True):
    result = subprocess.run(['gh', *args], capture_output=capture, text=True, encoding='utf-8')
    if result.returncode != 0:
        raise YayinHatasi('gh ' + ' '.join(args[:3]) + ': ' + (result.stderr or result.stdout or '').strip()[-400:])
    return result.stdout


def release_view(tag):
    data = json.loads(gh('release', 'view', tag, '--repo', releases.RELEASE_REPO, '--json',
                         'isDraft,assets,tagName,targetCommitish,url'))
    return data


def local_head():
    """(HEAD sha, clean tracked tree) of this checkout."""
    head = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], capture_output=True, text=True)
    dirty = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain', '--untracked-files=no'],
                           capture_output=True, text=True)
    if head.returncode != 0 or dirty.returncode != 0:
        raise YayinHatasi('git durumu okunamadi')
    return head.stdout.strip(), not dirty.stdout.strip()


def rebuild(version, folder):
    """The package built here from this checkout (scripts/build_v3_release.py)."""
    spec_path = ROOT / 'scripts' / 'build_v3_release.py'
    import importlib.util
    spec = importlib.util.spec_from_file_location('hb_build_v3_release', spec_path)
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    output = Path(folder) / ('yerel-beyin-v3-' + version + '.zip')
    builder.build(output, version)
    return output.read_bytes()


def same_contents(first: bytes, second: bytes) -> bool:
    """Same member names, order and bytes (ZIP timestamps differ between builds; contents must not)."""
    import io
    with zipfile.ZipFile(io.BytesIO(first)) as a, zipfile.ZipFile(io.BytesIO(second)) as b:
        if a.namelist() != b.namelist() or a.comment or b.comment:
            return False
        return all(a.read(name) == b.read(name) for name in a.namelist())


def plan(version):
    tag = 'v' + version
    name = 'beyin-v3-' + version + '.zip'
    info = release_view(tag)
    assets = {a['name'] for a in info.get('assets', [])}
    problems = []
    if not info.get('isDraft'):
        problems.append('release taslak degil (zaten yayinlanmis olabilir)')
    for needed in (name, name + '.sha256'):
        if needed not in assets:
            problems.append('eksik varlik: ' + needed)
    if name + '.sig' in assets:
        problems.append('imza zaten yuklu; ustune yazilmaz')
    # O-2: sign only bytes built from the commit checked out here, from a clean tree.
    head, clean = local_head()
    target = info.get('targetCommitish') or ''
    if target != head:
        problems.append('taslak ' + (target[:12] or '?') + ' commitinden, yerel HEAD ' + head[:12] +
                        ': imzalamadan once ayni commite gec')
    if not clean:
        problems.append('yerel depoda commit edilmemis degisiklik var')
    seed_file = Path.home() / '.hamzabeyin' / 'release-imza' / 'ed25519.seed'
    key_ok = False
    if seed_file.is_file():
        public = imza.public_key(bytes.fromhex(seed_file.read_text(encoding='ascii').strip())).hex()
        key_ok = public in imza.RELEASE_KEYS
        if not key_ok:
            problems.append('yerel anahtar gomulu RELEASE_KEYS icinde degil')
    else:
        problems.append('imza anahtari yok: ' + str(seed_file))
    return {'status': 'plan' if not problems else 'engel', 'surum': version, 'etiket': tag, 'paket': name,
            'taslak': bool(info.get('isDraft')), 'varliklar': sorted(assets), 'anahtar_gomulu': key_ok,
            'engeller': problems}


def publish(version):
    report = plan(version)
    if report['engeller']:
        raise YayinHatasi('; '.join(report['engeller']))
    tag, name = report['etiket'], report['paket']
    seed = bytes.fromhex((Path.home() / '.hamzabeyin' / 'release-imza' / 'ed25519.seed').read_text(encoding='ascii').strip())
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        gh('release', 'download', tag, '--repo', releases.RELEASE_REPO, '--pattern', name, '--pattern', name + '.sha256',
           '--dir', str(folder))
        data = (folder / name).read_bytes()
        line = (folder / (name + '.sha256')).read_text(encoding='ascii').strip()
        match = re.fullmatch(r'([a-f0-9]{64})  ' + re.escape(name), line)
        if not match or match.group(1) != hashlib.sha256(data).hexdigest():
            raise YayinHatasi('taslaktaki paket CI .sha256 dosyasiyla eslesmiyor')
        if not same_contents(data, rebuild(version, folder)):
            raise YayinHatasi('taslaktaki paketin icerigi bu committen yerelde derlenen paketle ayni degil')
        report['yerel_derleme'] = 'ayni icerik'
        signature = imza.sign_release(seed, name, data)
        imza.verify_release(name, data, signature.encode('ascii'))  # embedded keys, exactly as installs check
        sig_path = folder / (name + '.sig')
        sig_path.write_text(signature, encoding='ascii', newline='\n')
        gh('release', 'upload', tag, str(sig_path), '--repo', releases.RELEASE_REPO)
        gh('release', 'edit', tag, '--repo', releases.RELEASE_REPO, '--draft=false', '--latest')
        report['sha256'] = match.group(1)
        report['anahtar_id'] = signature.split()[1]
        report['dogrulama'] = verify_published(version, data)
    report['status'] = 'yayinlandi'
    return report


def verify_published(version, expected, attempts=6):
    """The real updater path against the public API: digest, .sha256 and signature."""
    import beyin_v3_update as updater
    last = None
    for attempt in range(attempts):
        try:
            metadata, _ = releases.fetch_metadata()
            if metadata and metadata['version'] == version:
                with tempfile.TemporaryDirectory() as folder:
                    path, got = updater._download(folder)
                    if Path(path).read_bytes() != expected or got != version:
                        raise YayinHatasi('yayinlanan paket taslakla ayni degil')
                return {'guncelleyici': 'gecti', 'imza_url': metadata.get('signature_url')}
            last = 'latest henuz ' + str(metadata and metadata.get('version'))
        except (releases.ReleaseError, ValueError) as exc:
            last = str(exc)
        time.sleep(5 * (attempt + 1))
    raise YayinHatasi('yayinlanan surum guncelleyiciyle dogrulanamadi: ' + str(last))


def main(argv=None):
    parser = argparse.ArgumentParser(description='HamzaBeyin imzali release yayini')
    parser.add_argument('--surum', default=(ROOT / 'VERSION').read_text(encoding='utf-8').strip())
    parser.add_argument('--uygula', action='store_true')
    args = parser.parse_args(argv)
    try:
        report = publish(args.surum) if args.uygula else plan(args.surum)
    except (YayinHatasi, imza.ImzaHatasi, OSError, ValueError) as exc:
        print(json.dumps({'error': type(exc).__name__, 'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['status'] in ('plan', 'yayinlandi') else 1


if __name__ == '__main__':
    sys.exit(main())
