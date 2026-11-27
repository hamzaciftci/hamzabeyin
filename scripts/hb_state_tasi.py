#!/usr/bin/env python3
"""HamzaBeyin: move a vault's runtime state (SQLite index, hook queue, install record) to a new folder.

Why: an install started from an MSIX-packaged app (Claude Desktop) lands its state under
%LOCALAPPDATA%\\Packages\\<app>\\LocalCache, which the app deletes on reset and which other
processes reach only through the absolute path. `hb cihaz kontrol` warns about it.

What it does, in order (nothing is deleted; the old folder stays as a fallback):
  1. reads the current state from <vault>/.beyin-runtime.json;
  2. copies the state folder to the target (memory.sqlite3 through the SQLite backup API, then
     PRAGMA integrity_check on the copy);
  3. runs scripts/install_v3.py --vault <vault> --state <target>, which rewrites the runtime pin and
     the vault's hook commands for the new path;
  4. reinstalls the Claude/Codex global bridges that pointed at the old state (same project roots).

Usage:
  python scripts/hb_state_tasi.py --vault <vault>              # plan only
  python scripts/hb_state_tasi.py --vault <vault> --uygula     # do it
Options: --hedef DIR (default %USERPROFILE%\\.hamzabeyin\\state\\<key>, macOS
~/Library/Application Support/hamzabeyin/state/<key>), --version (default VERSION file),
--home DIR (home folder holding .claude/.codex; tests).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SQLITE = ('memory.sqlite3', 'memory.sqlite3-wal', 'memory.sqlite3-shm', 'memory.sqlite3-journal')
SYNC_MARKERS = ('onedrive', 'dropbox', 'google drive', 'googledrive', 'icloud', 'mobile documents', 'box sync')
BRIDGES = {'claude': ('.claude', 'settings.json'), 'codex': ('.codex', 'hooks.json')}


class TasimaHatasi(ValueError):
    pass


def default_target(vault: Path, home: Path) -> Path:
    key = hashlib.sha256(str(Path(vault).resolve()).encode()).hexdigest()[:16]
    if sys.platform == 'darwin':
        return home / 'Library' / 'Application Support' / 'hamzabeyin' / 'state' / key
    if sys.platform == 'win32':
        return home / '.hamzabeyin' / 'state' / key
    base = Path(os.environ.get('XDG_STATE_HOME', str(home / '.local' / 'state')))
    return base / 'hamzabeyin' / 'state' / key


def _key(path) -> str:
    """Comparable form of a path: symlinks resolved (macOS /var -> /private/var), case folded on Windows."""
    return os.path.normcase(os.path.realpath(os.path.abspath(str(path))))


def pinned_state(vault: Path) -> Path:
    pin = vault / '.beyin-runtime.json'
    try:
        data = json.loads(pin.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as exc:
        raise TasimaHatasi('.beyin-runtime.json okunamadi: ' + str(exc)) from None
    value = data.get('state') if isinstance(data, dict) else None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise TasimaHatasi('.beyin-runtime.json gecerli bir state yolu icermiyor')
    state = Path(value)
    if not (state / 'memory.sqlite3').is_file():
        raise TasimaHatasi('mevcut state klasorunde memory.sqlite3 yok: ' + str(state))
    return state


def check_target(vault: Path, old: Path, target: Path) -> None:
    target_abs = Path(os.path.abspath(target))
    if not target_abs.is_absolute():
        raise TasimaHatasi('hedef mutlak bir yol olmali')
    for name, other in (('vault', vault), ('mevcut state', old)):
        other_abs = Path(os.path.abspath(other))
        if target_abs == other_abs or other_abs in target_abs.parents or target_abs in other_abs.parents:
            raise TasimaHatasi('hedef ' + name + ' ile ic ice olamaz: ' + str(target_abs))
    lowered = str(target_abs).casefold()
    if any(marker in lowered for marker in SYNC_MARKERS):
        raise TasimaHatasi('hedef bir senkron klasorunde olamaz (SQLite bozulur): ' + str(target_abs))
    if '\\packages\\' in lowered and '\\localcache\\' in lowered:
        raise TasimaHatasi('hedef yine MSIX sanallastirilmis bir klasor: ' + str(target_abs))
    if target_abs.exists() and any(target_abs.iterdir()):
        raise TasimaHatasi('hedef klasor bos degil: ' + str(target_abs))


def copy_state(old: Path, target: Path) -> dict:
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for item in old.rglob('*'):
        relative = item.relative_to(old)
        if relative.parts and relative.parts[0] in SQLITE:
            continue
        if item.is_symlink():
            continue
        destination = target / relative
        if item.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, destination)
            copied += 1
    source = sqlite3.connect(str(old / 'memory.sqlite3'), timeout=30)
    try:
        copy = sqlite3.connect(str(target / 'memory.sqlite3'))
        try:
            source.backup(copy)
            check = copy.execute('PRAGMA integrity_check').fetchone()[0]
        finally:
            copy.close()
    finally:
        source.close()
    if check != 'ok':
        raise TasimaHatasi('kopyalanan indeks butunluk denetiminden gecmedi: ' + str(check))
    return {'dosya': copied + 1, 'sqlite_butunluk': check}


def run_installer(vault: Path, target: Path, version: str) -> dict:
    command = [sys.executable, str(ROOT / 'scripts' / 'install_v3.py'), '--vault', str(vault),
               '--state', str(target), '--version', version]
    result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', cwd=str(ROOT))
    lines = [line for line in (result.stdout or '').splitlines() if line.strip().startswith('{')]
    try:
        report = json.loads(lines[-1]) if lines else {}
    except ValueError:
        report = {}
    if result.returncode != 0 or report.get('status') != 'installed':
        raise TasimaHatasi('kurulum basarisiz: ' + ((result.stderr or result.stdout or '').strip()[-600:]))
    return report


def bridge_commands(settings_file: Path) -> list[str]:
    """Decoded bridge command lines found in a Claude settings.json or Codex hooks.json."""
    try:
        data = json.loads(settings_file.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return []
    found = []

    def walk(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                if key == 'command' and isinstance(inner, str):
                    found.append(decode_command(inner))
                else:
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)
    walk(data)
    return [command for command in found if 'beyin_v3_bridge.py' in command]


def decode_command(command: str) -> str:
    match = re.search(r'-EncodedCommand\s+([A-Za-z0-9+/=]+)', command)
    if match:
        try:
            return base64.b64decode(match.group(1)).decode('utf-16-le')
        except (ValueError, UnicodeError):
            return command
    return command


def _arguments(command: str, flag: str) -> list[str]:
    # Both encodings the bridge writes: PowerShell '...' quoting ('' escapes) and POSIX/argv quoting.
    values = []
    for match in re.finditer(r"""['"]?""" + re.escape(flag) + r"""['"]?\s+(?:'((?:[^']|'')*)'|"([^"]*)"|(\S+))""", command):
        value = match.group(1)
        values.append(value.replace("''", "'") if value is not None else (match.group(2) or match.group(3)))
    return values


def bridge_plan(home: Path, old: Path) -> list[dict]:
    plans = []
    old_key = _key(old)
    for harness, (folder, name) in BRIDGES.items():
        commands = bridge_commands(home / folder / name)
        if not commands:
            continue
        states = {_key(s) for c in commands for s in _arguments(c, '--state')}
        if states != {old_key}:
            plans.append({'harness': harness, 'eylem': 'atlandi', 'neden': 'baska bir state ya da vault kopruye sahip'})
            continue
        roots = list(dict.fromkeys(r for c in commands for r in _arguments(c, '--project-root')))
        chars = (_arguments(commands[0], '--context-chars') or ['1500'])[0]
        plans.append({'harness': harness, 'eylem': 'yeniden-kur', 'kokler': roots, 'context_chars': chars})
    return plans


def reinstall_bridge(vault: Path, plan: dict, home: Path) -> dict:
    command = [sys.executable, str(vault / 'beyin.py'), 'bridge', '--harness', plan['harness'], '--install',
               '--replace', '--context-chars', str(plan['context_chars'])]
    for root in plan['kokler']:
        command += ['--project-root', root]
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', cwd=str(vault), env=env)
    if result.returncode != 0:
        return {'harness': plan['harness'], 'status': 'hata', 'mesaj': (result.stderr or result.stdout).strip()[-400:]}
    return {'harness': plan['harness'], 'status': 'kuruldu'}


def source_check(vault: Path, version: str | None, kaynaktan: bool) -> tuple[str, list[str]]:
    """O-1: the move reinstalls from this source checkout. It must be the code the vault already runs:
    same VERSION as the vault's .beyin-version and a clean git tree. --kaynaktan-kur overrides it
    on purpose (developer use); the report then says so."""
    try:
        installed = (vault / '.beyin-version').read_text(encoding='utf-8').strip()
    except OSError:
        installed = None
    source = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
    problems = []
    if installed != source:
        problems.append('kaynak depo surumu (' + source + ') kurulu surumle (' + str(installed) + ') ayni degil')
    if (ROOT / '.git').exists():  # a source extracted from a release package has no git metadata
        git = shutil.which('git')
        dirty = subprocess.run([git, '-C', str(ROOT), 'status', '--porcelain', '--untracked-files=no'],
                               capture_output=True, text=True, encoding='utf-8') if git else None
        if dirty is None:
            problems.append('git bulunamadi; kaynak deponun temiz oldugu dogrulanamadi')
        elif dirty.returncode != 0 or dirty.stdout.strip():
            problems.append('kaynak depoda commit edilmemis degisiklik var')
    if problems and not kaynaktan:
        raise TasimaHatasi('; '.join(problems) + '. Tasimayi kurulu surumun etiketinden (git checkout v' +
                           str(installed) + ') calistir ya da bilerek --kaynaktan-kur ver.')
    return (version or (source if kaynaktan else installed)), problems


def _real(path: Path) -> Path:
    """realpath of the deepest existing ancestor + the rest: a junction/symlink into a sync folder is seen."""
    path = Path(os.path.abspath(path))
    rest = []
    while not path.exists() and path.parent != path:
        rest.append(path.name)
        path = path.parent
    real = Path(os.path.realpath(path))
    for name in reversed(rest):
        real = real / name
    return real


def tasi(vault: Path, target: Path | None = None, version: str | None = None, home: Path | None = None,
         apply: bool = False, kaynaktan: bool = False) -> dict:
    vault = Path(vault).resolve()
    home = Path(home) if home else Path.home()
    old = pinned_state(vault)
    target = Path(target) if target else default_target(vault, home)
    check_target(vault, old, target)
    check_target(vault, old, _real(target))
    version, notes = source_check(vault, version, kaynaktan)
    report = {'status': 'plan', 'vault': str(vault), 'eski_state': str(old), 'yeni_state': str(target),
              'surum': version, 'kopruler': bridge_plan(home, old)}
    if notes:
        report['kaynak_uyarisi'] = notes
    if not apply:
        return report
    created = not target.exists()
    sys.path.insert(0, str(ROOT / 'template' / '.claude' / 'scripts'))
    import beyin_v3_update  # the runtime's own writer lock: hooks and workers wait while the copy is taken
    try:
        with beyin_v3_update.locked(vault, old):
            report['kopya'] = copy_state(old, target)
    except ValueError as exc:
        if created:
            shutil.rmtree(target, ignore_errors=True)
        raise TasimaHatasi('state su anda kullanimda; birkac saniye sonra yeniden dene (' + str(exc) + ')') from None
    try:
        report['kurulum'] = {'status': run_installer(vault, target, version).get('status')}
    except TasimaHatasi:
        if created and _key(pinned_state(vault)) == _key(old):
            shutil.rmtree(target, ignore_errors=True)  # nothing points at the copy yet: retry starts clean
        raise
    if _key(pinned_state(vault)) != _key(target):
        raise TasimaHatasi('kurulumdan sonra runtime pini yeni state yolunu gostermiyor')
    report['kopruler'] = [reinstall_bridge(vault, plan, home) if plan['eylem'] == 'yeniden-kur' else plan
                          for plan in report['kopruler']]
    failed = [b['harness'] for b in report['kopruler'] if b.get('status') == 'hata']
    report['status'] = 'kismen' if failed else 'tasindi'
    report['not'] = ('Eski state klasoru silinmedi (geri donus icin). Birkac gun sorunsuz calistiktan sonra '
                     'elle silinebilir: ' + str(old) + '. Acik Claude/Codex oturumlari hook komutlarini acilista '
                     'okur: yeni state icin onlari yeniden baslat.')
    if failed:
        report['not'] += (' Kopru kurulamadi: ' + ', '.join(failed) + '. Elle: python <vault>/beyin.py bridge '
                          '--harness <ad> --install --replace --project-root <kok>.')
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='HamzaBeyin runtime state tasima')
    parser.add_argument('--vault', type=Path, required=True)
    parser.add_argument('--hedef', type=Path)
    parser.add_argument('--version')
    parser.add_argument('--home', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--uygula', action='store_true', help='planı uygula (varsayılan yalnız plan)')
    parser.add_argument('--kaynaktan-kur', action='store_true',
                        help='kaynak depo kurulu sürümden farklı ya da kirliyse de ondan kur (geliştirici)')
    args = parser.parse_args(argv)
    try:
        report = tasi(args.vault, args.hedef, args.version, args.home, args.uygula, args.kaynaktan_kur)
    except (TasimaHatasi, OSError, sqlite3.Error) as exc:
        print(json.dumps({'error': type(exc).__name__, 'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['status'] in ('plan', 'tasindi') else 1


if __name__ == '__main__':
    sys.exit(main())
