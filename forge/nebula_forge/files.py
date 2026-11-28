"""Files of root that only root reads: written whole or not at all, never readable by another user, even for an instant."""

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


def _write(folder, path, text, mode=None):
    for leftover in folder.glob(f"{TEMPORARY_PREFIX}{path.name}.*"):
        leftover.unlink(missing_ok=True)
    # mkstemp creates the file 0600: the content is never readable by another user.
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=f"{TEMPORARY_PREFIX}{path.name}.")
    try:
        with os.fdopen(descriptor, "w") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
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
