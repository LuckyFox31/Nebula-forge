"""The backups, with restic, to a bucket of an S3-compatible storage (ADR 0014): proposed by the installation, which may
skip them, and the domain backups of sudo nebula configure.

The owner gives the bucket, its region and its keys; the password of the backups is generated for a new bucket, or the
one of a previous installation is typed for its bucket. Before anything is kept, the Forge reads the bucket with
restic, the secrets on its environment alone, never as arguments: a new bucket must be empty, a previous one must open
with its password. Then the settings go into the configuration of root alone.

A rebuilt server never backs up over the backups of a previous one before it is restored or declared new (ADR 0015):
nebula-backup refuses to, while the server is not marked in service. Once the backups are applied, the Forge reads
their state; when the bucket holds the backups of a previous server, the owner declares this server new (nebula-backup
start-fresh, the old backups then forgotten by the retention over the following days), or leaves it waiting for its
restoration: nothing is backed up until then, and the nightly backup fails, which alerts the phone.

    sudo nebula configure backups      sets up the backups, or replaces their settings
"""

import re
import secrets

from . import apply, config, paths, status, system
from .errors import ForgeError
from .interact import Secret

# The domain of sudo nebula configure (configure.py).
CONFIGURE = "backups"
CONFIGURE_HELP = "set up the backups to a bucket of an S3-compatible storage, or replace their settings"
CONFIGURE_TAGS = ("backup",)

SETTINGS = ("nebula_backup_repository", "nebula_backup_region", "nebula_backup_password",
            "nebula_backup_access_key_id", "nebula_backup_secret_access_key")
# What the backup role accepts.
REPOSITORY = re.compile(r"^s3:https://[^/\s]+/[^/\s]+\S*$")
MINIMUM_PASSWORD = 32
GENERATED_PASSWORD_BYTES = 36  # 48 characters
NO_REGION = "none"
# The exit codes of restic (0.17 and later).
RESTIC_NO_REPOSITORY = 10
RESTIC_WRONG_PASSWORD = 12
# Seconds restic has to read the bucket: a wrong endpoint answers nothing. READ_TIMEOUT_VARIABLE, for the tests alone.
READ_TIMEOUT = 120
READ_TIMEOUT_VARIABLE = "NEBULA_FORGE_BUCKET_READ_TIMEOUT"
# What nebula-backup state says (roles/backup/files/nebula-backup).
IN_SERVICE, NEW, AWAITING_RESTORE = "in-service", "new", "awaiting-restore"
BACKUP_COMMAND = "nebula-backup"
# The answer of the installation, in the resume state: what the owner decided for the backups of a previous server.
DECISION = "backups_previous_server"


def configured(settings):
    return "nebula_backup_repository" in settings


def check_repository(answer):
    value = answer.strip()
    if not REPOSITORY.match(value):
        raise ValueError("The bucket is written s3:https://<endpoint>/<bucket>, such as "
                         "s3:https://s3.gra.io.cloud.ovh.net/nebula-backups.")
    return value


def check_password(answer):
    if len(answer) < MINIMUM_PASSWORD:
        raise ValueError(f"The password of the backups of Nebula has {MINIMUM_PASSWORD} characters or more.")
    return answer


def check_region(answer):
    value = answer.strip()
    if value.lower() == NO_REGION:
        return ""
    if not re.match(r"^[a-z0-9-]{1,40}$", value):
        raise ValueError(f"A region is lowercase letters, digits and dashes, such as gra; {NO_REGION} for none.")
    return value


def restic_environment(settings):
    """The settings of restic, given on its environment: never as arguments (a secret is never an argument)."""
    environment = {
        "RESTIC_REPOSITORY": settings["nebula_backup_repository"],
        "RESTIC_PASSWORD": settings["nebula_backup_password"],
        "AWS_ACCESS_KEY_ID": settings["nebula_backup_access_key_id"],
        "AWS_SECRET_ACCESS_KEY": settings["nebula_backup_secret_access_key"],
    }
    if settings.get("nebula_backup_region"):
        environment["AWS_DEFAULT_REGION"] = settings["nebula_backup_region"]
    return environment


def masked(text, settings):
    for name in ("nebula_backup_password", "nebula_backup_access_key_id", "nebula_backup_secret_access_key"):
        if settings.get(name):
            text = text.replace(settings[name], "********")
    return text


def read_timeout():
    try:
        return float(paths.test_variable(READ_TIMEOUT_VARIABLE, READ_TIMEOUT))
    except ValueError:
        return float(READ_TIMEOUT)


def read_bucket(settings, say=None):
    """Reads the bucket with restic: "exists" when it holds backups that open with the password, "empty" when it holds
    none; otherwise a ForgeError says why, without a secret. say is told what takes long: the install of restic, which
    waits for another apt to end, then the reading, given up after READ_TIMEOUT."""
    say = say or (lambda text: None)
    if system.which("restic") is None:
        say("Installing restic... (when Ubuntu installs its own updates, this waits for them to end: up to "
            f"{system.APT_LOCK_MINUTES} minutes)")
        system.apt_install("restic")
    say("Reading the bucket...")
    timeout = read_timeout()
    result = system.run(["restic", "--no-cache", "cat", "config"], env=restic_environment(settings), timeout=timeout)
    if result.timed_out:
        raise ForgeError(f"the storage did not answer in {timeout:g} seconds: check its endpoint and its region")
    if result.ok:
        return "exists"
    if result.returncode == RESTIC_NO_REPOSITORY:
        return "empty"
    if result.returncode == RESTIC_WRONG_PASSWORD:
        raise ForgeError("the bucket holds backups that this password does not open")
    raise ForgeError(f"restic cannot read the bucket: {masked(result.said(), settings)}")


def ask_settings(ui):
    """Asks for the bucket, checks it, and returns its settings, with whether the password was generated, or None when
    the owner skips the backups."""
    ui.say("The backups go every night, encrypted on the server by restic, to a bucket of an S3-compatible storage "
           "(OVHcloud Object Storage, Scaleway, Backblaze B2, AWS S3...). Create the bucket and a key limited to it, "
           "with the console of the storage.")
    while True:
        settings = {
            "nebula_backup_repository": ui.ask("Bucket, as s3:https://<endpoint>/<bucket>", check=check_repository),
            "nebula_backup_region": ui.ask(f"Region of the storage (such as gra; {NO_REGION} for none)",
                                           default=NO_REGION, check=check_region),
            "nebula_backup_access_key_id": ui.secret("Access key of the bucket").reveal(),
            "nebula_backup_secret_access_key": ui.secret("Secret key of the bucket").reveal(),
        }
        previous = ui.confirm("Does this bucket hold the backups of a previous installation of Nebula?",
                              default=False)
        if previous:
            settings["nebula_backup_password"] = ui.secret("Password of the backups of that installation",
                                                           check=check_password).reveal()
        else:
            settings["nebula_backup_password"] = secrets.token_urlsafe(GENERATED_PASSWORD_BYTES)
        if not settings["nebula_backup_region"]:
            del settings["nebula_backup_region"]
        try:
            found = read_bucket(settings, say=ui.say)
            if previous and found == "empty":
                raise ForgeError("the bucket holds no backups of Nebula")
            if not previous and found == "exists":
                raise ForgeError("the bucket holds backups already")
        except ForgeError as error:
            ui.say(f"The bucket cannot be used: {error}.")
            if ui.confirm("Type the settings of the bucket again? (n: skip the backups)", default=True):
                continue
            return None
        return settings, not previous


def keep(ctx, settings):
    ctx.save_settings(**{name: settings.get(name) for name in SETTINGS})


def apply_backups():
    release = paths.release_dir()
    apply.ensure_ansible(release)
    apply.run_playbook(release, config.read(), tags=CONFIGURE_TAGS)


def backup_state():
    result = system.run([BACKUP_COMMAND, "state"])
    state = result.stdout.strip()
    if not result.ok or state not in (IN_SERVICE, NEW, AWAITING_RESTORE):
        raise ForgeError(f"{BACKUP_COMMAND} state cannot say whether this server may back up "
                         f"({result.said() or 'no answer'}): journalctl -u nebula-backup tells why")
    return state


def guard(ui, decided=None):
    """ADR 0015: when the bucket holds the backups of a previous server, this server backs up nothing until it is
    restored from them (restore.py), or declared new by the owner. Returns the decision: "restored", "fresh",
    "waiting", or None when there is none to take (the server is in service, or the bucket is empty)."""
    if backup_state() != AWAITING_RESTORE:
        return None
    if decided == "waiting":
        ui.say("The bucket holds the backups of a previous server: this server backs up nothing until it is restored "
               "from them.")
        return decided
    ui.say("The bucket holds the backups of a previous server. This server backs up nothing until it is restored from "
           "them, or declared new: its first backup, of an empty server, would become the latest one, and the "
           "retention would forget the old ones (ADR 0015).")
    from . import restore

    found = restore.snapshots()
    if found and ui.confirm("Restore one of these backups on this server now? (n: other choices)", default=True):
        restore.restore(ui, found)
        return "restored"
    if ui.confirm("Declare this server new, and give up the backups of the previous one? The retention forgets them "
                  "over the following days. (n: keep them, for a restoration)", default=False):
        system.run([BACKUP_COMMAND, "start-fresh"], check=True, what="Declaring this server new to the backups")
        ui.say("This server is declared new: it backs up from tonight on.")
        return "fresh"
    ui.say("The backups of the previous server are kept: this server backs up nothing until it is restored from them, "
           "and the nightly backup fails, which alerts your phone. sudo nebula configure backups asks again, and "
           "restores them.")
    return "waiting"


# The installation: asked by the step finish (finish.py), which applies the roles, then calls guard().

def offer(ctx):
    """Proposes the backups, unless they are set up or the owner skipped them. Returns whether a password of the
    backups was generated now, to be shown once at the end."""
    if configured(ctx.settings) or ctx.remembered("backups") == "skipped":
        return False
    ui = ctx.ui
    if not ui.confirm("Set up the backups now? (n: later, with sudo nebula configure backups)", default=True):
        ctx.remember("backups", "skipped")
        ui.say("The backups are skipped: the Inbox of the Observatory reminds them.")
        return False
    asked = ask_settings(ui)
    if asked is None:
        ctx.remember("backups", "skipped")
        ui.say("The backups are skipped: sudo nebula configure backups sets them up later.")
        return False
    settings, generated = asked
    keep(ctx, settings)
    ui.say("The backups are set up: the server backs up every night, once the base is applied.")
    return generated


# The domain backups of sudo nebula configure.

def configure_arguments(parser):
    pass


def configure(ctx, arguments):
    ui = ctx.ui
    if configured(ctx.settings):
        ui.say(f"The backups are set up, to {ctx.setting('nebula_backup_repository')}.")
        guard(ui)
        if not ui.confirm("Replace the settings of the backups?", default=False):
            ui.say("Nothing else was changed.")
            return
    asked = ask_settings(ui)
    if asked is None:
        ui.say("Nothing was changed.")
        return
    settings, generated = asked
    if generated:
        # Shown before it is kept: without it, the backups cannot be read on another server.
        password = Secret(settings["nebula_backup_password"])
        ui.say()
        ui.say("The password of the backups: without it, nobody reads them, nor restores them on a rebuilt server. It "
               "is shown once, then erased from the screen. Keep it in your password manager, apart from the server.")
        ui.say()
        ui.say(f"    {password.reveal()}")
        ui.say()
        ui.pause("Press Enter once it is kept: the screen is then erased.")
        ui.clear_screen()
        del password
    keep(ctx, settings)
    ui.say("Applying the backups...")
    apply_backups()
    status.note_base_parts(ctx.settings)
    guard(ui)
    ui.say("Done: the server backs up every night.")
