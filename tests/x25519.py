"""X25519 (RFC 7748) in Python, for the tests alone: what the fake wg of the tests computes (forge_support.FAKE_WG), and
what a test computes to know the public key the Forge must have kept.

The Forge itself computes no key: it runs wg genkey and wg pubkey (forge/nebula_forge/wgkeys.py). The vectors of
RFC 7748 (sections 5.2 and 6.1) prove this stand-in (tests/test_forge_wgkeys.py), so that a key of the tests is one the
real wg would give.
"""

import base64
import os

P = 2**255 - 19
A24 = 121665
BASE_POINT = 9


def _clamp(raw):
    """32 bytes clamped as RFC 7748 says (section 5), as wg genkey clamps a private key."""
    scalar = bytearray(raw)
    scalar[0] &= 248
    scalar[31] &= 127
    scalar[31] |= 64
    return bytes(scalar)


def _decode_scalar(raw):
    """A private key clamped, as an integer."""
    return int.from_bytes(_clamp(raw), "little")


def _x25519(scalar, u):
    """The Montgomery ladder of RFC 7748, section 5: the u coordinate of scalar times the point u."""
    x_1, x_2, z_2, x_3, z_3, swap = u, 1, 0, u, 1, 0
    for t in reversed(range(255)):
        bit = (scalar >> t) & 1
        swap ^= bit
        if swap:
            x_2, x_3, z_2, z_3 = x_3, x_2, z_3, z_2
        swap = bit
        a, b = (x_2 + z_2) % P, (x_2 - z_2) % P
        aa, bb = a * a % P, b * b % P
        e = (aa - bb) % P
        c, d = (x_3 + z_3) % P, (x_3 - z_3) % P
        da, cb = d * a % P, c * b % P
        x_3 = (da + cb) ** 2 % P
        z_3 = x_1 * (da - cb) ** 2 % P
        x_2 = aa * bb % P
        z_2 = e * (aa + A24 * e) % P
    if swap:
        x_2, z_2 = x_3, z_3
    return x_2 * pow(z_2, P - 2, P) % P


def x25519(private, u=BASE_POINT):
    """X25519 of RFC 7748 on raw bytes: the public key of private when u is the base point."""
    u_value = int.from_bytes(u, "little") & ((1 << 255) - 1) if isinstance(u, bytes) else u
    return _x25519(_decode_scalar(private), u_value).to_bytes(32, "little")


def private_key():
    """A new private key, clamped as wg genkey does."""
    return base64.b64encode(_clamp(os.urandom(32))).decode()


def public_key(private):
    """The public key of a private key, as wg pubkey gives it."""
    raw = base64.b64decode(private.strip(), validate=True)
    if len(raw) != 32:
        raise ValueError("not a WireGuard key")
    return base64.b64encode(x25519(raw)).decode()
