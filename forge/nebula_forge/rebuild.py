"""Rebuilding a server from its Recovery Kit: a step of nebula install, right after the checks of the server (#253).

The Forge asks whether the owner has a Recovery Kit (recovery.py). With one, copied to this server (scp, while SSH is
still public), and its passphrase, typed without echo, it takes back the whole configuration but what belonged to the
previous server itself: the later steps then ask only what a kit cannot hold, the Devices (their private keys were never
kept), the administrator token of Cloudflare (never kept) and the login of Claude; the tunnel, the limited tokens, the
passwords (as their digests), the alerts and the backups come back as they were. The keys of the GitHub Apps wait for
the base of the server (recovery.place_staged, from the step finish).

A kit that does not open (a wrong passphrase, a file damaged or cut, another file) changes nothing: the passphrase is
asked again, or the owner goes on without a kit. Without a kit, the installation asks everything; the backups of a
previous installation are restored at its end all the same, with the bucket, its keys and the password of the backups
(the step finish, then backups.guard).
"""

import pathlib

from . import recovery
from .errors import ForgeError
from .interact import Secret

NAME = "rebuild"
TITLE = "Recovery Kit"
EXPLANATION = (
    "The Forge asks whether you rebuild a server of Nebula from its Recovery Kit, and takes its configuration back from "
    "it if so."
)
ATTEMPTS = 3
# Answers of the step, in the resume state.
HAS_KIT = "has_kit"
IMPORTED = "imported_from"  # the date of export of the kit taken, once its configuration is written


def found_kits(ctx):
    """The kits the owner copied into his home, the newest first."""
    from . import preflight

    user = ctx.facts.get("user")
    home = preflight.home_of(user) if user else None
    if not home:
        return []
    kits = [path for path in pathlib.Path(home).glob(f"{recovery.KIT_PREFIX}*{recovery.KIT_SUFFIX}") if path.is_file()]
    return sorted(kits, key=lambda path: path.stat().st_mtime, reverse=True)


def started_without_kit(ctx):
    """Whether the installation went past this question already, without a kit (begun by an earlier release)."""
    later = [name for name in ctx.state.steps if name not in ("install", "preflight", NAME)]
    return bool(later) or bool(ctx.settings)


def check_path(answer):
    path = pathlib.Path(answer.strip()).expanduser()
    if not path.is_file():
        raise ValueError(f"No file at {path}: copy the Recovery Kit to this server first (scp), then give its path.")
    return str(path)


def run(ctx):
    ui = ctx.ui
    if ctx.remembered(IMPORTED):
        ui.say(f"The configuration of the Recovery Kit exported at {ctx.remembered(IMPORTED)} is taken back.")
        return
    if started_without_kit(ctx):
        ui.say("This installation began without a Recovery Kit: it goes on without one.")
        return
    if not ctx.confirm(HAS_KIT, "Do you rebuild a server of Nebula from its Recovery Kit? (n: a new installation; "
                                "the backups of a previous one are still proposed at the end)", default=False):
        ui.say("A new installation: every setting is asked. A bucket that holds the backups of a previous installation "
               "is restored at the end, with its keys and the password of the backups.")
        return
    ui.say("Turn the previous server off first, if it still runs: both would serve the same tunnel of Cloudflare.")
    ui.say("Copy the Recovery Kit to this server from your Device, while SSH is still open to the public, such as:")
    ui.say(f"    scp {recovery.KIT_PREFIX}<domain>-<date>{recovery.KIT_SUFFIX} {ctx.facts.get('user') or 'you'}@"
           "<address of this server>:")
    kits = found_kits(ctx)
    while True:
        path = ui.ask("Path of the Recovery Kit on this server", default=str(kits[0]) if kits else None,
                      check=check_path)
        document = open_kit(ui, path)
        if document is not None:
            break
        if not ui.confirm("Give the path of another Recovery Kit? (n: go on without one)", default=True):
            ctx.remember(HAS_KIT, False)
            ui.say("A new installation, then: every setting is asked.")
            return
    take_back(ctx, document)


def open_kit(ui, path):
    """The document of the kit at path, once a passphrase opens it; None when it does not open."""
    for attempt in range(1, ATTEMPTS + 1):
        phrase = ui.secret("Passphrase of the Recovery Kit")
        try:
            return recovery.read_kit(path, Secret(recovery.normalized_phrase(phrase.reveal())))
        except recovery.KitRefused as error:
            ui.say(f"The Recovery Kit does not open: {error}. Nothing was changed.")
            if "passphrase" not in str(error):
                return None
        finally:
            del phrase
    return None


def take_back(ctx, document):
    ui = ctx.ui
    settings = recovery.settings_to_restore(document)
    if not settings.get("nebula_domain"):
        raise ForgeError("this Recovery Kit holds no domain: it is not the kit of an installation of Nebula")
    recovery.stage_keys(document)
    ctx.save_settings(**settings)
    ctx.remember(IMPORTED, document["exported_at"])
    version = document.get("version") or "an unknown version"
    ui.say(f"The configuration of {settings['nebula_domain']} is taken back from the Recovery Kit exported at "
           f"{document['exported_at']} by Nebula {version}.")
    ui.say("Asked again, since a kit never holds them: your Devices, which get new keys; the administrator token of "
           "Cloudflare; the login of Claude. The passwords of the Observatory and of code-server stay those of the "
           "previous server.")
