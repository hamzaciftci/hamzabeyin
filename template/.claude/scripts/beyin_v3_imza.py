"""HamzaBeyin release signatures: Ed25519 (RFC 8032) in the standard library only.

The updater installs a fork release only when its package carries a valid signature from a key in
RELEASE_KEYS (security finding HB-02: a SHA-256 published next to the package proves integrity, not
origin). The private key never enters the repository or CI; it lives on the maintainer's machine
(scripts/hb_release_imzala.py). The keys are a module constant, deliberately not overridable from
the environment.

Signature file (<package>.sig), one ASCII line:
    hamzabeyin-imza-1 <key id: first 16 hex of sha256(public key)> <base64 of the 64-byte signature>
The signed message is b'hamzabeyin-release-v1\\0' + <asset name> + b'\\0' + sha512(package), so a
signature cannot be replayed onto a different file name.

This module verifies public data only; signing is constant-time-agnostic and meant for the
maintainer's own machine.
"""
from __future__ import annotations

import base64
import hashlib
import re

# Trusted release public keys (hex). Rotation: add the new key, publish, then drop the old one.
RELEASE_KEYS = (
    'ee7331bd7a72b03db23da801700317915d4ad2901253822a385f50e46da76ef6',  # 19bbe894bdd7c33c, 2026-11-27
)
FORMAT = 'hamzabeyin-imza-1'
DOMAIN = b'hamzabeyin-release-v1\0'
MAX_SIGNATURE_FILE = 1024


class ImzaHatasi(ValueError):
    pass


# --------------------------------------------------------------------------- Ed25519 (RFC 8032 §6)

_P = 2 ** 255 - 19
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _sha512_int(data: bytes) -> int:
    return int.from_bytes(hashlib.sha512(data).digest(), 'little')


def _add(P, Q):
    a = (P[1] - P[0]) * (Q[1] - Q[0]) % _P
    b = (P[1] + P[0]) * (Q[1] + Q[0]) % _P
    c = 2 * P[3] * Q[3] * _D % _P
    d = 2 * P[2] * Q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(scalar: int, P):
    Q = (0, 1, 1, 0)
    while scalar > 0:
        if scalar & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        scalar >>= 1
    return Q


def _equal(P, Q) -> bool:
    return (P[0] * Q[2] - Q[0] * P[2]) % _P == 0 and (P[1] * Q[2] - Q[1] * P[2]) % _P == 0


def _recover_x(y: int, sign: int):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _compress(P) -> bytes:
    zinv = pow(P[2], _P - 2, _P)
    x, y = P[0] * zinv % _P, P[1] * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, 'little')


def _decompress(data: bytes):
    if len(data) != 32:
        return None
    y = int.from_bytes(data, 'little')
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _expand(seed: bytes):
    if len(seed) != 32:
        raise ImzaHatasi('gizli anahtar 32 bayt olmali')
    digest = hashlib.sha512(seed).digest()
    a = int.from_bytes(digest[:32], 'little')
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, digest[32:]


def public_key(seed: bytes) -> bytes:
    a, _ = _expand(seed)
    return _compress(_mul(a, _G))


def sign(seed: bytes, message: bytes) -> bytes:
    a, prefix = _expand(seed)
    public = _compress(_mul(a, _G))
    r = _sha512_int(prefix + message) % _Q
    encoded_r = _compress(_mul(r, _G))
    h = _sha512_int(encoded_r + public + message) % _Q
    return encoded_r + int.to_bytes((r + h * a) % _Q, 32, 'little')


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    if len(public) != 32 or len(signature) != 64:
        return False
    A = _decompress(public)
    R = _decompress(signature[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(signature[32:], 'little')
    if s >= _Q:
        return False
    h = _sha512_int(signature[:32] + public + message) % _Q
    return _equal(_mul(s, _G), _add(R, _mul(h, A)))


# --------------------------------------------------------------------------- release format

def key_id(public: bytes) -> str:
    return hashlib.sha256(public).hexdigest()[:16]


def release_message(asset_name: str, package: bytes) -> bytes:
    if not isinstance(asset_name, str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,200}', asset_name):
        raise ImzaHatasi('gecersiz paket adi')
    return DOMAIN + asset_name.encode('ascii') + b'\0' + hashlib.sha512(package).digest()


def sign_release(seed: bytes, asset_name: str, package: bytes) -> str:
    signature = sign(seed, release_message(asset_name, package))
    return FORMAT + ' ' + key_id(public_key(seed)) + ' ' + base64.b64encode(signature).decode('ascii') + '\n'


def verify_release(asset_name: str, package: bytes, signature_file: bytes, keys=None) -> str:
    """Return the key id that signed package, or raise ImzaHatasi. Never trusts the file's key id
    alone: the id only selects among the embedded keys."""
    keys = RELEASE_KEYS if keys is None else keys
    trusted = {}
    for value in keys:
        if isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value):
            raw = bytes.fromhex(value)
            trusted[key_id(raw)] = raw
    if not trusted:
        raise ImzaHatasi('guvenilen release anahtari tanimli degil')
    if not isinstance(signature_file, (bytes, bytearray)) or len(signature_file) > MAX_SIGNATURE_FILE:
        raise ImzaHatasi('gecersiz imza dosyasi')
    try:
        line = bytes(signature_file).decode('ascii').strip()
    except UnicodeError:
        raise ImzaHatasi('gecersiz imza dosyasi') from None
    match = re.fullmatch(FORMAT + r' ([0-9a-f]{16}) ([A-Za-z0-9+/]{86}==)', line)
    if not match:
        raise ImzaHatasi('imza dosyasi bicimi taninmadi')
    public = trusted.get(match.group(1))
    if public is None:
        raise ImzaHatasi('imza guvenilmeyen bir anahtarla atilmis')
    signature = base64.b64decode(match.group(2), validate=True)
    if not verify(public, release_message(asset_name, package), signature):
        raise ImzaHatasi('imza gecersiz')
    return match.group(1)
