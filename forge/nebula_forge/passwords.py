"""The digests of the passwords, computed on the server (ADR 0038): the configuration keeps them, never the passwords.

The password itself passes through the Forge the time of the computation, then is shown once to the owner (#250).

- The Observatory checks a scrypt digest, scrypt$<n>$<r>$<p>$<salt>$<key> in base64url without padding (ADR 0017):
  the format of observatory/server/password.ts and of the filter of the observatory role, with its parameters
  (observatory_scrypt_n, _r, _p), which tests/test_forge_passwords.py compares.
- code-server checks the SHA-256 of the password, in hexadecimal (ADR 0010).
"""

import base64
import hashlib
import os

SCRYPT_N = 32768
SCRYPT_R = 8
SCRYPT_P = 1
# scrypt needs 128 * n * r bytes: 32 MiB with these parameters, more than hashlib allows by default.
SCRYPT_MAXMEM = 64 * 1024 * 1024
SALT_BYTES = 16
KEY_BYTES = 32
# The roles refuse a shorter password (observatory and code_server roles).
MINIMUM_LENGTH = 12


def _encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def observatory_digest(password, salt=None):
    """The scrypt digest the Observatory checks, with a new random salt unless one is given."""
    salt = salt if salt is not None else os.urandom(SALT_BYTES)
    key = hashlib.scrypt(
        password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=SCRYPT_MAXMEM, dklen=KEY_BYTES
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_encode(salt)}${_encode(key)}"


def code_server_digest(password):
    """The SHA-256 digest code-server checks (hashed-password)."""
    return hashlib.sha256(password.encode()).hexdigest()
