"""The Recovery Kit: one encrypted file that holds the whole configuration of the installation and its secrets, to rebuild
the server from it (ADR 0038, #253). It replaced the private configuration repository of the Mac (ADR 0038).

    sudo nebula export      makes a new Recovery Kit, with a new passphrase, for a Device to download

What it holds, as JSON, encrypted:

    {"nebula_recovery_kit": 1,
     "exported_at": "...Z",                when it was made
     "version": "1.0.0",                   the version of Nebula that made it
     "config_changed_at": "...Z",          the date of the configuration it holds (forge_changed_at)
     "settings": {...},                    every setting of /etc/nebula/forge/config.json, secrets included: the
                                           digests of the passwords of the Observatory and of code-server alone
     "github_app_key": "-----BEGIN...",    the key of the GitHub App of the organization of the Protos where the server
                                           holds it outside the configuration, /etc/nebula/github-app.pem (a server
                                           whose configuration lost nebula_github_app_private_key); absent otherwise
     "connection_keys": {"<id>": "..."},   the key of each GitHub App of ~dev/.config/nebula/connection-keys (ADR 0035),
                                           the organization of the Protos among them (#251): never in the backups
     "connections": {"<id>": {...}}}       the entry of ~dev/.config/nebula/connections.json of each key the kit holds
                                           (its account, its App...): without it the CLI knows no connection, and the
                                           key put back would serve nothing on a server whose backups are not restored

The encryption is OpenPGP, by GnuPG (gpg, installed by apt when the server lacks it): symmetric, AES-256, the
passphrase stretched by the iterated and salted S2K of OpenPGP (SHA-512, the highest count), the message integrity
protected (MDC: GnuPG refuses a message changed or cut), ASCII armored. The Forge writes no cryptography of its own. The
passphrase goes to gpg on a pipe of its own (--passphrase-fd), the clear text on its standard input, the encrypted
text comes back on its standard output: neither is ever an argument of a process, a variable of its environment, or a
file. gpg runs with an empty home of its own, removed at once, without its agent (--no-autostart, --no-symkey-cache).
On any other computer, the kit opens by hand with:

    gpg --decrypt nebula-recovery-kit-<domain>-<date>.asc

The passphrase is generated (30 letters and digits, about 148 bits), shown once with the kit, then erased from the
screen; the server never keeps it. The kit itself is written for ops alone (0600) in its home, which no backup holds:
the owner copies it to a Device through WireGuard (scp ops@10.8.0.1:<name> .), then the Forge removes it from the
server once he says it is downloaded. Only then is the export noted in /etc/nebula/forge-status.json, with the date of
the configuration it holds and the fingerprint of the GitHub connections it holds (connections_fingerprint: their ids
and Apps, never a key): the Observatory asks for a new one once the configuration changed, or a connection was added,
connected again by another App, or removed since (status.py, observatory/server/recovery-kit.ts).

A server rebuilt from a kit (rebuild.py) takes its settings back but those of the previous server itself (its address,
its initial user and the SSH keys it authorized, its Devices and the WireGuard key they knew): those are asked again,
with the administrator token of Cloudflare and the login of Claude, which a kit never holds. The keys of the GitHub Apps
wait, root alone, in /etc/nebula/forge/recovery-files.json until the base of the server exists (the user dev, its
home): the step finish puts them back with their owners and modes (place_staged), with the entries of their connections
in connections.json (an entry already there is kept as it is), then removes that file. A backup restored afterwards
(restore.py) puts back its own connections.json over them: it knows more, and wins.
"""

import datetime
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import tempfile

from . import config, files, network, paths, status, system
from .errors import ForgeError
from .interact import Secret

FORMAT = 1
FORMAT_KEY = "nebula_recovery_kit"
# Where the owner downloads the kit from, through WireGuard: the one user that opens an SSH session (#248).
OPS = "ops"
DEV = "dev"
SERVER_ADDRESS = network.SERVER_ADDRESS
KIT_PREFIX = "nebula-recovery-kit-"
KIT_SUFFIX = ".asc"
# The passphrase: groups of letters and digits that cannot be read one for another (no 0/o, 1/l/i).
PHRASE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
PHRASE_GROUPS, PHRASE_GROUP_LENGTH = 6, 5
PHRASE = re.compile(rf"^[{PHRASE_ALPHABET}]{{{PHRASE_GROUP_LENGTH}}}(-[{PHRASE_ALPHABET}]{{{PHRASE_GROUP_LENGTH}}}){{{PHRASE_GROUPS - 1}}}$")
# The keys of the GitHub Apps of the server (ADR 0028, 0035).
GITHUB_APP_KEY = "/etc/nebula/github-app.pem"
CONNECTION_KEYS = "/home/dev/.config/nebula/connection-keys"
CONNECTIONS = "/home/dev/.config/nebula/connections.json"
CONNECTION_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PRIVATE_KEY = re.compile(r"-----BEGIN (RSA |EC )?PRIVATE KEY-----")
# The settings of the previous server itself, never taken from a kit: asked again on the new one.
OF_THE_PREVIOUS_SERVER = (
    "nebula_public_ip",  # the address of the new server (devices.py)
    "nebula_initial_user",  # the user of its host, deleted at the end of the switch of SSH (ssh_switch.py)
    "nebula_ops_ssh_keys",  # the keys that user authorizes, shown and confirmed again (ssh_switch.py)
    "nebula_devices",  # the private keys of the Devices were never kept: each Device is added again (ADR 0039)
    "nebula_wireguard_server_private_key",  # a new one for the new Devices
)
GPG_ENCRYPT = ("--symmetric", "--armor", "--cipher-algo", "AES256", "--s2k-mode", "3", "--s2k-digest-algo", "SHA512",
               "--s2k-count", "65011712", "--compress-algo", "none")
GPG_DECRYPT = ("--decrypt",)
MAXIMUM_SIZE = 4 * 1024 * 1024


class KitRefused(ForgeError):
    """A Recovery Kit that cannot be opened, or is not one: nothing was changed."""


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# The passphrase.

def generate_phrase():
    groups = ("".join(secrets.choice(PHRASE_ALPHABET) for _ in range(PHRASE_GROUP_LENGTH))
              for _ in range(PHRASE_GROUPS))
    return Secret("-".join(groups))


def normalized_phrase(typed):
    """The passphrase as generated, from what the owner typed: case, spaces and dashes as he likes."""
    letters = re.sub(r"[\s-]", "", typed.lower())
    if len(letters) == PHRASE_GROUPS * PHRASE_GROUP_LENGTH and all(letter in PHRASE_ALPHABET for letter in letters):
        return "-".join(letters[index:index + PHRASE_GROUP_LENGTH]
                        for index in range(0, len(letters), PHRASE_GROUP_LENGTH))
    return typed.strip()


# GnuPG.

def ensure_gpg():
    if system.which("gpg") is None:
        system.apt_install("gpg")


def gpg(arguments, data, phrase):
    """Runs gpg on data (bytes) with the passphrase on a pipe of its own; returns (exit code, output, status lines)."""
    ensure_gpg()
    home = pathlib.Path(tempfile.mkdtemp(prefix="nebula-forge-gpg-"))
    reading, writing = os.pipe()
    try:
        os.write(writing, phrase.reveal().encode() + b"\n")
        os.close(writing)
        writing = None
        argv = ["gpg", "--homedir", str(home), "--batch", "--no-tty", "--quiet", "--no-autostart",
                "--no-symkey-cache", "--pinentry-mode", "loopback", "--passphrase-fd", str(reading),
                "--status-fd", "2", *arguments]
        environment = {**os.environ, "LC_ALL": "C", "LANG": "C"}
        try:
            completed = subprocess.run(argv, input=data, capture_output=True, pass_fds=(reading,), env=environment)
        except FileNotFoundError:
            raise ForgeError("gpg cannot be run: install it with sudo apt install gpg, then run the same command "
                             "again") from None
    finally:
        if writing is not None:
            os.close(writing)
        os.close(reading)
        shutil.rmtree(home, ignore_errors=True)
    said = completed.stderr.decode(errors="replace")
    return completed.returncode, completed.stdout, said


def encrypt(document, phrase, comment):
    code, output, said = gpg([*GPG_ENCRYPT, "--comment", comment, "--output", "-"],
                             json.dumps(document, indent=2).encode(), phrase)
    if code != 0 or not output.startswith(b"-----BEGIN PGP MESSAGE-----"):
        raise ForgeError(f"gpg could not encrypt the Recovery Kit: {last_words(said)}")
    return output


def decrypt(data, phrase):
    """The document of a kit; KitRefused when the passphrase is wrong, the file changed, cut, or not a kit."""
    if len(data) > MAXIMUM_SIZE:
        raise KitRefused("this file is too large to be a Recovery Kit")
    code, output, said = gpg(list(GPG_DECRYPT), data, phrase)
    statuses = {line.split()[1] for line in said.splitlines() if line.startswith("[GNUPG:] ") and len(line.split()) > 1}
    # Opened only when gpg decrypted an encrypted message whose integrity it checked: a message stored without
    # encryption (gpg --store) decrypts without DECRYPTION_OKAY, and is refused.
    if code != 0 or "DECRYPTION_OKAY" not in statuses or "END_DECRYPTION" not in statuses:
        if "BAD_PASSPHRASE" in said or "Bad session key" in said:
            raise KitRefused("the passphrase does not open this Recovery Kit")
        raise KitRefused("this file is not a Recovery Kit that opens: it is damaged, cut, or another file")
    try:
        document = json.loads(output)
    except ValueError:
        raise KitRefused("this file opens, but holds no Recovery Kit of Nebula") from None
    return check_document(document)


def last_words(said):
    lines = [line for line in said.splitlines() if not line.startswith("[GNUPG:]")]
    return " ".join(" ".join(lines).split())[-300:] or "no message"


# What a kit holds.

def connection_keys_dir():
    return paths.system_path(CONNECTION_KEYS)


def github_app_key_file():
    return paths.system_path(GITHUB_APP_KEY)


def connections_file():
    return paths.system_path(CONNECTIONS)


def read_connections():
    """The state of the GitHub connections the CLI keeps ({"connections", "disconnected", "requests"}); empty when there
    is none. ForgeError when it cannot be read: a kit without the entries of its keys would not reconnect them."""
    path = connections_file()
    try:
        state = json.loads(path.read_text())
    except FileNotFoundError:
        return {"connections": {}, "disconnected": {}, "requests": {}}
    except (OSError, ValueError) as error:
        raise ForgeError(f"the GitHub connections, {CONNECTIONS}, cannot be read ({error}): a Recovery Kit without them "
                         "would not connect them again; fix the file, or connect them again, then run the same command "
                         "again") from None
    if not isinstance(state, dict) or not isinstance(state.get("connections", {}), dict):
        raise ForgeError(f"the GitHub connections, {CONNECTIONS}, are not a state of the CLI nebula")
    state.setdefault("connections", {})
    return state


def connections_fingerprint(keys, entries):
    """What the kit holds of the GitHub connections, without a secret: the SHA-256 of the ids of its keys, each with the
    App of its entry, in order. The Observatory computes the same from the server as it is
    (observatory/server/recovery-kit.ts): one connection added, connected again by another App, or removed since the
    export, and the kit is stale."""
    held = sorted([name, str(entries[name]["app_id"]) if isinstance(entries.get(name), dict)
                   and entries[name].get("app_id") is not None else None] for name in keys)
    return hashlib.sha256(json.dumps(held, separators=(",", ":")).encode()).hexdigest()


def kit_fingerprint(document):
    return connections_fingerprint(document.get("connection_keys", {}), document.get("connections", {}))


def read_keys(settings):
    """The keys of the GitHub Apps the server holds outside the configuration, with the entries of their connections."""
    held = {}
    legacy = github_app_key_file()
    if legacy.is_file() and not settings.get("nebula_github_app_private_key"):
        held["github_app_key"] = legacy.read_text()
    folder = connection_keys_dir()
    keys = {}
    if folder.is_dir():
        for path in sorted(folder.glob("*.pem")):
            if path.is_file() and CONNECTION_ID.match(path.stem):
                keys[path.stem] = path.read_text()
    if keys:
        held["connection_keys"] = keys
        entries = read_connections()["connections"]
        known = {name: entries[name] for name in keys if isinstance(entries.get(name), dict)}
        if known:
            held["connections"] = known
    return held


def kit_document(configuration):
    return {
        FORMAT_KEY: FORMAT,
        "exported_at": now(),
        "version": installed_version(),
        "config_changed_at": configuration.changed_at,
        "settings": dict(configuration.settings),
        **read_keys(configuration.settings),
    }


def installed_version():
    try:
        return paths.version_file().read_text().strip() or None
    except OSError:
        try:
            return (paths.release_dir() / "VERSION").read_text().strip() or None
        except OSError:
            return None


def check_document(document):
    if not isinstance(document, dict) or document.get(FORMAT_KEY) is None:
        raise KitRefused("this file opens, but holds no Recovery Kit of Nebula")
    if document[FORMAT_KEY] != FORMAT:
        if isinstance(document[FORMAT_KEY], int) and document[FORMAT_KEY] > FORMAT:
            raise KitRefused("this Recovery Kit was made by a newer Nebula: install that version, or a newer one")
        raise KitRefused("this Recovery Kit is in a format this Forge does not know")
    settings = document.get("settings")
    try:
        config.validate(settings)
    except ForgeError as error:
        raise KitRefused(f"this Recovery Kit holds a configuration this Forge refuses: {error}") from None
    for name in ("exported_at", "config_changed_at"):
        if not isinstance(document.get(name), str):
            raise KitRefused(f"this Recovery Kit lacks {name}")
    legacy = document.get("github_app_key")
    if legacy is not None and (not isinstance(legacy, str) or not PRIVATE_KEY.search(legacy)):
        raise KitRefused("the key of the GitHub App in this Recovery Kit is not a private key")
    keys = document.get("connection_keys", {})
    if not isinstance(keys, dict) or not all(
            isinstance(name, str) and CONNECTION_ID.match(name) and isinstance(key, str) and PRIVATE_KEY.search(key)
            for name, key in keys.items()):
        raise KitRefused("the keys of the GitHub connections in this Recovery Kit are not private keys")
    entries = document.get("connections", {})
    if not isinstance(entries, dict) or not all(
            name in keys and isinstance(entry, dict) for name, entry in entries.items()):
        raise KitRefused("the GitHub connections in this Recovery Kit are not those of its keys")
    return document


def settings_to_restore(document):
    """The settings of a kit a new server takes back: all but those of the previous server itself."""
    return {name: value for name, value in document["settings"].items() if name not in OF_THE_PREVIOUS_SERVER}


def file_name(settings, exported_at):
    domain = re.sub(r"[^a-z0-9.-]", "", settings.get("nebula_domain", "nebula").lower()) or "nebula"
    return f"{KIT_PREFIX}{domain}-{exported_at[:10]}{KIT_SUFFIX}"


# The kit on the server, for a Device to download.

def user_entry(user):
    """(uid, gid, home) of a user of the server, or None."""
    result = system.run(["getent", "passwd", user])
    fields = result.stdout.strip().split(":")
    if not result.ok or len(fields) < 7 or not fields[2].isdigit() or not fields[3].isdigit():
        return None
    return int(fields[2]), int(fields[3]), pathlib.Path(fields[5])


def place_for_download(name, data):
    """Writes the kit in the home of ops, for ops alone, removing an older one; returns its path."""
    entry = user_entry(OPS)
    if entry is None:
        raise ForgeError(f"the user {OPS} does not exist: the Recovery Kit has no place to be downloaded from; the "
                         "base of the server is not applied")
    uid, gid, home = entry
    if not home.is_dir():
        raise ForgeError(f"the home of {OPS}, {home}, does not exist: the base of the server is not applied")
    remove_downloads(home)
    path = home / name
    files.write_file(path, data, 0o600, owner=(uid, gid))
    return path


def remove_downloads(home=None):
    """Removes every kit left in the home of ops for a download."""
    if home is None:
        entry = user_entry(OPS)
        if entry is None:
            return []
        home = entry[2]
    removed = []
    for path in pathlib.Path(home).glob(f"{KIT_PREFIX}*{KIT_SUFFIX}"):
        path.unlink(missing_ok=True)
        removed.append(path)
    return removed


class Made:
    """A Recovery Kit made, waiting on the server to be downloaded: its path, its passphrase (in memory alone), the
    configuration it holds and the fingerprint of its GitHub connections."""

    def __init__(self, path, phrase, configuration, fingerprint):
        self.path = path
        self.phrase = phrase
        self.configuration = configuration
        self.fingerprint = fingerprint


def make(ui):
    """Makes a Recovery Kit of the configuration as it is now, with a new passphrase, and writes it for ops alone."""
    configuration = config.read()
    document = kit_document(configuration)
    phrase = generate_phrase()
    name = file_name(configuration.settings, document["exported_at"])
    ui.say("Encrypting the Recovery Kit...")
    data = encrypt(document, phrase, f"Nebula Recovery Kit, exported {document['exported_at']}")
    fingerprint = kit_fingerprint(document)
    del document
    return Made(place_for_download(name, data), phrase, configuration, fingerprint)


def export(ui):
    """sudo nebula export: a new kit, shown with its passphrase once, the screen then erased, and the kit removed from
    the server once the owner says it is downloaded. Returns whether it was."""
    made = make(ui)
    show_kit(ui, made.path, made.phrase)
    ui.say()
    ui.pause("Press Enter once the Recovery Kit is downloaded and its passphrase kept: the screen is then erased.")
    ui.clear_screen()
    made.phrase = None
    return downloaded(ui, made)


def show_kit(ui, path, phrase):
    """What sudo nebula export shows once: the passphrase, then how to download the kit."""
    ui.say()
    ui.say("The passphrase of the new Recovery Kit, shown once, kept nowhere on the server: without it, nobody opens "
           "the kit, you neither.")
    ui.say()
    ui.say(f"    {phrase.reveal()}")
    show_download(ui, path)


def show_download(ui, path):
    ui.say()
    ui.say("The Recovery Kit holds the whole configuration of this server and its secrets, encrypted: with it and its "
           "passphrase, sudo nebula install rebuilds this server on a new one. Download it now, from a terminal of a "
           "Device, through WireGuard:")
    ui.say()
    ui.say(f"    scp {OPS}@{SERVER_ADDRESS}:{path.name} .")
    ui.say()
    ui.say(f"Keep the file and its passphrase apart from the server, in your password manager. On any computer, gpg "
           f"opens it: gpg --decrypt {path.name}")


def downloaded(ui, made):
    """After the screen was erased: removes the kit from the server once the owner downloaded it, and notes the export
    for the Observatory. A kit not downloaded stays, and the export is not noted."""
    path = made.path
    if ui.confirm(f"Did you download {path.name} to a Device, and keep its passphrase?", default=None):
        path.unlink(missing_ok=True)
        note_export(made.configuration, made.fingerprint)
        ui.say("The Recovery Kit is removed from the server. sudo nebula export makes a new one, with a new passphrase, "
               "when the configuration changes: the Inbox of the Observatory says when.")
        return True
    ui.say(f"The Recovery Kit stays at {path}, for ops alone, until you download it: sudo nebula export makes a new "
           "one, with a new passphrase, and removes it. The Inbox of the Observatory reminds it.")
    return False


def note_export(configuration, fingerprint):
    status.update(config_changed_at=configuration.changed_at,
                  recovery_kit={"exported_at": now(), "config_changed_at": configuration.changed_at,
                                "connections_fingerprint": fingerprint})


# A kit given to a new server (rebuild.py).

def read_kit(path, phrase):
    try:
        data = pathlib.Path(path).read_bytes()
    except OSError as error:
        raise KitRefused(f"{path} cannot be read: {error.strerror or error}") from None
    return decrypt(data, phrase)


def staging_file():
    return paths.config_file().parent / "recovery-files.json"


def stage_keys(document):
    """Keeps the keys of the GitHub Apps of a kit, root alone, until the base of the server exists."""
    keys = {name: document[name] for name in ("github_app_key", "connection_keys", "connections") if document.get(name)}
    if keys:
        files.write_private(staging_file(), json.dumps(keys, indent=2) + "\n")
    return keys


def staged():
    path = staging_file()
    if not path.is_file():
        return {}
    files.check_private(path)
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ForgeError(f"{path} is unreadable: {error}") from None


def place_staged(ui):
    """Puts back the keys of the GitHub Apps a kit brought, with the owners and the modes of the roles, then removes
    them from the configuration folder. A key already there is kept as it is. Run once the base is applied."""
    keys = staged()
    if not keys:
        return []
    dev = user_entry(DEV)
    if dev is None:
        raise ForgeError(f"the user {DEV} does not exist: the base of the server is not applied")
    uid, gid, _ = dev
    placed = []
    legacy = keys.get("github_app_key")
    if legacy:
        # As the role nebula_cli writes it: root, group dev, 0640 (ADR 0028).
        path = github_app_key_file()
        if _place(path, legacy, 0o640, 0, gid, folder_mode=None):
            placed.append(str(GITHUB_APP_KEY))
    folder = connection_keys_dir()
    for name, key in sorted(keys.get("connection_keys", {}).items()):
        # As the CLI keeps them: dev, 0600, in a folder 0700 (ADR 0035).
        if _place(folder / f"{name}.pem", key, 0o600, uid, gid, folder_mode=0o700):
            placed.append(f"{CONNECTION_KEYS}/{name}.pem")
    if _place_connections(keys.get("connections", {}), uid, gid):
        placed.append(CONNECTIONS)
    staging_file().unlink(missing_ok=True)
    if placed:
        ui.say("The keys of the GitHub Apps from the Recovery Kit are back in place: " + ", ".join(placed) + ".")
    return placed


def _place(path, text, mode, uid, gid, folder_mode):
    if path.exists():
        return False
    if folder_mode is not None:
        _make_folders(path.parent, folder_mode, uid, gid)
    files.write_file(path, text, mode, owner=(uid, gid))
    return True


def _place_connections(entries, uid, gid):
    """Adds the entries of the connections a kit brought to connections.json, as the CLI keeps it (dev, 0600); an
    entry of the same id already there, connected or disconnected, is kept as it is, and a file that cannot be read is
    left alone. Returns whether something was added."""
    if not entries:
        return False
    path = connections_file()
    if path.exists():
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            return False
        if not isinstance(state, dict) or not isinstance(state.get("connections"), dict):
            return False
    else:
        state = {"connections": {}, "disconnected": {}, "requests": {}}
        _make_folders(path.parent, 0o700, uid, gid)
    taken = set(state["connections"]) | set(state.get("disconnected") or {})
    added = {name: entry for name, entry in sorted(entries.items()) if name not in taken}
    if not added:
        return False
    state["connections"].update(added)
    files.write_file(path, json.dumps(state, indent=2) + "\n", 0o600, owner=(uid, gid))
    return True


def _make_folders(folder, mode, uid, gid):
    """The folders missing on the way (~/.config/nebula/connection-keys), dev's, for dev alone."""
    missing = [each for each in (folder, *folder.parents) if not each.exists()]
    for each in reversed(missing):
        each.mkdir(mode=mode)
        files.give_to(each, uid, gid)


# sudo nebula export.

def add_parser(commands):
    commands.add_parser(
        "export", help="make a new Recovery Kit, for a Device to download",
        description="Make a new Recovery Kit: the whole configuration of this server and its secrets, in one file "
        "encrypted with a new passphrase, shown once and kept nowhere on the server. Download it to a Device through "
        "WireGuard; the server removes it once you say it is downloaded.",
    )


def export_command(ui=None):
    from . import install
    from .interact import Terminal
    from .state import DONE, State

    ui = ui or Terminal()
    state = State()
    with state.lock():
        if state.status(install.INSTALL) not in (None, DONE) or not install.installed(state):
            raise ForgeError("Nebula is not installed on this server, or its installation is in progress: the "
                             "installation makes the Recovery Kit at its end; nothing was changed")
        export(ui)
