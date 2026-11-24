#!/usr/bin/env python3
"""Install the HamzaBeyin leak guard as git pre-commit and pre-push hooks.

The hooks are POSIX ``sh`` scripts; Git for Windows runs them through its bundled ``sh``, so
the same file works on Windows, macOS and Linux. The Python interpreter is fixed at install
time from ``sys.executable``; the scanner is located from the repository top level each time,
so moving the checkout keeps working. A foreign hook is never overwritten without ``--force``
(then it is kept next to it as ``<hook>.hb-yedek``).

    python scripts/hb_git_hooks_kur.py            # install
    python scripts/hb_git_hooks_kur.py --kaldir   # remove our hooks only
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

TAG = '# hamzabeyin-sizinti-hook'
HOOKS = {'pre-commit': '--staged', 'pre-push': '--push'}


def sh_quote(value):
    return "'" + str(value).replace("'", "'\\''") + "'"


def hook_body(python, flag):
    python = Path(python).as_posix()
    return ('#!/bin/sh\n'
            f'{TAG} (scripts/hb_git_hooks_kur.py ile uretildi; elle duzenleme)\n'
            'root="$(git rev-parse --show-toplevel)" || exit 1\n'
            'script="$root/scripts/hb_sizinti_kontrol.py"\n'
            'if [ ! -f "$script" ]; then\n'
            '  echo "hb-sizinti: $script yok; kanca atlandi" >&2\n'
            '  exit 0\n'
            'fi\n'
            f'exec {sh_quote(python)} "$script" {flag} --repo "$root" --quiet\n')


def hooks_dir(repo):
    result = subprocess.run(['git', 'rev-parse', '--git-path', 'hooks'], cwd=repo, capture_output=True, text=True)
    if result.returncode:
        raise SystemExit('hb-hooks: git deposu bulunamadi: ' + result.stderr.strip())
    path = Path(result.stdout.strip())
    return path if path.is_absolute() else Path(repo) / path


def ours(path):
    try:
        return TAG in path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False


def install(repo, python=None, force=False):
    directory = hooks_dir(repo)
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, flag in HOOKS.items():
        target = directory / name
        if target.exists() and not ours(target):
            if not force:
                raise SystemExit(f'hb-hooks: {target} baska bir kancaya ait; --force ile yedekleyip degistir')
            target.replace(target.with_name(name + '.hb-yedek'))
        with open(target, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(hook_body(python or sys.executable, flag))
        os.chmod(target, 0o755)
        written.append(str(target))
    return written


def uninstall(repo):
    directory = hooks_dir(repo)
    removed = []
    for name in HOOKS:
        target = directory / name
        if target.exists() and ours(target):
            target.unlink()
            removed.append(str(target))
            backup = target.with_name(name + '.hb-yedek')
            if backup.exists(): backup.replace(target)
    return removed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--python', help='hook icin Python yorumlayicisi (varsayilan: bu yorumlayici)')
    parser.add_argument('--force', action='store_true', help='yabanci kancayi .hb-yedek olarak sakla ve degistir')
    parser.add_argument('--kaldir', action='store_true', help='yalniz HamzaBeyin kancalarini kaldir')
    args = parser.parse_args(argv)
    if args.kaldir:
        for path in uninstall(args.repo): print('kaldirildi: ' + path)
    else:
        for path in install(args.repo, args.python, args.force): print('kuruldu: ' + path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
