"""The files the Forge writes: whole or not at all (a temporary file next to them, flushed to the disk, then renamed onto
them), and never readable by another user than their owner while they are written, even for an instant.

    write_private(path, text)                    root alone, 0600, in a folder for root alone (0700)
    write_public(path, text)                     root, readable by all, 0644: never a secret
    write_file(path, data, mode, owner=None)     in a folder that exists, with that mode, given to owner (uid, gid)
                                                 once whole, before it takes its place
"""

import os
import pathlib
import stat
import tempfile

from . import paths
from .errors import ForgeError

TEMPORARY_PREFIX = ".nebula-forge-"


def private_folder(folder):
    """Creates the folder for root alone (0700), or narrows it to root alone."""
    folder = pathlib.Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    return folder


def write_private(path, text):
    """Writes the file atomically, 0600 from its creation: an interrupted write leaves the previous file whole, and at
    worst a temporary file that the next write removes."""
    path = pathlib.Path(path)
    _write(private_folder(path.parent), path, text)


def write_public(path, text):
    """Writes a file of root that every user may read (0644), atomically, in a folder that stays as it is (created
    0755): what it holds is never a secret."""
    path = pathlib.Path(path)
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    _write(path.parent, path, text, mode=0o644)


def write_file(path, data, mode, owner=None):
    """Writes a file (text or bytes) atomically in its folder, which exists, with mode; owner, (uid, gid), receives it
    before it takes its place (root alone gives a file away: the tests run unprivileged, where it stays theirs)."""
    path = pathlib.Path(path)
    _write(path.parent, path, data, mode=mode, owner=owner)


def give_to(path, uid, gid):
    """Gives a file or a folder to uid and gid: root alone can; the tests, unprivileged, keep it."""
    if paths.really_root():
        os.chown(path, uid, gid)


def _write(folder, path, data, mode=None, owner=None):
    for leftover in folder.glob(f"{TEMPORARY_PREFIX}{path.name}.*"):
        leftover.unlink(missing_ok=True)
    # mkstemp creates the file 0600: the content is never readable by another user.
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=f"{TEMPORARY_PREFIX}{path.name}.")
    try:
        with os.fdopen(descriptor, "wb" if isinstance(data, bytes) else "w") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
        if owner is not None:
            give_to(temporary, *owner)
        os.replace(temporary, path)
    except BaseException:
        pathlib.Path(temporary).unlink(missing_ok=True)
        raise
    directory = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def check_private(path, error=ForgeError):
    """Refuses a file, and its folder, that root does not own alone or that another user may read."""
    path = pathlib.Path(path)
    for item, what in ((path.parent, "folder"), (path, "file")):
        status = item.stat()
        if status.st_uid != paths.root_uid():
            raise error(f"{item} is not owned by root: the Forge alone writes this {what}")
        if stat.S_IMODE(status.st_mode) & 0o077:
            raise error(
                f"{item} may be read by other users than root (mode {stat.S_IMODE(status.st_mode):04o}): "
                f"it holds secrets; check who read it, then narrow it with chmod go= {item}"
            )
