"""A new version of Nebula, found, verified, unpacked and applied: sudo nebula update (ADR 0040).

    sudo nebula update                   finds the version to propose on GitHub (release.choose_update: never a
                                         pre-version to a server in a stable version, versions skipped within a major,
                                         a new major only from the last version of the one before), downloads it,
                                         checks its attestation, shows the version installed, the one proposed and the
                                         notes of every version between, and what a new major asks of the owner; once
                                         confirmed, unpacks it and hands over to its Forge
    sudo nebula update --from <archive>  the tool of the maintainer: an archive he built, unpacked without any check of
                                         where it comes from, said before anything else; then the same hand-over
    nebula update --check                reads GitHub for the version sudo nebula update would propose, and writes it in
                                         /etc/nebula/forge-status.json for the Observatory (status.py); installs nothing.
                                         Its timer runs it once a day (nebula_cli role)

The hand-over: the Forge that downloaded a version is the one of the version installed, whose code is loaded already.
Once the new release is in /opt/nebula-forge/release, it runs the Forge of that release, forge/bin/nebula-forge
update-apply, in its place (os.execv): the roles, the migrations and the Checkup are those of the new version. Every
version of the Forge keeps the command update-apply, without arguments: it is how an older Forge hands over.

update-apply runs the application in a session of its own, a service of root (session.py, unit nebula-forge-update),
of which the command is the terminal: a role that restarts WireGuard or sshd may cut the SSH session of the owner,
never Ansible in the middle of the roles; sudo nebula update run again comes back to it. There, it installs the Ansible
of the release (apply.ensure_ansible), plays the migrations before the roles, applies playbooks/site.yml, plays the
migrations after the roles (migrations/), writes the version for the Observatory, then runs the Checkup
(doctor.run_checkup).

Every step is in the resume state, under "update" the update in progress ({"from_version", "to", "verified",
"next"}), and under release, ansible, apply and migration:<name> its steps. An update cut anywhere is taken up by the
same command, without asking again: the version it went to is downloaded and verified again if its release is not in
place, the Ansible and the roles applied again (idempotent), the migrations not done yet played (each from its start
when it was cut). The previous release and the previous environment of Ansible stay whole until their replacement is
ready.
"""

import contextlib
import os
import pathlib
import sys
import tempfile

from . import apply, config, doctor, interact, migrations, paths, release, status
from .errors import Busy, ForgeError, ReleaseError
from .state import DONE, FAILED, RUNNING, State

STEP_UPDATE, STEP_RELEASE, STEP_ANSIBLE, STEP_APPLY = "update", "release", "ansible", "apply"
# How an older Forge hands over to the Forge of the release it unpacked: kept by every version.
APPLY_COMMAND = "update-apply"
# What a release must hold for the Forge to apply it.
REQUIRED = (
    "VERSION",
    "playbooks/site.yml",
    "roles",
    "requirements.yml",
    release.FORGE_ENTRY,
    "forge/nebula_forge",
    apply.REQUIREMENTS,
    apply.ANSIBLE_CONFIG,
    apply.INVENTORY,
)
UNVERIFIED_WARNING = """\
WARNING: {archive} is a local archive: nebula does not verify where it comes from.
         It runs as root on this server. Apply it only if you built it yourself, from the repository of Nebula.
"""
# The notes shown before the confirmation: so many lines of each version, so many in all; the rest is on GitHub.
NOTES_LINES = 40
NOTES_TOTAL = 160


def say(message=""):
    print(message, flush=True)


@contextlib.contextmanager
def refused():
    """The errors of the module release (which imports nothing of the package) as errors of the Forge."""
    try:
        yield
    except release.ReleaseError as error:
        raise ReleaseError(str(error)) from None


def release_version(folder=None):
    """The version a release says it is (its VERSION); None without one."""
    try:
        return ((folder or paths.release_dir()) / "VERSION").read_text().strip() or None
    except OSError:
        return None


def installed_version():
    """The version applied on this server, as the roles wrote it; the version of the release when they did not yet."""
    try:
        return paths.version_file().read_text().strip() or release_version()
    except OSError:
        return release_version()


def pending_update(state):
    """The update in progress, cut or failed: its details, or None."""
    if state.status(STEP_UPDATE) in (RUNNING, FAILED):
        return state.get(STEP_UPDATE)
    return None


def update_details(entry):
    return {name: entry.get(name) for name in ("from_version", "to", "verified", "next")}


def available(version, installed):
    """What the Observatory shows of a version sudo nebula update proposes; None for none."""
    if version is None:
        return None
    try:
        major = release.major_of(version) > release.major_of(installed)
    except (release.ReleaseError, TypeError):
        major = False
    return {"version": version, "major": major, "prerelease": release.is_prerelease(version),
            "url": release.release_url(version)}


def unpack(archive, version):
    """The archive in place of the installed release, by the one unpack of the bootstrap (release.py)."""
    return release.unpack(archive, version, release_dir=paths.release_dir(), required=REQUIRED)


def hand_over(folder):
    """Runs the Forge of the release unpacked, in place of this one: the rest of the update is its code."""
    entry = folder / release.FORGE_ENTRY
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        os.execv(sys.executable, [sys.executable, "-I", str(entry), APPLY_COMMAND])
    except OSError as error:
        raise ForgeError(f"cannot run the Forge of the new release, {entry}: {error}; run sudo nebula update "
                         "again") from None


def update_from_archive(archive):
    """sudo nebula update --from <archive>."""
    archive = pathlib.Path(archive).absolute()
    print(UNVERIFIED_WARNING.format(archive=archive), file=sys.stderr, flush=True)
    if not archive.is_file():
        raise ReleaseError(f"{archive} is not a file")
    state = State()
    with state.lock():
        config.read()
        installed = installed_version()
        pending = pending_update(state)
        if pending:
            installed = pending.get("from_version")
        with state.step(STEP_RELEASE, archive=str(archive)) as end, refused():
            end["archive"] = str(archive)
            folder = unpack(archive, None)
            version = end["release"] = release_version(folder)
        state.begin(STEP_UPDATE, from_version=installed, to=version, verified=False, next=None)
    hand_over(folder)


def update():
    """sudo nebula update: the version to propose, verified, shown and confirmed, then unpacked and handed over."""
    ui = interact.Terminal()
    state = State()
    with state.lock(), tempfile.TemporaryDirectory(prefix="nebula-update-") as workdir:
        config.read()
        if state.status("install") == RUNNING:
            raise ForgeError("an installation of Nebula is in progress on this server: sudo nebula install takes it up; "
                             "update once it is done")
        pending = pending_update(state)
        if pending:
            folder = resume(state, pending, workdir)
        else:
            folder = propose(ui, state, workdir)
            if folder is None:
                return
    hand_over(folder)


def resume(state, pending, workdir):
    """An update cut, or failed: it goes on to the version it went to, without asking again."""
    target = pending.get("to")
    if not pending.get("verified"):
        archive = state.get(STEP_RELEASE).get("archive") or "<archive>"
        raise ForgeError(f"the update to {target} from a local archive did not finish: run sudo nebula update --from "
                         f"{archive} again")
    how = "was cut" if state.status(STEP_UPDATE) == RUNNING else "failed"
    say(f"The update of Nebula from {pending.get('from_version')} to {target}, started at "
        f"{pending.get('started_at')}, {how}: it goes on, without asking again.")
    folder = paths.release_dir()
    if release_version(folder) == target and (folder / release.ARCHIVE_MARK).is_file():
        return folder
    with refused():
        _, archive = release.fetch_verified(workdir, target, report=say)
    with state.step(STEP_RELEASE, version=target) as end, refused():
        folder = unpack(archive, target)
        end["release"] = f"nebula-{target}"
    return folder


def propose(ui, state, workdir):
    """Finds the version to propose, verifies it, shows it with its notes and asks; returns its release once unpacked,
    or None when there is none or the owner declined."""
    installed = installed_version()
    say(f"Looking for a new version of Nebula on github.com/{release.REPOSITORY}...")
    with refused():
        releases = release.list_releases()
    target = release.choose_update(installed, releases)
    record_check(installed, target)
    if target is None:
        say(f"Nebula {installed or '(version unknown)'} is up to date: no newer version is published for it.")
        return None
    version = target["version"]
    with refused():
        _, archive = release.fetch_verified(workdir, version, report=say)
    beyond = release.choose_update(version, releases)
    show(installed, target, releases, archive, beyond)
    if not confirmed(ui, installed, version):
        say("Nothing was changed.")
        return None
    state.begin(STEP_UPDATE, from_version=installed, to=version, verified=True,
                next=beyond["version"] if beyond else None)
    with state.step(STEP_RELEASE, version=version) as end, refused():
        folder = unpack(archive, version)
        end["release"] = f"nebula-{version}"
    return folder


def crosses_major(installed, version):
    try:
        return release.major_of(version) > release.major_of(installed)
    except (release.ReleaseError, TypeError):
        return False


def show(installed, target, releases, archive, beyond):
    """What the owner reads before confirming: the two versions, the notes of each version between, what a new major
    asks of him."""
    version = target["version"]
    say()
    say(f"Installed: Nebula {installed or '(version unknown)'}")
    say(f"Proposed:  Nebula {version}{' (a pre-version)' if target['prerelease'] else ''}, its attestation verified")
    between = release.notes_between(installed, target, releases)
    if len(between) > 1:
        say(f"It brings {len(between)} versions; the notes of each follow, the newest first.")
    shown = 0
    for each in between:
        say()
        say(f"--- Nebula {each['version']} · {release.release_url(each['version'])}")
        lines = release.printable(each["notes"]).strip().splitlines() or ["(no notes)"]
        room = max(0, min(NOTES_LINES, NOTES_TOTAL - shown))
        for line in lines[:room]:
            say(f"    {line}")
        if len(lines) > room:
            say(f"    ... the rest on {release.release_url(each['version'])}")
        shown += min(len(lines), room)
    if crosses_major(installed, version):
        say()
        say(f"Nebula {version} is a new major version: it asks for an action of yours.")
        action = release.upgrading_section(archive, version)
        for line in (action or f"Its archive says nothing of it: read its notes, on {release.release_url(version)}, "
                     "before updating.").splitlines():
            say(f"    {line}")
    if beyond:
        say()
        say(f"Nebula {beyond['version']} is published too: once this update is applied, sudo nebula update proposes it.")
    say()


def confirmed(ui, installed, version):
    try:
        if crosses_major(installed, version):
            answer = ui.ask(f"Type {version} to update to this major version, anything else to stop")
            return answer.strip() == version
        return ui.confirm(f"Update Nebula from {installed or '(version unknown)'} to {version}?", default=False)
    except interact.NoAnswer:
        raise ForgeError("no answer to the confirmation: nothing was changed") from None


def record_check(installed, target):
    """What a reading of GitHub found, for the Observatory."""
    status.update(version=installed, update={"checked_at": status.now(), "error": None,
                                             "available": available(target and target["version"], installed)})


def check():
    """nebula update --check: the version sudo nebula update would propose, written for the Observatory."""
    state = State()
    try:
        with state.lock():
            if pending_update(state) or state.status("install") == RUNNING:
                say("An installation or an update of Nebula is in progress: the next check reads GitHub.")
                return
            installed = installed_version()
            try:
                with refused():
                    releases = release.list_releases()
            except ReleaseError as error:
                previous = status.read().get("update") or {}
                status.update(version=installed, update={**previous, "checked_at": status.now(), "error": str(error)})
                raise
            target = release.choose_update(installed, releases)
            record_check(installed, target)
    except Busy:
        say("Another nebula command of the base is running: the next check reads GitHub.")
        return
    if target is None:
        say(f"Nebula {installed or '(version unknown)'} is up to date.")
    else:
        say(f"Nebula {target['version']} is available: sudo nebula update installs it, once you confirm.")


def apply_release():
    """update-apply: run by the Forge of the release just unpacked, never typed. Applies it, migrates, and runs the
    Checkup."""
    state = State()
    with state.lock():
        configuration = config.read()
        pending = pending_update(state)
        folder = paths.release_dir()
        if not pending:
            raise ForgeError("no update is waiting to be applied: sudo nebula update looks for one")
        version = pending.get("to")
        if release_version(folder) != version:
            raise ForgeError(f"the release in {folder} is {release_version(folder)}, not {version}, the version of the "
                             "update in progress: run sudo nebula update again")
        if paths.forge_entry() != (folder / release.FORGE_ENTRY).resolve():
            raise ForgeError(f"{APPLY_COMMAND} runs from the Forge of the release in {folder} alone")
        details = update_details(pending)
        if state.interrupted(STEP_APPLY):
            say(f"The previous application, started at {state.get(STEP_APPLY).get('started_at')}, was cut: "
                "everything is applied again.")
        elif state.status(STEP_APPLY) == FAILED:
            say("The previous application failed: everything is applied again.")
        try:
            with state.step(STEP_ANSIBLE) as end:
                end["built"] = apply.ensure_ansible(folder)
            migrations.play(state, migrations.BEFORE_ROLES, folder, configuration, say)
            say(f"Applying nebula-{version} on this server.")
            with state.step(STEP_APPLY, release=f"nebula-{version}") as end:
                recap = apply.run_playbook(folder, configuration)
                end["changed"] = recap.changed
            migrations.play(state, migrations.AFTER_ROLES, folder, configuration, say)
        except BaseException as error:
            reason = "interrupted" if isinstance(error, KeyboardInterrupt) else (
                str(error) if isinstance(error, ForgeError) else type(error).__name__)
            state.failed(STEP_UPDATE, reason, **details)
            raise
        record_installed(version, details.get("next"))
        status.note_base_parts(configuration.settings)
        status.note_config(configuration)
        state.done(STEP_UPDATE, **details, changed=recap.changed)
    say(f"The base of the server is applied: {recap.changed} changed.")
    say(f"Nebula {version} is installed. The Checkup follows: it reads the server, and changes nothing.")
    say()
    if not doctor.run_checkup():
        raise ForgeError(f"Nebula {version} is installed, but a check of the Checkup above fails: fix what it says, "
                         "then run sudo nebula doctor; the update needs not run again")


def record_installed(version, following):
    """The version applied, for the Observatory, and what sudo nebula update proposes next: the version noted when this
    update was confirmed, or the one known before when it is newer than the version applied."""
    known = status.read().get("update") or {}
    if following:
        offer = available(following, version)
    else:
        offer = known.get("available")
        try:
            if not offer or release.version_key(offer["version"]) <= release.version_key(version):
                offer = None
        except (release.ReleaseError, KeyError, TypeError):
            offer = None
        if offer:
            offer = available(offer["version"], version)
    status.update(version=version, update={**known, "available": offer})
