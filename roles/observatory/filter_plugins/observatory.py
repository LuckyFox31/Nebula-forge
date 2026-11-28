"""Filters of the observatory role. They run where Ansible runs: on the server itself, with the Forge (ADR 0038)."""

import base64
import hashlib
import hmac
import os
import pathlib

# scrypt needs 128 * n * r bytes: 32 MiB with the defaults, more than hashlib allows by default.
SCRYPT_MAXMEM = 64 * 1024 * 1024
SALT_BYTES = 16
KEY_BYTES = 32


def _encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def scrypt_digest(password, salt, n, r, p):
    """The digest the server of the Observatory checks: scrypt$<n>$<r>$<p>$<salt>$<key>, base64url
    without padding. Same format as observatory/server/password.ts."""
    key = hashlib.scrypt(password.encode(), salt=_decode(salt), n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM, dklen=KEY_BYTES)
    return f"scrypt${n}${r}${p}${salt}${_encode(key)}"


def observatory_password_digest(password, existing, n, r, p):
    """The scrypt digest of the password, for the server.

    The digest already on the server is kept when it is one of this password with these
    parameters: its random salt then stays, and a second run changes nothing. Otherwise a new
    digest is made, with a new random salt.
    """
    fields = (existing or "").split("$")
    if len(fields) == 6 and fields[:4] == ["scrypt", str(n), str(r), str(p)]:
        try:
            if hmac.compare_digest(scrypt_digest(password, fields[4], n, r, p), existing):
                return existing
        except ValueError:
            pass
    return scrypt_digest(password, _encode(os.urandom(SALT_BYTES)), n, r, p)


def observatory_sources(directory, excludes):
    """The files of the sources to send to the server, relative and sorted, without the excluded
    folders at the top of the sources (dependencies, build, tests), nor the files Finder leaves."""
    root = pathlib.Path(directory)
    if not (root / "package-lock.json").is_file():
        raise ValueError(f"no sources of the Observatory in {root}: package-lock.json is missing")
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.name != ".DS_Store" and path.relative_to(root).parts[0] not in excludes
    )


def observatory_sources_digest(directory, files):
    """A digest of the names and contents of the sources: the build runs again when it changes."""
    digest = hashlib.sha256()
    for name in files:
        content = (pathlib.Path(directory) / name).read_bytes()
        digest.update(f"{name}\0{len(content)}\0".encode())
        digest.update(content)
    return digest.hexdigest()


class FilterModule:
    def filters(self):
        return {
            "observatory_password_digest": observatory_password_digest,
            "observatory_sources": observatory_sources,
            "observatory_sources_digest": observatory_sources_digest,
        }
