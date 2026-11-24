"""Opt-in local secret redaction for user-authored V3 write commands.

Known patterns and safe custom literals are scanned in raw and Cf-normalized
text (including code blocks), redacting the union of original spans. This is not
exhaustive for combined boundary/interior obfuscations: normalization can remove
a boundary while the raw pattern sees only part of an interrupted token.
Arbitrary base64 is not decoded: a zero-width character must not hide a secret,
and stripping format characters must not turn a short or placeholder literal
into a pattern that redacts ordinary text. The existing Basic auth check stays.

HAMZABEYIN: Turkish personal data (TCKN, IBAN, VKN, phone numbers) and payment
card numbers are a second category, on by default (``pii=True``). Every number
pattern is validated (checksum, IBAN mod-97, Luhn plus issuer prefix, or a label
word such as "VKN") so ordinary IDs, dates and timestamps stay text. E-mail
addresses are a third category that callers opt into (``email=True``): notes
legitimately carry the owner's own addresses, capture and chat-trace text does not.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import base64
import binascii
import re
import unicodedata
import sqlite3


# Match whole assignment names, including ASCII environment prefixes such as
# TYPESAFE_ or DB_. Keep the outer boundary and require the secret name at the
# end: API_KEY_COUNT and tokenizer settings are not credential assignments.
# Hugging Face special token attributes are model vocabulary, not credentials:
# tokenizer.pad_token = tokenizer.eos_token must not mask a note or block Jev.
# Only the exact attribute names are skipped; SPLUNK_TOKEN still masks.
# SECRET_KEY, AWS_SECRET_ACCESS_KEY and PRIVATE_KEY are among the most common
# .env credentials; PUBLIC_KEY and *_KEY_PATH names stay unmasked.
_SECRET_NAME = (r"(?!(?:pad|eos|bos|unk|sep|cls|mask)_token(?a:(?![a-z0-9_])))"
                r"(?a:(?:[a-z_][a-z0-9_]*_|_)?)"
                r"(?:api[_ -]?key|access[_ -]?token|token|secret(?:[_ -]?access)?[_ -]?key"
                r"|private[_ -]?key|secret|password|passwd)")
# The name boundary is ASCII like the prefix. Unicode IGNORECASE lets [a-z] match
# the Turkish İ and ı, which hid the whole value of KİŞİSEL_API_KEY=... while
# MÜŞTERI_API_KEY=... was masked.
_NAME_START = r"(?a:(?<![a-z0-9_]))"
_SECRET_VALUE = r"""(?:\\{0,8}["\']\S{8,}\\{0,8}["\']|[^"\'\s,;][^\s,;]{7,})"""


BUILTIN_PATTERNS = (
    re.compile(r"(?i)(?<=[?&])" + _SECRET_NAME + r"=[^&\s]{8,}"),
    # A quoted name may close a subscript: os.environ["NAME"] = "value". The
    # quote is required so a Markdown reference link [token]: url stays text.
    re.compile(r"""(?i)""" + _NAME_START + r"""(?:\\{0,8}["\']?""" + _SECRET_NAME +
               r"""(?:\\{0,8}["\']\]|\\{0,8}["\']?))\s*[:=]\s*""" + _SECRET_VALUE),
    # Commands that separate the name from the value without = or a colon:
    # Windows setx and [Environment]::SetEnvironmentVariable, fish set -x. A
    # space also separates prose words, so an unquoted value needs a digit:
    # "setx TYPESAFE_API_KEY komutunu kullan" stays text.
    re.compile(r"""(?i)(?a:(?<![a-z0-9_-]))(?:(?:setx(?:[ \t]+/m)?|set[ \t]+-[a-z]{0,3}x[a-z]{0,3})"""
               r"""[ \t]+["\']?""" + _SECRET_NAME + r"""["\']?[ \t]+|setenvironmentvariable\([ \t]*["\']"""
               + _SECRET_NAME + r"""["\'][ \t]*,[ \t]*)"""
               r"""(?:\\{0,8}["\']\S{8,}\\{0,8}["\']|(?=[^\s,;]*\d)[^"\'\s,;][^\s,;]{7,})"""),
    re.compile(r"(?<=://)[^/\s?#:]*:[^/\s?#]*(?=@[^/\s?#@]+)"),
    re.compile(r"\bgh(?:p|o|u|s|r)_[A-Za-z0-9]{20,255}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,255}\b"),
    # Hugging Face access token: hf_ plus exactly 34 letters or digits. A fixed length
    # keeps identifiers such as hf_TransformersAutoModelLoader out.
    re.compile(r"\bhf_[A-Za-z0-9]{34}(?![A-Za-z0-9])"),
    # The key alphabet includes - and _, so only a key character may not follow; a period
    # or dash before the key, or a sentence-ending period after it, still redacts.
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,255}(?![A-Za-z0-9_-])"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}"),
    # Provider formats with a fixed, distinctive prefix. Stripe keys use underscores,
    # so the dashed sk- pattern above never sees them (#151).
    re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,255}\b"),
    re.compile(r"\bxox[abeoprs]-[0-9]+-[A-Za-z0-9-]{8,255}\b"),
    re.compile(r"\bxapp-[0-9]+-[A-Za-z0-9-]{8,255}\b"),
    re.compile(r"(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36}(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9_.-])SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"),
    # A JWT header is base64url JSON, so it always opens with eyJ; three dot-separated
    # base64url segments are required (five for an encrypted JWE). Plain base64
    # (images, blobs) has no dots.
    re.compile(r"(?<![A-Za-z0-9_.-])eyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{10,}){2}(?:\.[A-Za-z0-9_-]+){0,2}(?![A-Za-z0-9_-])"),
    # Discord bot token: base64 of a numeric user id (so it starts with M, N or O),
    # a 6 character timestamp and an HMAC of at least 27 characters. Like SendGrid it
    # must stand alone: a segment of a longer dotted name is not a token.
    re.compile(r"(?<![A-Za-z0-9_.-])[MNO][A-Za-z0-9_-]{22,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"),
)


# HAMZABEYIN: validated personal-data patterns -------------------------------------
class _Span:
    """The part of a candidate that passed validation; quacks like re.Match for _redact."""
    __slots__ = ('_text', '_start', '_end')

    def __init__(self, text, start, end):
        self._text, self._start, self._end = text, start, end

    def start(self):
        return self._start

    def end(self):
        return self._end

    def group(self, *_):
        return self._text[self._start:self._end]

    __getitem__ = group


class _Checked:
    """A candidate regex whose match must also pass a validator (checksum, context).

    `ends` lists candidate end positions, longest first, so a separator-grouped number
    followed by another number (a card followed by a year) can still validate on its
    own; `group` narrows the redacted span to the number after a label word.
    """

    def __init__(self, candidate, valid=None, ends=None, group=0, label='[REDACTED]'):
        self.candidate, self.valid, self.ends, self.group = candidate, valid, ends, group
        # A typed placeholder tells the reader what was removed; it contains no digit, so no
        # later pattern can match inside it.
        self.label = label

    def finditer(self, text):
        position = 0
        while position <= len(text):
            match = self.candidate.search(text, position)
            if match is None:
                return
            start = match.start(self.group)
            for end in (self.ends(text, match) if self.ends else (match.end(self.group),)):
                if self.valid is None or self.valid(text[start:end]):
                    yield _Span(text, start, end)
                    position = end
                    break
            else:
                position = match.start() + 1

    def subn(self, replacement, text):
        parts, last, count = [], 0, 0
        for span in self.finditer(text):
            parts += [text[last:span.start()], replacement]
            last = span.end()
            count += 1
        parts.append(text[last:])
        return ''.join(parts), count


def _token_ends(text, match, alphabet):
    """End positions inside a match where the token stops (next character is not in alphabet)."""
    ends = []
    for index in range(match.end(), match.start(), -1):
        if text[index - 1] in alphabet and (index == len(text) or text[index] not in alphabet):
            ends.append(index)
    return ends


_DIGITS = frozenset('0123456789')
_ALNUM = frozenset('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz')
# A number must stand alone: no letter, digit or underscore around it (hashes, IDs) and
# no decimal continuation (3.14159..., 1,000,000). A sentence-ending period still ends it.
_NUM_START = r'(?<![A-Za-z0-9_])(?<![0-9][.,])'
_NUM_END = r'(?![A-Za-z0-9_])(?![.,][0-9])'


def tckn_valid(value):
    """Official T.C. Kimlik No checksum: 11 digits, no leading zero, digits 10 and 11 check."""
    digits = [int(c) for c in value if c.isdigit()]
    if len(digits) != 11 or digits[0] == 0:
        return False
    odd, even = sum(digits[0:9:2]), sum(digits[1:8:2])
    return (odd * 7 - even) % 10 == digits[9] and sum(digits[:10]) % 10 == digits[10]


# Registered IBAN lengths (ISO 13616); an unknown country is not treated as an IBAN.
_IBAN_LENGTHS = dict(
    AD=24, AE=23, AL=28, AT=20, AZ=28, BA=20, BE=16, BG=22, BH=22, BR=29, BY=28, CH=21, CR=22,
    CY=28, CZ=24, DE=22, DK=18, DO=28, EE=20, EG=29, ES=24, FI=18, FO=18, FR=27, GB=22, GE=22,
    GI=23, GL=18, GR=27, GT=28, HR=21, HU=28, IE=22, IL=23, IQ=23, IS=26, IT=27, JO=30, KW=30,
    KZ=20, LB=28, LC=32, LI=21, LT=20, LU=20, LV=21, MC=27, MD=24, ME=22, MK=19, MR=27, MT=31,
    MU=30, NL=18, NO=15, PK=24, PL=28, PS=29, PT=25, QA=29, RO=24, RS=22, SA=24, SC=31, SE=24,
    SI=19, SK=24, SM=27, ST=25, SV=28, TL=23, TN=24, TR=26, UA=29, VA=22, VG=24, XK=20)


def iban_valid(value):
    """Country length plus the ISO 7064 mod-97 check; spaces between groups are allowed."""
    compact = value.replace(' ', '').upper()
    if (_IBAN_LENGTHS.get(compact[:2]) != len(compact) or not compact.isascii()
            or not compact.isalnum() or not compact[2:4].isdigit()):
        return False
    if compact[:2] == 'TR' and not compact[4:].isdigit():
        return False
    rearranged = compact[4:] + compact[:4]
    return int(''.join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def luhn_valid(digits):
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def card_valid(value):
    """Luhn plus a known issuer prefix and length: random digit runs and timestamps stay text."""
    digits = ''.join(c for c in value if c.isdigit())
    length = len(digits)
    if not 13 <= length <= 19 or not luhn_valid(digits):
        return False
    n6 = int(digits[:6])
    return ((digits[0] == '4' and length in (16, 18, 19))                         # Visa
            or (510000 <= n6 <= 559999 and length == 16)                          # Mastercard
            or (222100 <= n6 <= 272099 and length == 16)                          # Mastercard 2-series
            or (digits[:2] in ('34', '37') and length == 15)                      # American Express
            or (digits[:4] == '9792' and length == 16)                            # Troy
            or ((digits[:4] == '6011' or digits[:2] == '65' or 644 <= n6 // 1000 <= 649)
                and 16 <= length <= 19)                                           # Discover
            or (3528 <= n6 // 100 <= 3589 and 16 <= length <= 19)                 # JCB
            or (digits[:2] == '62' and 16 <= length <= 19)                        # UnionPay
            or ((digits[:2] in ('36', '38', '39') or 300 <= n6 // 1000 <= 305)
                and 14 <= length <= 19))                                          # Diners


def _ends_alnum(text, match):
    return _token_ends(text, match, _ALNUM)


def _ends_digits(text, match):
    return _token_ends(text, match, _DIGITS)


# A label word lets an unvalidated number be redacted: "VKN: 1234567890", or a TCKN typed
# with a typo, still belongs to a person or company. Only the number is masked.
_TCKN_LABEL = (r'(?:t\.?[ \t]?c\.?[ \t]?kimlik(?:[ \t]?(?:no|numaras[ıi]|numara))?|tckn|tc[ \t]?no'
               r'|kimlik[ \t]?(?:no|numaras[ıi]))')
_VKN_LABEL = r'(?:v\.?k\.?n\.?|vergi(?:[ \t]+kimlik)?[ \t]*(?:no|numaras[ıi]|numara))'
_LABEL_GAP = r'(?!\w)[ \t]*[.:=#-]?[ \t]*'

PII_PATTERNS = (
    # IBAN, Turkish (TR + 24 digits) and other registered countries, compact or grouped by 4.
    _Checked(re.compile(r'(?i)(?<![A-Za-z0-9_])[A-Z]{2}[0-9]{2}(?: ?[A-Z0-9]){11,30}'),
             iban_valid, _ends_alnum, label='[IBAN]'),
    # Payment card: 13-19 contiguous digits, or groups of four (Amex 4-6-5) split by a space or
    # dash; Luhn + issuer. Fixed groups keep a long run of single digits ("1 2 3 ...") linear.
    _Checked(re.compile(_NUM_START + r'(?:[0-9]{13,19}(?![0-9])|[0-9]{4}(?:[ -][0-9]{4}){2,3}(?:[ -][0-9]{1,4})?'
                        r'|[0-9]{4}[ -][0-9]{6}[ -][0-9]{5})'), card_valid, _ends_digits, label='[kart]'),
    # TCKN: 11 digits with the official checksum.
    _Checked(re.compile(_NUM_START + r'[1-9][0-9]{10}' + _NUM_END), tckn_valid, label='[TCKN]'),
    # TCKN typed in groups ("123 456 789 01", "1234-5678-901"): single spaces or dashes between
    # digits, never inside a longer grouped number; the same checksum decides.
    _Checked(re.compile(r'(?<![A-Za-z0-9_])(?<![0-9][ -])(?<![0-9][.,])[1-9](?:[ -]?[0-9]){10}(?![ -]?[0-9])'
                        r'(?![A-Za-z_])(?![.,][0-9])'),
             lambda value: ('-' in value or ' ' in value) and tckn_valid(value), label='[TCKN]'),
    # Password key-value pairs (Turkish and English keys): "şifre: x", "parola=x", "pwd: x".
    # Only the value is masked; an already masked value ("[REDACTED]") stays as it is.
    _Checked(re.compile(r'(?i)(?<![\w-])(?:[sş][iıİ]fre(?:si|m|niz)?|parola(?:s[ıi]|m|n[ıi]z)?|pass(?:word|wd)|pwd)'
                        r'[ \t]*[:=][ \t]*(["\']?)((?![\[<])[^\s"\',;]{3,})\1'), group=2, label='[sifre]'),
    # Labelled TCKN (11 digits) or VKN (10 digits). The VKN checksum is not applied: a bare
    # 10-digit number is also a Unix timestamp or a phone number, so the label is required.
    _Checked(re.compile(r'(?i)(?<!\w)' + _TCKN_LABEL + _LABEL_GAP + r'([0-9]{11})' + _NUM_END), group=1, label='[TCKN]'),
    _Checked(re.compile(r'(?i)(?<!\w)' + _VKN_LABEL + _LABEL_GAP + r'([0-9]{10})' + _NUM_END), group=1, label='[VKN]'),
    # Turkish phone: +90 / 0090 / 0 then a 2xx-5xx or 8xx area code and 7 digits, with the usual
    # spaces, dashes, dots or parentheses. Without a prefix only a mobile grouped as 5xx xxx xx xx.
    _Checked(re.compile(r'(?<![\w+(])(?<![0-9][.,])(?:(?:\+|00)90[ -]?\(?0?|\(?0[ -]?\(?)[2-58][0-9]{2}\)?'
                        r'[ .-]?[0-9]{3}[ .-]?[0-9]{2}[ .-]?[0-9]{2}(?![0-9])(?![.,][0-9])'), label='[telefon]'),
    _Checked(re.compile(r'(?<![\w+(.,])5[0-9]{2} [0-9]{3} [0-9]{2} [0-9]{2}(?![0-9])(?![.,][0-9])'),
             label='[telefon]'),
)

# HAMZABEYIN: opt-in category; see the module docstring.
EMAIL_PATTERN = _Checked(re.compile(
    r'(?<![\w.%+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?'
    r'(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*\.[A-Za-z]{2,24}(?![\w-])'), label='[e-posta]')


def _patterns(pii, email):
    return BUILTIN_PATTERNS + (PII_PATTERNS if pii else ()) + ((EMAIL_PATTERN,) if email else ())


def _custom_literals(state):
    """Load bounded literal values, not executable regular expressions."""
    path = Path(state) / 'secret-patterns.txt'
    if not path.exists():
        return []
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024:
        raise ValueError('secret-patterns.txt must be a regular file no larger than 64 KiB')
    values = []
    for number, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        value = raw.strip()
        if not value or value.startswith('#'):
            continue
        if len(value) < 4 or len(value) > 1000 or value == '[REDACTED]':
            raise ValueError(f'invalid secret literal at line {number}')
        values.append(value)
        if len(values) > 100:
            raise ValueError('secret-patterns.txt supports at most 100 literals')
    return values


_BASIC_AUTH = re.compile(r"(?i)\bbasic[ \t]+([A-Za-z0-9+/]+={0,2})(?![A-Za-z0-9+/=])")


def _without_format(text):
    return ''.join(character for character in text if unicodedata.category(character) != 'Cf')


def _sub_normalized(pattern, text, positions):
    parts, mapped, spans = [], [], []
    end, count = 0, 0
    for match in pattern.finditer(text):
        value = getattr(pattern, 'label', '[REDACTED]')
        parts.append(text[end:match.start()])
        mapped.extend(positions[end:match.start()])
        parts.append(value)
        mapped.extend([positions[match.start()]] * len(value))
        spans.append((positions[match.start()], positions[match.end() - 1] + 1, value))
        end = match.end()
        count += 1
    parts.append(text[end:])
    mapped.extend(positions[end:])
    return ''.join(parts), mapped, spans, count


def _restore_original(text, spans):
    merged = []
    for start, stop, value in sorted(spans):
        if merged and start < merged[-1][1]:
            previous = merged[-1]
            merged[-1] = (previous[0], max(stop, previous[1]), previous[2])
        else:
            merged.append((start, stop, value))
    parts, end = [], 0
    for start, stop, value in merged:
        parts.extend((text[end:start], value))
        end = stop
    parts.append(text[end:])
    return ''.join(parts), len(merged)


def _redact(text, patterns):
    # ASCII cannot contain Cf characters; preserve the original substitution path.
    if text.isascii() or not any(unicodedata.category(character) == 'Cf' for character in text):
        result, count = text, 0
        for pattern in patterns:
            result, matches = pattern.subn(getattr(pattern, 'label', '[REDACTED]'), result)
            count += matches
        return result, count
    positions = [index for index, character in enumerate(text)
                 if unicodedata.category(character) != 'Cf']
    normalized = ''.join(text[index] for index in positions)
    spans = []
    for pattern in patterns:
        normalized, positions, found, _ = _sub_normalized(pattern, normalized, positions)
        spans.extend(found)
    # Normalization can remove an existing regex boundary (x + Cf + sk-...).
    # Preserve raw matches too; union their original spans before replacing so a
    # raw partial match cannot prevent normalization from masking the whole key.
    raw, raw_positions = text, range(len(text))
    for pattern in patterns:
        raw, raw_positions, found, _ = _sub_normalized(pattern, raw, raw_positions)
        spans.extend(found)
    return _restore_original(text, spans)


def redact(text, state, *, pii=True, email=False):
    """Return (text, count). HAMZABEYIN: pii (default on) adds the validated Turkish personal
    data and card patterns; email (opt-in) also masks e-mail addresses."""
    if not isinstance(text, str):
        raise ValueError('secret filter input must be text')
    result, count = _redact(text, _patterns(pii, email))
    def redact_basic(match):
        nonlocal count
        try:
            decoded = base64.b64decode(match[1], validate=True)
        except (ValueError, binascii.Error):
            return match[0]
        if b':' not in decoded:
            return match[0]
        count += 1
        return '[REDACTED]'

    result = _BASIC_AUTH.sub(redact_basic, result)
    for literal in _custom_literals(state):
        normalized = _without_format(literal)
        if (len(normalized) >= 4 and '[REDACTED]' not in normalized
                and normalized not in '[REDACTED]'):
            result, matches = _redact(result, (re.compile(re.escape(normalized)),))
        else:
            # Unsafe normalized values must retain only their original exact match.
            matches = result.count(literal)
            if matches:
                result = result.replace(literal, '[REDACTED]')
        count += matches
    return result, count


def record(state, count):
    """Persist only aggregate counts outside the vault; never persist matches."""
    if type(count) is not int or count < 0:
        raise ValueError('redaction count must be a nonnegative integer')
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = state / 'secret-filter.sqlite3'
    if path.is_symlink():
        raise ValueError('secret filter health database must not be a symlink')
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS health (id INTEGER PRIMARY KEY CHECK(id=1), total INTEGER NOT NULL, last_count INTEGER NOT NULL, last_at TEXT)')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT total FROM health WHERE id=1').fetchone()
        total = (row[0] if row else 0) + count
        db.execute('INSERT OR REPLACE INTO health VALUES (1,?,?,?)',
                   (total, count, datetime.now(timezone.utc).isoformat()))
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return {'total': total, 'last_count': count}


def health(state):
    path = Path(state) / 'secret-filter.sqlite3'
    if not path.exists():
        return {'total': 0, 'last_count': 0, 'last_at': None}
    if path.is_symlink() or not path.is_file():
        raise ValueError('secret filter health database must be a regular file')
    with closing(sqlite3.connect(path, timeout=2)) as db:
        row = db.execute('SELECT total,last_count,last_at FROM health WHERE id=1').fetchone()
    return ({'total': row[0], 'last_count': row[1], 'last_at': row[2]}
            if row else {'total': 0, 'last_count': 0, 'last_at': None})
