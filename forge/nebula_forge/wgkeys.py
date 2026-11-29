"""The keys of WireGuard: made by WireGuard itself (wg genkey, wg pubkey), kept in the memory of the Forge.

The Forge computes no key: no cryptography of its own. wg genkey writes a new private key on its standard output, which
the Forge alone reads; wg pubkey reads a private key on its standard input and writes its public key. A private key is
therefore never an argument of a program, never in the environment, never in a file (ADR 0039), and never in a message
of the Forge: an error of wg is told by what wg wrote on its error output alone. wg comes with wireguard-tools, which
the Forge installs when it is missing (the role wireguard installs the same package).

A key is 32 bytes, written in base64 (44 characters, the last "="), as WireGuard writes them.
"""

import base64
import binascii

from . import system
from .errors import ForgeError

PACKAGE = "wireguard-tools"
NOT_A_KEY = "not a WireGuard key: 44 characters of base64, the last one ="


def decode(key):
    """The 32 bytes of a key in base64, or ValueError."""
    try:
        raw = base64.b64decode(key.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(NOT_A_KEY) from None
    if len(raw) != 32 or base64.b64encode(raw).decode() != key.strip():
        raise ValueError(NOT_A_KEY)
    return raw


def is_key(key):
    try:
        decode(key)
    except ValueError:
        return False
    return True


def _wg(action, private=None):
    """What wg genkey or wg pubkey answers: one key. Its error output alone is ever repeated."""
    if system.which("wg") is None:
        system.apt_install(PACKAGE)
    result = system.run(["wg", action], input="" if private is None else private + "\n")
    key = result.stdout.strip()
    if not result.ok or not is_key(key):
        said = " ".join(result.stderr.split())[-300:] or "it gave no key"
        raise ForgeError(f"wg {action} failed: {said}")
    return key


def private_key():
    """A new private key, as wg genkey makes it."""
    return _wg("genkey")


def public_key(private):
    """The public key of a private key, as wg pubkey gives it."""
    decode(private)
    return _wg("pubkey", private)
