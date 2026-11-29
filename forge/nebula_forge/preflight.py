"""The first step of nebula install: the checks of the server before any change, and the corrections it accepts.

Blocking: Ubuntu 26.04 LTS, root, an SSH session opened with a key, at least one key authorized for its user, and a
fresh server (no Docker, nothing listening on the TCP ports 80 and 443). Each refusal says what is missing and how to
fix it, and nothing is changed. Once they pass, the installation has started: a Forge taken up again never checks
again that the server is fresh, since the installation itself makes it no longer so.

Then the corrections the Forge can make, listed first, each applied only once the owner agreed:

    security    SSH accepts passwords; root may open an SSH session; no firewall. Refusing one stops the installation.
    optional    the clock is not synchronized. Refusing it changes nothing else.

SSH is never reloaded before sshd -t accepts its whole configuration; a configuration it refuses is put back as it
was. The firewall is turned on with the SSH port open to all: SSH closes to the public only at the switch to WireGuard,
once a connection through the tunnel is seen (#248).
"""

import dataclasses
import json
import os
import re

from . import files, network, paths, system
from .errors import ForgeError

NAME = "preflight"
TITLE = "Checks of the server"
EXPLANATION = (
    "The Forge checks that this server can receive Nebula and proposes to fix what it can, before it changes "
    "anything else."
)

UBUNTU_ID, UBUNTU_VERSION = "ubuntu", "26.04"
WEB_PORTS = (80, 443)
SSHD_PROGRAMS = ("sshd", "sshd-session", "sshd-auth")
ACCEPTED = re.compile(r"Accepted (?P<method>\S+) for (?P<user>\S+) from (?P<address>\S+) port (?P<port>\d+)")
# The file of the security role (roles/security/templates/00-nebula.conf.j2): the corrections are written there, and
# the role replaces it with the whole configuration of Nebula. sshd keeps the first value it reads: 00 comes first.
SSHD_FILE = "00-nebula.conf"
SSHD_HEADER = (
    "# Written by nebula install before the installation; the role security of Nebula replaces it\n"
)
UFW_COMMENT = "nebula-forge: public SSH until the switch to WireGuard"
FACTS_VARIABLE = "NEBULA_FORGE_SESSION_FACTS"


# The SSH session the owner runs the Forge from.

def ssh_session_facts():
    """How the SSH session the Forge runs in was opened: {"ssh": bool, "user", "method", "from"}. Read in the session
    of the owner, before the installation moves into its own: the processes above the Forge, up to sshd, and the line
    "Accepted <method> for <user> from <address>" sshd wrote in the journal."""
    table = {}
    listing = system.run(["ps", "-eo", "pid=,ppid=,comm="])
    for line in listing.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), parts[2].strip())
    sshd, pid, seen = [], os.getpid(), set()
    while pid in table and pid not in seen and pid > 1:
        seen.add(pid)
        parent, program = table[pid]
        if program in SSHD_PROGRAMS:
            sshd.append(pid)
        pid = parent
    if not sshd:
        return {"ssh": False}
    facts = {"ssh": True, "user": None, "method": None, "from": None}
    journal = system.run(["journalctl", "--no-pager", "--quiet", "--output=cat", *(f"_PID={pid}" for pid in sshd)])
    for line in journal.stdout.splitlines():
        match = ACCEPTED.search(line)
        if match:
            facts.update(user=match["user"], method=match["method"], **{"from": match["address"]})
    return facts


def facts_from_environment():
    """The facts read by the command of the owner, given to the session of the installation."""
    try:
        facts = json.loads(os.environ.get(FACTS_VARIABLE) or "{}")
    except ValueError:
        facts = {}
    return facts if isinstance(facts, dict) else {}


# What sshd and the system say.

def sshd_settings():
    """The effective configuration of sshd (sshd -T), lowercase keys; a key given several times keeps each value."""
    result = system.run(["sshd", "-T"])
    if not result.ok:
        raise ForgeError(f"sshd -T cannot read the configuration of SSH: {result.said()}; fix it, then run again")
    settings = {}
    for line in result.stdout.splitlines():
        key, _, value = line.strip().partition(" ")
        if key:
            settings.setdefault(key.lower(), []).append(value.strip())
    return settings


def first(settings, key, default=""):
    return (settings.get(key) or [default])[0].lower()


def home_of(user):
    result = system.run(["getent", "passwd", user])
    fields = result.stdout.strip().split(":")
    return fields[5] if result.ok and len(fields) >= 7 else None


def authorized_key_files(settings, user, home):
    found = []
    for value in settings.get("authorizedkeysfile", [".ssh/authorized_keys"]):
        for pattern in value.split():
            if pattern.lower() == "none":
                continue
            path = pattern.replace("%%", "\0").replace("%h", home).replace("%u", user).replace("%U", "")
            path = path.replace("\0", "%")
            found.append(path if path.startswith("/") else os.path.join(home, path))
    return found


def count_keys(path):
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return 0
    return sum(1 for line in lines if line.strip() and not line.lstrip().startswith("#"))


def listening_web_ports():
    """The web ports something listens on: {port: what}."""
    taken = {}
    for line in system.run(["ss", "-Hltnp"]).stdout.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        port = parts[3].rpartition(":")[2]
        if port.isdigit() and int(port) in WEB_PORTS:
            users = re.findall(r'"([^"]+)"', " ".join(parts[5:]))
            taken.setdefault(int(port), ", ".join(sorted(set(users))) or "a program")
    return taken


def firewall_active():
    if system.which("ufw") is None:
        return False
    return system.run(["ufw", "status"]).stdout.strip().lower().startswith("status: active")


def clock_synchronized():
    result = system.run(["timedatectl", "show", "--property=NTPSynchronized", "--value"])
    return not result.ok or result.stdout.strip().lower() != "no"


# The blocking conditions.

def blocking_conditions(ctx, settings):
    """What keeps Nebula off this server: a list of (what is wrong, how to fix it)."""
    found = []
    release = system.os_release()
    if release.get("ID") != UBUNTU_ID or release.get("VERSION_ID") != UBUNTU_VERSION:
        running = release.get("PRETTY_NAME") or "an unknown system"
        found.append((f"This server runs {running}: Nebula installs on Ubuntu 26.04 LTS alone.",
                      "Reinstall the server with Ubuntu 26.04 LTS from the panel of your host, then paste the line "
                      "of the installation again."))
    if not paths.running_as_root():
        found.append(("The installation does not run as root.", "Run it with sudo: sudo nebula install."))
    facts = ctx.facts
    user = facts.get("user")
    if not facts.get("ssh"):
        found.append(("The installation does not run in an SSH session.",
                      "Open an SSH session to this server with your key, then run sudo nebula install in it: the "
                      "switch of SSH to WireGuard needs it."))
    elif not facts.get("method"):
        found.append(("The Forge cannot tell how your SSH session was opened: sshd wrote no line \"Accepted\" for it "
                      "in the journal.",
                      "Open a new SSH session with your key, then run the same command in it."))
    elif facts["method"] != "publickey":
        found.append((f"Your SSH session was opened by {facts['method']}, not with a key.",
                      f"Add your public key to ~/.ssh/authorized_keys of {user} (ssh-copy-id {user}@<server>, from "
                      "your computer), open a new SSH session with it, then run the same command in it."))
    ports = settings.get("port", [network.SSH_PORT])
    if ports != [network.SSH_PORT]:
        found.append((f"SSH listens on the port {', '.join(ports)}: Nebula keeps it on the port {network.SSH_PORT} "
                      "alone, the one the switch moves to WireGuard.",
                      f"Set Port {network.SSH_PORT} alone in /etc/ssh/sshd_config and /etc/ssh/sshd_config.d, then "
                      f"systemctl daemon-reload and systemctl restart {network.SSH_SOCKET}; keep this session open, "
                      f"check that a new SSH session opens on the port {network.SSH_PORT}, then run the same command "
                      "in it."))
    if not system.run(["systemctl", "is-active", "--quiet", network.SSH_SOCKET]).ok:
        found.append((f"SSH is not started by {network.SSH_SOCKET}, as on Ubuntu 26.04 LTS: the Forge moves SSH to "
                      "WireGuard through it.",
                      f"Run systemctl enable --now {network.SSH_SOCKET}; keep this session open, check that a new SSH "
                      "session opens, then run the same command in it."))
    if user:
        home = home_of(user)
        files = authorized_key_files(settings, user, home) if home else []
        if not any(count_keys(path) for path in files):
            where = ", ".join(files) or f"the home of {user}"
            found.append((f"No SSH key is authorized for {user} ({where}).",
                          f"Add your public key there, check that a new SSH session opens with it, then run the "
                          "same command again: Nebula gives these keys to its user ops."))
    if not ctx.installation_started:
        docker = system.which("docker") or system.which("dockerd")
        if docker:
            found.append((f"Docker is already installed on this server ({docker}): Nebula installs on a fresh server "
                          "alone, and brings Docker itself.",
                          "Reinstall the server with Ubuntu 26.04 LTS, then paste the line of the installation "
                          "again."))
        for port, what in sorted(listening_web_ports().items()):
            found.append((f"Something already listens on the TCP port {port} ({what}): Nebula serves the web itself.",
                          "Remove what listens there, or reinstall the server with Ubuntu 26.04 LTS, then run the "
                          "same command again."))
    return found


# The corrections.

@dataclasses.dataclass(frozen=True)
class Correction:
    key: str
    problem: str
    fix: str
    security: bool


def corrections(ctx, settings):
    found = []
    if first(settings, "passwordauthentication") == "yes" or first(settings, "kbdinteractiveauthentication") == "yes":
        found.append(Correction(
            "password", "SSH accepts to open a session with a password.",
            "turn the login by password off in SSH, keys alone", security=True))
    root = first(settings, "permitrootlogin", "yes")
    if ctx.facts.get("user") == "root":
        # The owner is root: his own access stays, by key alone, until ops answers through WireGuard; the role
        # security then refuses root for good (PermitRootLogin no).
        if root == "yes":
            found.append(Correction(
                "root-login", "SSH lets root open a session with a password.",
                "let root open a session with a key alone, until the switch to WireGuard closes it", security=True))
    elif root != "no":
        found.append(Correction(
            "root-login", f"SSH lets root open a session (PermitRootLogin {root}).",
            "refuse every SSH session of root (the console of your host stays)", security=True))
    if not firewall_active():
        found.append(Correction(
            "firewall", "No firewall refuses what comes in.",
            "turn the firewall UFW on, refusing what comes in but SSH, which stays open until the switch to "
            "WireGuard", security=True))
    if not clock_synchronized():
        found.append(Correction(
            "clock", "The clock of the server is not synchronized.",
            "synchronize it by NTP (systemd-timesyncd): GitHub refuses a server whose clock is wrong",
            security=False))
    return found


def sshd_values(accepted, owner):
    values = {}
    if "password" in accepted:
        values.update(PasswordAuthentication="no", KbdInteractiveAuthentication="no")
    if "root-login" in accepted:
        values["PermitRootLogin"] = "prohibit-password" if owner == "root" else "no"
    return values


def write_sshd(values):
    """Writes the corrections of SSH, has the whole configuration checked by sshd -t, and only then reloads SSH. A
    configuration sshd refuses is put back as it was, and SSH is not reloaded."""
    folder = paths.sshd_config_dir()
    path = folder / SSHD_FILE
    previous = path.read_text() if path.exists() else None
    wanted = {key.lower(): (key, value) for key, value in values.items()}
    lines, kept = [], set()
    for line in (previous or "").splitlines():
        key = line.split(None, 1)[0].lower() if line.strip() and not line.lstrip().startswith("#") else None
        if key in wanted:
            lines.append(" ".join(wanted[key]))
            kept.add(key)
        elif key is not None:
            lines.append(line)
    lines += [" ".join(pair) for key, pair in wanted.items() if key not in kept]
    files.write_public(path, SSHD_HEADER + "\n".join(lines) + "\n")
    check = system.run(["sshd", "-t"])
    if not check.ok:
        if previous is None:
            path.unlink()
        else:
            files.write_public(path, previous)
        raise ForgeError(
            f"sshd -t refuses the configuration of SSH with the correction ({check.said()}): it was put back as it "
            "was and SSH was not reloaded; fix the configuration of SSH, then run the same command again"
        )
    system.run(["systemctl", "try-reload-or-restart", "ssh.service"], check=True, what="Reloading SSH")
    applied = sshd_settings()
    for key, value in values.items():
        if first(applied, key.lower()) != value:
            raise ForgeError(
                f"SSH still says {key} {first(applied, key.lower())} after the correction: another file of "
                f"{folder} or /etc/ssh/sshd_config may set it first; fix it, then run the same command again"
            )


def turn_firewall_on(settings):
    """UFW on, SSH open to all first: the session in use and the next ones are never cut."""
    if system.which("ufw") is None:
        system.apt_install("ufw")
    for port in sorted(set(settings.get("port", ["22"])), key=int):
        system.run(["ufw", "allow", f"{port}/tcp", "comment", UFW_COMMENT], check=True,
                   what=f"Opening the port {port}/tcp of SSH in the firewall")
    system.run(["ufw", "default", "deny", "incoming"], check=True, what="Refusing what comes in")
    system.run(["ufw", "default", "allow", "outgoing"], check=True, what="Letting what goes out")
    system.run(["ufw", "--force", "enable"], check=True, what="Turning the firewall on")
    if not firewall_active():
        raise ForgeError("the firewall UFW is still off after ufw enable: ufw status tells why")


def synchronize_clock():
    system.run(["timedatectl", "set-ntp", "true"], check=True, what="Synchronizing the clock")


def run(ctx):
    ui = ctx.ui
    settings = sshd_settings()
    blocked = blocking_conditions(ctx, settings)
    if blocked:
        ui.say("This server cannot receive Nebula yet:")
        for what, fix in blocked:
            ui.say(f"  x {what}")
            ui.say(f"    {fix}")
        raise ForgeError("the server does not meet the conditions of Nebula: fix what is listed above, then run the "
                         "same command again; nothing was changed")
    ui.say("The server meets the conditions of Nebula: Ubuntu 26.04 LTS, root, an SSH session opened with a key, "
           "a key authorized, a fresh server.")
    ctx.start_installation()
    proposed = corrections(ctx, settings)
    if not proposed:
        ui.say("Nothing to correct.")
        return
    ui.say()
    ui.say("The Forge can correct this, if you agree:")
    for correction in proposed:
        kind = "security, needed" if correction.security else "optional"
        ui.say(f"  - {correction.problem} Correction ({kind}): {correction.fix}.")
    ui.say()
    accepted = []
    for correction in proposed:
        question = f"{correction.problem} Correct it?"
        if correction.security:
            # A refusal stops the installation; it is not kept, so that the next run asks again.
            agreed = ctx.remembered(correction.key)
            if agreed is None:
                agreed = ui.confirm(question)
                if not agreed:
                    raise ForgeError(
                        f"the correction refused is one of security ({correction.problem}): Nebula never runs on a "
                        "server without it; nothing was changed, and the same command asks again"
                    )
                ctx.remember(correction.key, True)
        else:
            agreed = ctx.confirm(correction.key, question)
            if not agreed:
                ui.say("Left as it is.")
        if agreed:
            accepted.append(correction.key)
    values = sshd_values(accepted, ctx.facts.get("user"))
    if values:
        ui.say("Correcting SSH; sshd -t checks its configuration before it is reloaded...")
        write_sshd(values)
    if "firewall" in accepted:
        ui.say("Turning the firewall on, SSH open...")
        turn_firewall_on(settings)
    if "clock" in accepted:
        ui.say("Synchronizing the clock...")
        synchronize_clock()
    ui.say("Corrected.")
