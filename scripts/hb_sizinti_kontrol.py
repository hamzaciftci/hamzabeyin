#!/usr/bin/env python3
"""HamzaBeyin public-repo leak guard (standard library only).

Scans staged files, the commits about to be pushed, or a directory tree for:

* e-mail addresses outside a small allowlist (Anthropic/GitHub noreply, example.* domains,
  reserved test TLDs),
* API key and token shapes (GitHub, OpenAI/Anthropic style ``sk-``, AWS, Slack, Google,
  private key headers, JWT-like triples),
* absolute Windows user-profile paths (``C:/Users/<name>/...``) with a real-looking name,
* terms from a LOCAL word list that never enters git:
  ``%LOCALAPPDATA%/hamzabeyin/sizinti-kelimeleri.txt`` or
  ``~/.config/hamzabeyin/sizinti-kelimeleri.txt`` (one term per line, ``#`` comments,
  case-insensitive with Turkish-aware folding: I, ı, İ and i all match each other).

A line that contains the marker ``hb-sizinti: izinli`` is skipped (intentional fixtures).
Known upstream content is allowlisted precisely in ``scripts/hb_sizinti_izinli.txt`` by path,
kind and a hash of the matched value, so the allowlist itself never repeats the value.

Exit status: 0 clean, 1 findings (printed as ``path:line: kind: masked``), 2 usage error.
Matched values are masked in the output so CI logs on the public repo stay clean.
"""
import argparse
import fnmatch
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

MARKER = 'hb-sizinti: izinli'
ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = ROOT / 'scripts' / 'hb_sizinti_izinli.txt'
WORDS_NAME = 'sizinti-kelimeleri.txt'
MAX_BYTES = 5 * 1024 * 1024
SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', '.mypy_cache', '.pytest_cache'}
ZERO_SHA = re.compile(r'0{40}|0{64}')

EMAIL = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})(?![A-Za-z0-9-])')
ALLOWED_EMAILS = {'noreply@anthropic.com', 'noreply@github.com', 'git@github.com', 'action@github.com'}
ALLOWED_EMAIL_DOMAINS = ('users.noreply.github.com', 'example.com', 'example.org', 'example.net')
RESERVED_TLDS = ('.test', '.example', '.invalid', '.localhost', '.local')
# "@CLAUDE.md" style file imports and decorators are not addresses.
FILE_TLDS = {'md', 'py', 'js', 'mjs', 'cjs', 'ts', 'tsx', 'jsx', 'json', 'jsonl', 'txt', 'sh', 'ps1', 'yml',
             'yaml', 'toml', 'ini', 'cfg', 'html', 'htm', 'css', 'png', 'jpg', 'jpeg', 'gif', 'svg', 'zip',
             'pdf', 'csv', 'xml', 'lock', 'log', 'sqlite', 'sqlite3', 'db', 'bak', 'tmp', 'cmd', 'bat'}

TOKENS = (
    ('github-token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b')),
    ('github-token', re.compile(r'\bgithub_pat_[A-Za-z0-9_]{22,}\b')),
    ('api-key', re.compile(r'(?<![A-Za-z0-9_-])sk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{20,}')),
    ('aws-key', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b')),
    ('slack-token', re.compile(r'\bxox[abposr]-[A-Za-z0-9-]{10,}')),
    ('google-key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b')),
    ('private-key', re.compile(r'-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----')),
    ('jwt', re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}')),
)

WIN_PROFILE = re.compile(r'\b[A-Za-z]:(?:\\{1,4}|/)Users(?:\\{1,4}|/)([^\\/\s"\'`<>|:*?,;)\]}]+)', re.I)
PLACEHOLDER_USERS = {'public', 'default', 'default user', 'all users', 'user', 'username', 'user name',
                     'kullanici', 'kullanıcı', 'kullaniciadi', 'kullanıcıadı', 'you', 'yourname', 'your-name',
                     'name', 'ad', 'adiniz', 'example', 'test', 'tester', 'runner', 'runneradmin', 'me',
                     'alice', 'bob', 'synthetic', 'dev', 'other', 'foreign', 'foreign-user', 'sen', 'siz',
                     'eski', 'yeni', 'ornek', 'örnek', '...', '…'}


def fold(value):
    """Case-insensitive, Turkish-aware folding: I/ı/İ/i are one letter."""
    value = unicodedata.normalize('NFC', value)
    value = value.replace('İ', 'i').replace('I', 'i').replace('ı', 'i')
    return unicodedata.normalize('NFC', value.casefold())


def mask(value):
    value = value.strip()
    if len(value) <= 4: return value[:1] + '***'
    return value[:4] + '***(' + str(len(value)) + ')'


def value_hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()[:16]


def email_allowed(address):
    address = address.lower()
    if address in ALLOWED_EMAILS: return True
    domain = address.rsplit('@', 1)[1]
    if domain.rsplit('.', 1)[-1] in FILE_TLDS: return True
    if any(domain == d or domain.endswith('.' + d) for d in ALLOWED_EMAIL_DOMAINS): return True
    return domain.endswith(RESERVED_TLDS)


def user_allowed(name):
    plain = name.strip().strip('.').lower()
    if len(plain) <= 1 or plain in PLACEHOLDER_USERS: return True
    return name[0] in '<%${[(' or plain.startswith(('xxx', 'kullan', 'user'))


def word_list_paths(environ=None):
    environ = os.environ if environ is None else environ
    paths = []
    if environ.get('LOCALAPPDATA'):
        paths.append(Path(environ['LOCALAPPDATA']) / 'hamzabeyin' / WORDS_NAME)
    base = environ.get('XDG_CONFIG_HOME') or (str(Path(environ['HOME']) / '.config') if environ.get('HOME') else None)
    if base: paths.append(Path(base) / 'hamzabeyin' / WORDS_NAME)
    if not environ.get('HOME') and not environ.get('XDG_CONFIG_HOME') and environ is os.environ:
        paths.append(Path.home() / '.config' / 'hamzabeyin' / WORDS_NAME)
    return paths


def load_words(paths):
    words = []
    for path in paths:
        try:
            raw = Path(path).read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError):
            continue
        for line in raw.splitlines():
            term = line.strip()
            if term and not term.startswith('#'):
                words.append(fold(term))
    return sorted(set(words), key=lambda w: (-len(w), w))


def load_allowlist(path=ALLOWLIST):
    entries = set()
    try:
        raw = Path(path).read_text(encoding='utf-8')
    except OSError:
        return entries
    for line in raw.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line: continue
        parts = line.split()
        if len(parts) == 3: entries.add(tuple(parts))
    return entries


def allowlisted(allow, path, kind, value):
    digest = value_hash(value)
    return any(k == kind and h == digest and fnmatch.fnmatchcase(path, p) for p, k, h in allow)


COMMIT_NAME = re.compile(r'^[0-9a-f]{7,40}:(?=[^\/])')


def scan_text(path, text, words=(), allow=frozenset()):
    """Return [(path, line, kind, masked)] for one file's text."""
    hits = []
    # Pushed files are named "<commit>:<path>"; the allowlist names repository paths.
    allow_path = COMMIT_NAME.sub('', path, count=1)

    def hit(number, kind, value):
        if not allowlisted(allow, allow_path, kind, value):
            hits.append((path, number, kind, mask(value), value_hash(value)))

    for number, line in enumerate(text.splitlines(), 1):
        if MARKER in line: continue
        for match in EMAIL.finditer(line):
            # user:secret@host inside a URL is userinfo, not an address (token patterns still apply).
            if match.start() and line[match.start() - 1] in ':/': continue
            if not email_allowed(match.group(0)): hit(number, 'email', match.group(0))
        for kind, pattern in TOKENS:
            for match in pattern.finditer(line):
                hit(number, kind, match.group(0))
        for match in WIN_PROFILE.finditer(line):
            if not user_allowed(match.group(1)): hit(number, 'windows-profile-path', match.group(0))
        if words:
            folded = fold(line)
            for term in words:
                if term in folded: hit(number, 'local-word', term)
    return hits


def decode(data):
    if b'\0' in data[:8192] or len(data) > MAX_BYTES: return None
    return data.decode('utf-8', errors='replace')


def git(args, cwd, stdin=None):
    result = subprocess.run(['git', *args], cwd=cwd, input=stdin, capture_output=True)
    if result.returncode:
        raise RuntimeError('git ' + ' '.join(args[:2]) + ' failed: ' + result.stderr.decode('utf-8', 'replace').strip())
    return result.stdout


def display_name(path, repo):
    path = Path(path).resolve()
    try:
        return path.relative_to(Path(repo).resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def iter_tree(root, repo, skip=()):
    root = Path(root)
    if root.is_file():
        yield display_name(root, repo), root.read_bytes(); return
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(current) / name
            if path.is_symlink() or path.resolve() in skip: continue
            try:
                yield display_name(path, repo), path.read_bytes()
            except OSError:
                continue


def iter_staged(repo):
    names = git(['diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z'], repo).decode('utf-8').split('\0')
    for name in filter(None, names):
        yield name, git(['show', ':' + name], repo)


def pushed_commits(repo, updates):
    commits = []
    for line in updates.splitlines():
        parts = line.split()
        if len(parts) != 4 or ZERO_SHA.fullmatch(parts[1]): continue
        local, remote = parts[1], parts[3]
        spec = [local, '--not', '--remotes'] if ZERO_SHA.fullmatch(remote) else [remote + '..' + local]
        commits += git(['rev-list', *spec], repo).decode().split()
    return list(dict.fromkeys(commits))


def iter_commits(repo, commits):
    for commit in commits:
        names = git(['diff-tree', '--root', '--no-commit-id', '--name-only', '-r', '-z', '--diff-filter=ACMR', commit],
                    repo).decode('utf-8').split('\0')
        for name in filter(None, names):
            yield commit[:10] + ':' + name, git(['show', commit + ':' + name], repo)


def commit_identity_hits(repo, commits):
    hits = []
    for commit in commits:
        identity = git(['show', '-s', '--format=%ae%n%ce', commit], repo).decode('utf-8', 'replace').split()
        for address in dict.fromkeys(identity):
            if not email_allowed(address):
                hits.append(('commit ' + commit[:10], 0, 'commit-email', mask(address), value_hash(address)))
    return hits


def scan(items, words=(), allow=frozenset(), self_names=()):
    hits = []
    for name, data in items:
        if name.rsplit(':', 1)[-1] in self_names: continue
        text = decode(data)
        if text is not None: hits += scan_text(name, text, words, allow)
    return hits


def main(argv=None):
    parser = argparse.ArgumentParser(description='HamzaBeyin public repo leak guard')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--staged', action='store_true', help='scan staged (index) contents')
    mode.add_argument('--push', action='store_true', help='pre-push hook: read refs from stdin, scan pushed commits')
    mode.add_argument('--tree', type=Path, nargs='+', help='scan files under these paths')
    parser.add_argument('--repo', type=Path, default=Path.cwd(), help='git working tree (default: cwd)')
    parser.add_argument('--words', type=Path, action='append', help='extra local word list file')
    parser.add_argument('--no-local-words', action='store_true', help='generic patterns only (CI)')
    parser.add_argument('--allowlist', type=Path, default=ALLOWLIST)
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--allowlist-lines', action='store_true',
                        help='print allowlist entries for the current findings instead (review each one!)')
    args = parser.parse_args(argv)
    words = [] if args.no_local_words else load_words(word_list_paths() + list(args.words or []))
    allow = load_allowlist(args.allowlist)
    # The guard's own allowlist names hashes only; skip it to avoid matching its own comments.
    self_names = {'scripts/hb_sizinti_izinli.txt'}
    try:
        if args.push:
            commits = pushed_commits(args.repo, sys.stdin.read())
            hits = scan(iter_commits(args.repo, commits), words, allow, self_names)
            hits += commit_identity_hits(args.repo, commits)
        elif args.tree:
            skip = {Path(args.allowlist).resolve()}
            hits = []
            for root in args.tree:
                hits += scan(iter_tree(root, args.repo, skip), words, allow)
        else:
            hits = scan(iter_staged(args.repo), words, allow, self_names)
    except (RuntimeError, OSError) as exc:
        print('hb-sizinti: ' + str(exc), file=sys.stderr)
        return 2
    if args.allowlist_lines:
        for entry in sorted({(path, kind, digest) for path, _, kind, _, digest in hits}):
            print('  '.join(entry))
        return 0
    for path, line, kind, masked, _ in hits:
        print(f'{path}:{line}: {kind}: {masked}')
    if hits:
        print(f'hb-sizinti: {len(hits)} olasi sizinti bulundu. Duzelt, ya da bilincli fixture ise satira '
              f'"{MARKER}" ekle.', file=sys.stderr)
        return 1
    if not args.quiet:
        note = '' if words or args.no_local_words else ' (yerel kelime listesi yok)'
        print('hb-sizinti: temiz' + note, file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
