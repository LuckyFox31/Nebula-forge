"""Restoring the backups of a previous server on this one, from the assistant (ADR 0014, 0015, #253).

A rebuilt server whose bucket holds the backups of a previous one backs up nothing until it is restored or declared new
(backups.guard). Restoring, as scripts/wizard-backup.sh did from the Mac:

    1. the snapshots of the bucket are listed (nebula-backup restic snapshots), the owner picks one, the latest by
       default;
    2. the sessions of Claude stop, so that what they write does not mix with what comes back;
    3. nebula-backup restore puts the backed up paths back in place (the Protos, the configuration of Claude, the homes of
       the enclosures, what Nebula knows of the Guests, the Skills, the links and the GitHub connections without their
       keys), then marks the server in service: it backs up from then on;
    4. the owners of the restored files are checked: restic restores numeric ids, and dev may have another one here;
    5. First Light, created again by the installation, is offered for removal when the snapshot says it was removed;
    6. the roles of Claude and of the CLI are applied again over what came back (the Nursery starts again), and the
       session of each Proto starts.

The containers of the Protos are not started, and the named Docker volumes not restored: the owner starts each Proto
from the Observatory (docs/backup-and-restore.md for the volumes).
"""

import json
import posixpath
import re

from . import apply, config, finish, paths, system
from .errors import ForgeError

BACKUP_COMMAND = "nebula-backup"
TAG = "nebula"
PROTOS_DIR = "/home/dev/protos"
CLAUDE_DIR = "/home/dev/.claude"
FIRST_LIGHT_MARKER = finish.FIRST_LIGHT_MARKER
FIRST_LIGHT_DIR = finish.FIRST_LIGHT_DIR
SNAPSHOT = re.compile(r"^([0-9a-f]{8,64}|latest)$")
PROTO_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SHOWN_SNAPSHOTS = 10
# The roles that put back over the restored files what they manage, and start the Nursery again.
TAGS = ("claude", "nebula_cli")


def snapshots():
    """The snapshots of the bucket, the newest first: [{"id", "short_id", "time", "hostname"}]."""
    result = system.run([BACKUP_COMMAND, "restic", "snapshots", "--tag", TAG, "--json"])
    try:
        listed = json.loads(result.stdout) if result.ok else None
    except ValueError:
        listed = None
    if not isinstance(listed, list):
        raise ForgeError(f"the snapshots of the bucket cannot be listed ({result.said() or 'no answer'}): sudo "
                         f"{BACKUP_COMMAND} restic snapshots tells why")
    found = [entry for entry in listed if isinstance(entry, dict) and isinstance(entry.get("id"), str)]
    return sorted(found, key=lambda entry: str(entry.get("time", "")), reverse=True)


def describe(entry):
    short = entry.get("short_id") or entry["id"][:8]
    when = str(entry.get("time", "?"))[:19].replace("T", " ")
    return f"{short}   {when} UTC   from {entry.get('hostname', '?')}"


def check_snapshot(found):
    ids = [entry["id"] for entry in found]

    def check(answer):
        value = answer.strip().lower()
        if not SNAPSHOT.match(value):
            raise ValueError("A snapshot is its id, as listed, or latest.")
        if value != "latest" and not any(full.startswith(value) for full in ids):
            raise ValueError(f"No snapshot {value} in the bucket.")
        return value

    return check


def as_dev_in_its_manager(*argv):
    """A command of the service manager of dev, as dev (finish.user_unit_active runs them the same way)."""
    uid = finish.dev_uid()
    if uid is None:
        raise ForgeError("the user dev does not exist: the base of the server is not applied")
    return ["runuser", "-u", finish.DEV, "--", "env", f"XDG_RUNTIME_DIR=/run/user/{uid}", "systemctl", "--user", *argv]


def listing(snapshot, folder):
    """The paths restic holds in folder in that snapshot, or None when it cannot say (never taken for "absent")."""
    result = system.run([BACKUP_COMMAND, "restic", "ls", "--json", snapshot, folder])
    if not result.ok:
        return None
    found = set()
    for line in result.stdout.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            found.add(entry["path"])
    return found


def first_light_was_removed(snapshot):
    """Whether the previous server had First Light created, then removed: its mark backed up, its folder not."""
    marks = listing(snapshot, posixpath.dirname(FIRST_LIGHT_MARKER))
    protos = listing(snapshot, PROTOS_DIR)
    if marks is None or protos is None:
        return False
    return FIRST_LIGHT_MARKER in marks and FIRST_LIGHT_DIR not in protos


def protos():
    folder = paths.system_path(PROTOS_DIR)
    if not folder.is_dir():
        return []
    return sorted(path.name for path in folder.iterdir() if path.is_dir() and PROTO_NAME.match(path.name))


def restore(ui, found):
    """Restores the snapshot the owner picks among found, in place. Returns its id."""
    ui.say("The backups of the bucket, the newest first:")
    for entry in found[:SHOWN_SNAPSHOTS]:
        ui.say(f"    {describe(entry)}")
    if len(found) > SHOWN_SNAPSHOTS:
        ui.say(f"    ... and {len(found) - SHOWN_SNAPSHOTS} older ones (sudo {BACKUP_COMMAND} restic snapshots)")
    snapshot = ui.ask("Snapshot to restore (its id, or latest)", default="latest", check=check_snapshot(found))
    ui.say("Restoring puts back the Protos, the configuration of Claude and the sessions of each Proto, over what this "
           "server holds now. The sessions of Claude stop meanwhile.")
    if not system.run(as_dev_in_its_manager("stop", "claude-rc@*")).ok:
        ui.say("The sessions of Claude did not all stop: the files they write may come out mixed.")
    system.run([BACKUP_COMMAND, "restore", snapshot], check=True, what=f"Restoring the snapshot {snapshot}")
    ui.say(f"The snapshot {snapshot} is restored: this server backs up from now on.")
    check_owners(ui)
    offer_first_light_removal(ui, snapshot)
    ui.say("Applying again the configuration of Claude and the CLI over what came back; the Nursery starts again...")
    release = paths.release_dir()
    apply.ensure_ansible(release)
    apply.run_playbook(release, config.read(), tags=TAGS)
    started = []
    for proto in protos():
        if system.run(as_dev_in_its_manager("enable", "--now", f"claude-rc@{proto}")).ok:
            started.append(proto)
        else:
            ui.say(f"The session of {proto} did not start: journalctl _SYSTEMD_USER_UNIT=claude-rc@{proto}.service "
                   "tells why.")
    if started:
        ui.say("The sessions of Claude run again: " + ", ".join(started) + ".")
    ui.say("Start each Proto from the Observatory: its Previews come back with it. A Proto with named Docker volumes: "
           "restore them first (docs/backup-and-restore.md).")
    return snapshot


def check_owners(ui):
    """restic restores numeric owners: the files of dev come back to another user where dev has another id here."""
    uid = finish.dev_uid()
    folder = paths.system_path(CLAUDE_DIR)
    if uid is None or not folder.exists() or str(folder.stat().st_uid) == str(uid):
        return
    ui.say(f"The restored files belong to another user id than dev's ({uid}): give them back to dev with")
    ui.say("    sudo chown -R dev:dev /home/dev/.claude /home/dev/.claude.json /home/dev/.config/nebula")
    ui.say("and, for the folders of the Protos, run nebula proto migrate as dev, which gives them to the root of the "
           "containers.")
    ui.pause("Press Enter once done.")


def offer_first_light_removal(ui, snapshot):
    if not paths.system_path(FIRST_LIGHT_DIR).is_dir() or not first_light_was_removed(snapshot):
        return
    ui.say("You had removed First Light, the example Proto, from the previous server; this installation created it "
           "again.")
    if not ui.confirm("Remove First Light again (its session of Claude, its containers, its folder)?", default=True):
        return
    result = system.run(finish.as_dev("nebula", "proto", "delete", finish.FIRST_LIGHT))
    if result.ok:
        ui.say("First Light is removed.")
    else:
        ui.say(f"First Light was not removed ({result.said()}): sudo -iu dev nebula proto delete first-light removes "
               "it.")
