"""A release of Nebula, unpacked on the server and applied.

sudo nebula update --from <archive> is the tool of the maintainer (ADR 0040): it applies an archive he built, without
checking where it comes from, and says so before anything else. The archive holds one folder, nebula-<version>/, with
the roles, the playbooks and the Forge. It is unpacked and checked in a staging folder next to /opt/nebula-forge/release,
then renamed in place of the installed release, which is moved aside first and put back if the rename fails: the layout
of the bootstrap (release.py, #245). The Forge running from the previous release has its code loaded already.

Every step is in the resume state: a Forge cut anywhere leaves the previous release, the previous environment of
Ansible and the configuration whole, and the same command applies everything again. Ansible itself is idempotent:
what was applied before the cut is found applied.
"""

import hashlib
import os
import pathlib
import re
import shutil
import sys
import tarfile
import tempfile

from . import apply, config, paths
from .errors import ReleaseError
from .state import State

STEP_RELEASE, STEP_ANSIBLE, STEP_APPLY = "release", "ansible", "apply"
TOP_FOLDER = re.compile(r"^nebula-[A-Za-z0-9][A-Za-z0-9._+-]*$")
# The staging folder next to the release, as the bootstrap names it (release.py, #245).
STAGING_PREFIX = ".release-"
# The SHA-256 of the archive the release came from: the same archive is applied again without unpacking it.
ARCHIVE_MARK = ".nebula-forge-archive"
# What a release must hold for the Forge to apply it.
REQUIRED = (
    "playbooks/site.yml",
    "roles",
    "requirements.yml",
    "forge/bin/nebula-forge",
    "forge/nebula_forge",
    apply.REQUIREMENTS,
    apply.ANSIBLE_CONFIG,
    apply.INVENTORY,
)
UNVERIFIED_WARNING = """\
WARNING: {archive} is a local archive: nebula does not verify where it comes from.
         It runs as root on this server. Apply it only if you built it yourself, from the repository of Nebula.
"""


def say(message=""):
    print(message, flush=True)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def unpack(archive):
    """Puts the release of the archive in place of the installed one, at once; the same archive is not unpacked twice.

    The release is unpacked in a staging folder next to it (.release-*), checked, then renamed onto
    /opt/nebula-forge/release, the installed one moved aside first: the layout of the bootstrap (release.py, #245)."""
    release = paths.release_dir()
    parent = release.parent
    parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    restore_cut_release()
    digest = sha256(archive)
    mark = release / ARCHIVE_MARK
    if mark.is_file() and mark.read_text().strip() == digest:
        return release
    staging = pathlib.Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=parent))
    try:
        try:
            with tarfile.open(archive, "r:*") as tar:
                members = tar.getmembers()
                tops = {pathlib.PurePosixPath(member.name).parts[0] for member in members if member.name.strip("/")}
                if len(tops) != 1 or not TOP_FOLDER.match(next(iter(tops))) or any(
                    member.name.startswith("/") for member in members
                ):
                    raise ReleaseError(
                        f"{archive} is not an archive of Nebula: it must hold one folder, nebula-<version>/"
                    )
                top = next(iter(tops))
                # The filter "data" refuses links and paths out of the folder, special files, and drops the owners and
                # the setuid bits: what the archive holds becomes files of root.
                tar.extractall(staging, filter="data")
        except (tarfile.TarError, OSError) as error:
            raise ReleaseError(f"{archive} cannot be unpacked: {error}") from None
        unpacked = staging / top
        missing = [name for name in REQUIRED if not (unpacked / name).exists()]
        if missing:
            raise ReleaseError(f"{archive} is not a release of Nebula: it lacks {', '.join(missing)}")
        (unpacked / ARCHIVE_MARK).write_text(digest + "\n")
        os.chmod(unpacked, 0o755)
        previous = staging / "previous"
        if release.exists():
            release.rename(previous)
        try:
            unpacked.rename(release)
        except OSError as error:
            if previous.exists():
                previous.rename(release)
            raise ReleaseError(f"cannot put {top} into {release}: {error}") from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return release


def restore_cut_release():
    """A Forge cut between the two renames leaves the installed release aside, in its staging folder: it is put back,
    then every staging folder left goes."""
    release = paths.release_dir()
    leftovers = sorted(release.parent.glob(f"{STAGING_PREFIX}*"))
    if not release.exists():
        for leftover in leftovers:
            if (leftover / "previous").is_dir():
                (leftover / "previous").rename(release)
                break
    for leftover in leftovers:
        shutil.rmtree(leftover, ignore_errors=True)


def release_name(release):
    """nebula-<version>, from the VERSION of the release, for what the Forge prints."""
    try:
        return f"nebula-{(release / 'VERSION').read_text().strip()}"
    except OSError:
        return release.name


def update_from_archive(archive):
    archive = pathlib.Path(archive).absolute()
    print(UNVERIFIED_WARNING.format(archive=archive), file=sys.stderr, flush=True)
    if not archive.is_file():
        raise ReleaseError(f"{archive} is not a file")
    state = State()
    with state.lock():
        configuration = config.read()
        if state.interrupted(STEP_APPLY):
            say(f"The previous application, started at {state.get(STEP_APPLY).get('started_at')}, was cut: "
                "everything is applied again.")
        elif state.status(STEP_APPLY) == "failed":
            say("The previous application failed: everything is applied again.")
        with state.step(STEP_RELEASE, archive=str(archive)) as end:
            release = unpack(archive)
            name = end["release"] = release_name(release)
        say(f"Applying {name} on this server.")
        with state.step(STEP_ANSIBLE) as end:
            end["built"] = apply.ensure_ansible(release)
        with state.step(STEP_APPLY, release=name) as end:
            recap = apply.run_playbook(release, configuration)
            end["changed"] = recap.changed
    say(f"The base of the server is applied: {recap.changed} changed.")
