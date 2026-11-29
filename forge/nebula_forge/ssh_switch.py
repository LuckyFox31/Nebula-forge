"""The switch of SSH to WireGuard: a step of nebula install, proven and reversible (ADR 0038, #248).

Until this step, SSH listens on every address and the firewall lets its port in from everywhere (preflight.py): the
owner runs the installation from a public SSH session. This step moves SSH to the address of the server on WireGuard
alone, without ever leaving the server without a way in:

    1. The owner is reminded to keep his session open, and that the console of his host is the last resort.
    2. His SSH keys, those authorized for the initial user, are shown; once he confirms them, they are the keys of ops
       (nebula_ops_ssh_keys, role users).
    3. He opens, from a Device, an SSH session ops@10.8.0.1 through WireGuard. The Forge sees it itself: a connection
       established on 10.8.0.1:22 from the address of a Device (ss), whose port is the one of a line "Accepted
       publickey for ops" of sshd (the journal). A confirmation never takes its place.
    4. The reopening is armed first, by units of systemd that do not depend on the Forge: a timer at the end of the
       delay, and a service run at every boot; both run nebula-forge ssh-reopen, which opens the public access again
       whenever the switch is pending and not proven (the marker ssh-switch.json, next to the resume state).
    5. SSH is closed to the public: ListenAddress 10.8.0.1 (the file of the role security, written the same), checked
       by sshd -t before ssh.socket is restarted (the sessions in use stay), then the rules of the firewall that let
       the port of SSH in from the public are deleted. The firewall then lets in the port of WireGuard alone, and SSH
       from the Devices on wg0.
    6. The owner opens another session ops@10.8.0.1. Seen within the delay: the switch is proven, the reopening is
       disarmed and its units removed. Not seen: the Forge opens the public access again itself, and says so; if the
       Forge is gone (killed, the server restarted), the timer or the boot does it.
    7. root may no longer open an SSH session (PermitRootLogin no); the initial user is deleted, unless it is root, ops
       or dev, and never while it runs a process: the Forge waits for the owner to log it out.

The step taken up again after a cut anywhere starts from an open server: a switch left pending is opened again first,
then proven again. Each change of the configuration of SSH is checked by sshd -t before SSH is restarted.
"""

import base64
import binascii
import contextlib
import datetime
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import sys
import time

from . import apply, config, files, network, paths, preflight, sshd, system
from .errors import ForgeError

NAME = "ssh-switch"
TITLE = "SSH through WireGuard alone"
EXPLANATION = (
    "The Forge gives your SSH keys to the user ops, closes SSH to the public once it has seen you connect through "
    "WireGuard, and opens it again by itself if no connection comes after that."
)

SERVER = network.SERVER_ADDRESS
SSH_PORT = network.SSH_PORT
DEVICES_NETWORK = "10.8.0.0/24"
INTERFACE = "wg0"
OPS = "ops"
# The users the step never deletes: root is refused its SSH login instead.
KEPT_USERS = ("root", "ops", "dev")
# A user below this uid belongs to the system: the initial user of a host never does.
FIRST_UID = 1000

# The file of the role security that moves SSH (roles/security/tasks/wireguard-only.yml): the Forge writes it from the
# same template, so that a later run of the role finds it as it is and restarts nothing.
LISTEN_FILE = "01-nebula-listen.conf"
LISTEN_TEMPLATE = "roles/security/templates/01-nebula-listen.conf.j2"
LISTEN_VARIABLE = "{{ security_ssh_listen_address }}"
# The rule of the role security (roles/security/tasks/firewall.yml) that lets the Devices in on SSH, the same.
DEVICES_RULE = ["allow", "in", "on", INTERFACE, "from", DEVICES_NETWORK, "to", "any", "port", SSH_PORT, "proto", "tcp",
                "comment", "SSH from the Devices"]

# The reopening: its units, the marker of a switch pending and its lock, next to the resume state.
UNIT = "nebula-forge-ssh-reopen"
SERVICE, TIMER = f"{UNIT}.service", f"{UNIT}.timer"
MARKER = "ssh-switch.json"
LOCK = "ssh-switch.lock"
ARMED, CLOSED, REOPENED, PROVEN = "armed", "closed", "reopened", "proven"
UNIT_HEADER = "# Written by nebula install for the switch of SSH to WireGuard; removed once the switch is proven\n"

# The delays, in seconds. The timer comes MARGIN after the end of the wait of the Forge: the Forge that is alive opens
# the access again itself, and says so; the timer is there for a Forge that is gone.
PROOF_WAIT = 15 * 60
SWITCH_DELAY = 5 * 60
LOGOUT_WAIT = 30 * 60
MARGIN = 2 * 60
POLL = 2.0
# The processes of the initial user shown while the Forge waits for them to end, and the width of each.
SHOWN_PROCESSES = 8
SHOWN_WIDTH = 100
# For the tests alone (sudo resets the environment): the delays above, in seconds.
DELAY_VARIABLES = {
    "proof": ("NEBULA_FORGE_SSH_PROOF_WAIT", PROOF_WAIT),
    "switch": ("NEBULA_FORGE_SSH_SWITCH_DELAY", SWITCH_DELAY),
    "logout": ("NEBULA_FORGE_SSH_LOGOUT_WAIT", LOGOUT_WAIT),
    "margin": ("NEBULA_FORGE_SSH_MARGIN", MARGIN),
    "poll": ("NEBULA_FORGE_SSH_POLL", POLL),
}

# Answers of the step, in the resume state.
PROVEN_ANSWER = "proven"

KEY_TYPES = ("ssh-ed25519", "ssh-rsa", "ssh-dss", "sk-ssh-ed25519@openssh.com")
KEY_PREFIXES = ("ecdsa-sha2-", "sk-ecdsa-sha2-")
RULE = re.compile(r"^\[\s*(?P<number>\d+)\]\s+(?P<to>.+?)\s{2,}(?P<action>ALLOW|DENY|REJECT|LIMIT)(?: (?:IN|FWD))?\s+"
                  r"(?P<source>.+?)(?:\s+#\s*(?P<comment>.*))?$")
ENDPOINT = re.compile(r"^\[?(?P<host>[^\]]*?)\]?:(?P<port>\d+|\*)$")


def delay(name):
    variable, default = DELAY_VARIABLES[name]
    try:
        return float(paths.test_variable(variable, default))
    except ValueError:
        return float(default)


def minutes(seconds):
    whole = max(1, round(seconds / 60))
    return f"{whole} minute{'s' if whole > 1 else ''}"


# The keys of ops.

def parse_key(line):
    """The public key of a line of authorized_keys, without the options before it; None for a line that holds none."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    tokens = line.split()
    for index, token in enumerate(tokens):
        if token in KEY_TYPES or token.startswith(KEY_PREFIXES):
            if index + 1 >= len(tokens):
                return None
            try:
                blob = decode(tokens[index + 1])
            except (binascii.Error, ValueError):
                return None
            length = int.from_bytes(blob[:4], "big") if len(blob) >= 4 else -1
            if blob[4:4 + length].decode(errors="replace") != token:
                return None
            return " ".join(tokens[index:])
    return None


def decode(text):
    """The base64 of a key, its padding added when it lacks it."""
    return base64.b64decode(text + "=" * (-len(text) % 4), validate=True)


def fingerprint(key):
    blob = decode(key.split()[1])
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def describe(key):
    parts = key.split(None, 2)
    comment = parts[2] if len(parts) > 2 else "(no comment)"
    return f"{parts[0]} {fingerprint(key)} {comment}"


def authorized_keys(user):
    """The public keys sshd accepts for the user, in the order of its files, each once; and the files read."""
    home = preflight.home_of(user)
    if not home:
        raise ForgeError(f"the user {user} has no home: the Forge cannot read the SSH keys to give to ops")
    found, lines_with_options = [], 0
    key_files = preflight.authorized_key_files(preflight.sshd_settings(), user, home)
    for path in key_files:
        try:
            lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        for line in lines:
            key = parse_key(line)
            if key is None:
                continue
            if not line.strip().startswith(key.split()[0]):
                lines_with_options += 1
            if key not in found:
                found.append(key)
    return found, key_files, lines_with_options


def ensure_ops_keys(ctx, user):
    """The keys of ops: those of the initial user, shown, then kept once the owner confirmed them."""
    ui = ctx.ui
    kept = ctx.setting("nebula_ops_ssh_keys")
    if kept:
        ui.say("ops opens its SSH sessions with the keys you confirmed:")
        for key in kept:
            ui.say(f"  {describe(key)}")
        return kept
    keys, key_files, with_options = authorized_keys(user)
    if not keys:
        raise ForgeError(f"no SSH public key is authorized for {user} ({', '.join(key_files) or 'no file'}): add yours "
                         "there, check that a new SSH session opens with it, then run the same command again")
    ui.say(f"The SSH keys authorized for {user}, which become the keys of ops, the user that administers Nebula:")
    for key in keys:
        ui.say(f"  {describe(key)}")
    if with_options:
        ui.say("The options written before a key in authorized_keys (command=, from=...) are not given to ops.")
    if not ui.confirm("Give these keys to ops? Only they will open an SSH session on this server.", default=None):
        raise ForgeError(f"the keys were not given to ops: leave in the authorized_keys of {user} the keys that must "
                         "reach the server, then run the same command again; nothing was changed")
    ctx.save_settings(nebula_ops_ssh_keys=keys)
    return keys


def apply_users():
    """Applies the role users: ops, with the keys of the configuration (exclusive) and sudo, and dev."""
    release = paths.release_dir()
    apply.ensure_ansible(release)
    apply.run_playbook(release, config.read(), tags=("users",))


# What sshd, ss and the journal say.

def endpoint(token):
    match = ENDPOINT.match(token)
    if not match:
        return None, None
    host = match["host"].split("%", 1)[0]
    if host.lower().startswith("::ffff:"):
        host = host[len("::ffff:"):]
    return host, match["port"]


def established():
    """The TCP connections established on the port of SSH: {(local, peer port, peer)}."""
    result = system.run(["ss", "-Htn", "state", "established", "sport", "=", f":{SSH_PORT}"])
    connections = set()
    for line in result.stdout.splitlines():
        tokens = line.split()
        if len(tokens) < 2:
            continue
        (local, local_port), (peer, peer_port) = endpoint(tokens[-2]), endpoint(tokens[-1])
        if local is not None and peer is not None and local_port == SSH_PORT:
            connections.add((local, peer_port, peer))
    return connections


def listeners():
    """The addresses SSH listens on, for its port."""
    result = system.run(["ss", "-Hltn", "sport", "=", f":{SSH_PORT}"])
    found = set()
    for line in result.stdout.splitlines():
        tokens = line.split()
        if len(tokens) >= 2:
            host, port = endpoint(tokens[-2])
            if host is not None and port == SSH_PORT:
                found.add(host)
    return found


def logins(since=None):
    """The sessions sshd accepted in this boot (since a moment, in seconds): [(method, user, address, port)]."""
    command = ["journalctl", "--no-pager", "--quiet", "--output=cat", "--boot"]
    if since is not None:
        command.append(f"--since=@{int(since)}")
    command += ["SYSLOG_IDENTIFIER=sshd", "SYSLOG_IDENTIFIER=sshd-session"]
    found = []
    for line in system.run(command).stdout.splitlines():
        match = preflight.ACCEPTED.search(line)
        if match:
            found.append((match["method"], match["user"], match["address"], match["port"]))
    return found


def through_wireguard(devices, since=None, excluded=()):
    """A session of ops seen arriving through WireGuard: established on the address of the server on WireGuard, from
    the address of a Device, and accepted by sshd for ops with a key on that very port. (address, port) or None."""
    accepted = {(address, port) for method, user, address, port in logins(since)
                if user == OPS and method == "publickey"}
    for local, port, peer in sorted(established()):
        if local == SERVER and peer in devices and (peer, port) not in excluded and (peer, port) in accepted:
            return peer, port
    return None


def wait_for(look, seconds, between=None):
    """Looks until look() answers or the delay ends; between() runs before each look (it may raise)."""
    end = time.monotonic() + seconds
    while True:
        if between is not None:
            between()
        found = look()
        if found is not None:
            return found
        if time.monotonic() >= end:
            return None
        time.sleep(min(delay("poll"), max(0.0, end - time.monotonic())))


def ssh_ports():
    return preflight.sshd_settings().get("port", [SSH_PORT])


# The firewall.

def public_ssh_rules():
    """The numbers of the rules of UFW that let the port of SSH in from the public (not on wg0), highest first."""
    result = system.run(["ufw", "status", "numbered"], check=True, what="Reading the rules of the firewall")
    found = []
    for line in result.stdout.splitlines():
        match = RULE.match(line.strip())
        if not match or match["action"] not in ("ALLOW", "LIMIT"):
            continue
        target = match["to"].replace("(v6)", "").strip()
        port, _, interface = target.partition(" on ")
        if port.strip() in (SSH_PORT, f"{SSH_PORT}/tcp", "OpenSSH") and interface.strip() != INTERFACE:
            found.append(int(match["number"]))
    return sorted(found, reverse=True)


def close_public_firewall():
    rules = public_ssh_rules()
    for number in rules:
        system.run(["ufw", "--force", "delete", str(number)], check=True,
                   what="Deleting a rule of the firewall that lets SSH in from the public")
    if public_ssh_rules():
        raise ForgeError("the firewall still lets SSH in from the public after its rules were deleted: ufw status "
                         "numbered shows them")


def open_public_firewall(ports):
    for port in ports:
        system.run(["ufw", "allow", f"{port}/tcp", "comment", preflight.UFW_COMMENT], check=True,
                   what=f"Opening the port {port}/tcp of SSH in the firewall again")


def allow_ssh_from_devices():
    system.run(["ufw", *DEVICES_RULE], check=True, what="Letting the Devices in on SSH through WireGuard")


# The configuration of SSH.

def listen_file():
    return paths.sshd_config_dir() / LISTEN_FILE


def listen_text():
    """01-nebula-listen.conf as the role security writes it, from its template in the release."""
    template = (paths.release_dir() / LISTEN_TEMPLATE).read_text()
    text = template.replace(LISTEN_VARIABLE, SERVER)
    if "{{" in text or "{%" in text:
        raise ForgeError(f"{LISTEN_TEMPLATE} of the release holds more than its address: the Forge cannot write it")
    return text


def check_sshd():
    result = sshd.run("-t")
    return None if result.ok else result.said()


def restart_ssh():
    """ssh.socket listens on Ubuntu: a generator makes its addresses from ListenAddress at daemon-reload. Restarting it
    restarts ssh.service too, whose sessions in use stay (KillMode=process)."""
    system.run(["systemctl", "daemon-reload"], check=True, what="Reloading systemd")
    system.run(["systemctl", "restart", "ssh.socket"], check=True, what="Restarting the socket of SSH")


def close_ssh():
    """SSH on the address of WireGuard alone: written, checked by sshd -t, then applied; refused and put back as it was
    when sshd refuses it."""
    path = listen_file()
    previous = path.read_text() if path.exists() else None
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    files.write_public(path, listen_text())
    refused = check_sshd()
    if refused:
        if previous is None:
            path.unlink()
        else:
            files.write_public(path, previous)
        raise ForgeError(f"sshd -t refuses the configuration of SSH on WireGuard ({refused}): it was put back as it "
                         "was and SSH was not restarted")
    restart_ssh()


# The marker of a switch pending, its lock, and the units of the reopening.

def marker_path():
    return paths.state_file().parent / MARKER


@contextlib.contextmanager
def switch_lock():
    """Held by the Forge and by ssh-reopen while either changes the switch: never both at once. Apart from the lock of
    the Forge, which a Forge waiting for a connection holds."""
    folder = files.private_folder(paths.state_file().parent)
    descriptor = os.open(folder / LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def read_marker():
    """The switch pending, or None. A marker that cannot be read counts as a switch pending: it is opened again."""
    path = marker_path()
    if not path.exists():
        return None
    try:
        marker = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"status": "unreadable"}
    return marker if isinstance(marker, dict) else {"status": "unreadable"}


def write_marker(marker):
    files.write_private(marker_path(), json.dumps(marker, indent=2) + "\n")


def pending(marker):
    return marker is not None and marker.get("status") not in (REOPENED, PROVEN)


def unit_path(name):
    return paths.systemd_dir() / name


def reopen_command():
    """What the units run: the Python of this Forge, the entry of the installed release."""
    return f"{sys.executable} -I {paths.release_dir() / 'forge/bin/nebula-forge'} ssh-reopen"


def calendar(moment):
    return datetime.datetime.fromtimestamp(int(moment), datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def arm(deadline):
    """The reopening, in systemd: a timer at the deadline, and the same service at every boot."""
    folder = paths.systemd_dir()
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    files.write_public(unit_path(SERVICE), UNIT_HEADER + (
        "[Unit]\n"
        "Description=Nebula: open SSH to the public again while its switch to WireGuard is not proven\n"
        "After=ssh.socket ufw.service\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={reopen_command()}\n"
        "\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n"
    ))
    files.write_public(unit_path(TIMER), UNIT_HEADER + (
        "[Unit]\n"
        "Description=Nebula: the end of the delay of the switch of SSH to WireGuard\n"
        "\n"
        "[Timer]\n"
        f"OnCalendar={calendar(deadline)}\n"
        "AccuracySec=1s\n"
        f"Unit={SERVICE}\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    ))
    what = "Arming the reopening of SSH"
    system.run(["systemctl", "daemon-reload"], check=True, what=what)
    system.run(["systemctl", "enable", SERVICE], check=True, what=what)
    system.run(["systemctl", "enable", TIMER], check=True, what=what)
    system.run(["systemctl", "restart", TIMER], check=True, what=what)
    if not system.run(["systemctl", "is-active", "--quiet", TIMER]).ok:
        raise ForgeError(f"the timer {TIMER} does not run: the public access was not closed")
    if not system.run(["systemctl", "is-enabled", "--quiet", SERVICE]).ok:
        raise ForgeError(f"{SERVICE} is not run at boot: the public access was not closed")


def disarm():
    """Removes the units of the reopening; what fails is said, never raised: the marker decides, not the units."""
    for argv in (["systemctl", "disable", "--now", TIMER], ["systemctl", "disable", SERVICE]):
        system.run(argv)
    for name in (TIMER, SERVICE):
        unit_path(name).unlink(missing_ok=True)
    system.run(["systemctl", "daemon-reload"])


def reopen(reason, say=print):
    """Opens SSH to the public again: the firewall first, then SSH on every address, checked by sshd -t before it is
    restarted. Runs every action even when one fails, then raises with what failed. Holds the lock of the switch."""
    with switch_lock():
        marker = read_marker()
        ports = marker.get("ports") if marker and isinstance(marker.get("ports"), list) else [SSH_PORT]
        failed = []
        try:
            open_public_firewall(ports)
        except ForgeError as error:
            failed.append(str(error))
        listen_file().unlink(missing_ok=True)
        refused = check_sshd()
        if refused:
            failed.append(f"sshd -t refuses the configuration of SSH ({refused}): SSH was not restarted")
        else:
            try:
                restart_ssh()
            except ForgeError as error:
                failed.append(str(error))
            if listeners() and listeners() <= {SERVER}:
                failed.append(f"SSH still listens on {SERVER} alone")
        write_marker({"status": REOPENED, "reason": reason, "reopened_at": int(time.time()),
                      **({"failed": "; ".join(failed)} if failed else {})})
        system.run(["systemctl", "disable", "--now", TIMER])
    if failed:
        raise ForgeError("SSH could not be opened to the public again: " + "; ".join(failed)
                         + ". The console of your host still reaches the server")
    say(f"SSH is open to the public again ({reason}).")


def reopen_main():
    """nebula-forge ssh-reopen, run by the units of the reopening: opens SSH to the public again when a switch is
    pending, whatever the Forge that closed it became. Returns its exit code."""
    marker = read_marker()
    if not pending(marker):
        print("No switch of SSH to WireGuard is pending: nothing to open again.")
        return 0
    deadline = marker.get("deadline")
    if isinstance(deadline, (int, float)) and time.time() < deadline:
        reason = "the server started again before a connection through WireGuard was seen"
    else:
        reason = "no connection through WireGuard was seen within the delay, and the Forge was gone"
    try:
        reopen(reason)
    except ForgeError as error:
        print(f"nebula: error: {error}", file=sys.stderr, flush=True)
        return error.status
    return 0


# The step.

def remind(ui):
    ui.say("Keep this SSH session open until the end of this step: it stays your way in if something goes wrong. "
           "Should every way in be lost, the console of your host (rescue or KVM, in its panel) still reaches the "
           "server.")


def initial_user(ctx):
    """The user the owner started the installation with: its keys go to ops, then it is deleted."""
    user = ctx.setting("nebula_initial_user")
    if user:
        return user
    user = ctx.facts.get("user")
    if not user:
        raise ForgeError("the Forge cannot tell which user opened the SSH session of the installation: run sudo "
                         "nebula install again from an SSH session of the user of your host")
    ctx.save_settings(nebula_initial_user=user)
    return user


def devices_by_address(ctx):
    devices = {device["wireguard_ip"]: device["name"] for device in ctx.setting("nebula_devices", [])}
    if not devices:
        raise ForgeError("no Device reaches WireGuard: the step of the Devices comes first")
    return devices


def reopen_here(ui, reason):
    """The Forge itself opens SSH to the public again, says it, then removes the reopening: nothing is pending."""
    try:
        reopen(reason, say=ui.say)
    finally:
        disarm()
        marker_path().unlink(missing_ok=True)


def take_up_a_switch_left(ui):
    """A switch cut before it was proven: the public access is opened again first, and said."""
    marker = read_marker()
    if marker is None:
        return
    if marker.get("status") == REOPENED:
        moment = marker.get("reopened_at")
        when = f" at {calendar(moment)}" if isinstance(moment, int) else ""
        ui.say(f"While the installation was stopped, the server opened SSH to the public again by itself{when}: "
               f"{marker.get('reason', 'the switch was not proven')}.")
        if marker.get("failed"):
            ui.say(f"It did not all work: {marker['failed']}.")
    elif pending(marker):
        ui.say("The switch of SSH to WireGuard was cut before it was proven: SSH opens to the public again first.")
        reopen_here(ui, "the switch was cut before it was proven")
        return
    disarm()
    marker_path().unlink(missing_ok=True)


def check_can_switch():
    ports = ssh_ports()
    if ports != [SSH_PORT]:
        raise ForgeError(f"SSH listens on the port {', '.join(ports)}: Nebula keeps it on the port {SSH_PORT} of "
                         "WireGuard; set Port 22 in the configuration of SSH, then run the same command again; nothing "
                         "was closed")
    if not system.run(["systemctl", "is-active", "--quiet", network.SSH_SOCKET]).ok:
        raise ForgeError(f"SSH is not started by {network.SSH_SOCKET}, as on Ubuntu 26.04 LTS: the Forge cannot move "
                         f"it to WireGuard (systemctl enable --now {network.SSH_SOCKET}); nothing was closed")


def close(ui):
    """Arms the reopening, then closes SSH to the public and checks it. Returns the moment it was closed. Anything
    that fails once the reopening is armed opens the access again before the error is said."""
    armed_at = int(time.time())
    deadline = armed_at + int(delay("switch") + delay("margin"))
    with switch_lock():
        write_marker({"status": ARMED, "armed_at": armed_at, "deadline": deadline, "ports": [SSH_PORT]})
    try:
        arm(deadline)
        close_ssh()
        close_public_firewall()
        listening = preflight.sshd_settings().get("listenaddress", [])
        if listening != [network.SSH_ENDPOINT]:
            raise ForgeError(f"sshd -T says ListenAddress {', '.join(listening)}, not {network.SSH_ENDPOINT} alone")
        heard = listeners()
        if heard != {SERVER}:
            raise ForgeError(f"SSH listens on {', '.join(sorted(heard)) or 'nothing'}, not on {SERVER} alone")
        closed_at = int(time.time())
        with switch_lock():
            write_marker({"status": CLOSED, "armed_at": armed_at, "closed_at": closed_at, "deadline": deadline,
                          "ports": [SSH_PORT]})
    except BaseException as error:
        reopen_here(ui, "closing failed" if isinstance(error, ForgeError) else "closing was interrupted")
        raise
    return closed_at


def still_pending():
    marker = read_marker()
    if marker is not None and marker.get("status") == REOPENED:
        raise ForgeError(f"the server opened SSH to the public again before a connection was seen "
                         f"({marker.get('reason')}): run the same command again to switch again")


def prove(ctx, ui):
    """Marks the switch proven, then removes the reopening. False when the reopening came first."""
    with switch_lock():
        marker = read_marker()
        if marker is not None and marker.get("status") == REOPENED:
            return False
        write_marker({**(marker or {}), "status": PROVEN, "proven_at": int(time.time())})
    ctx.remember(PROVEN_ANSWER, True)
    disarm()
    marker_path().unlink(missing_ok=True)
    return True


def switch(ctx):
    ui = ctx.ui
    devices = devices_by_address(ctx)
    take_up_a_switch_left(ui)
    check_can_switch()
    allow_ssh_from_devices()
    names = ", ".join(f"{name} ({address})" for address, name in sorted(devices.items()))
    ui.say()
    ui.say(f"Turn the tunnel on in the WireGuard app of a Device ({names}), then open from it a new SSH session, and "
           "keep it open:")
    ui.say(f"    ssh {OPS}@{SERVER}")
    ui.say(f"The Forge waits for it, up to {minutes(delay('proof'))}: it closes nothing before it has seen it.")
    seen = wait_for(lambda: through_wireguard(devices), delay("proof"))
    if seen is None:
        raise ForgeError(f"no SSH session of {OPS} through WireGuard was seen within {minutes(delay('proof'))}: "
                         "nothing was closed. Check that the tunnel of the Device is on and that ssh "
                         f"{OPS}@{SERVER} opens, then run the same command again")
    ui.say(f"Seen: a session of {OPS} from {devices[seen[0]]} ({seen[0]}), through WireGuard.")
    ui.say()
    ui.say("SSH now closes to the public: it listens on WireGuard alone, and the firewall lets in the port of "
           "WireGuard alone. The sessions open stay open.")
    remind(ui)
    before = {(peer, port) for local, port, peer in established()}
    closed_at = close(ui)
    ui.say()
    ui.say(f"SSH is closed to the public. From a Device, open ANOTHER SSH session now, within "
           f"{minutes(delay('switch'))}:")
    ui.say(f"    ssh {OPS}@{SERVER}")
    ui.say("If none comes, SSH opens to the public again by itself, even if this installation stops.")
    try:
        seen = wait_for(lambda: through_wireguard(devices, since=closed_at - 1, excluded=before), delay("switch"),
                        between=still_pending)
    except ForgeError:
        # The reopening came first: the server is open already.
        raise
    except BaseException:
        reopen_here(ui, "the installation was interrupted before a connection through WireGuard was seen")
        raise
    if seen is None:
        reopen_here(ui, f"no connection through WireGuard was seen within {minutes(delay('switch'))}")
        raise ForgeError(f"no new SSH session of {OPS} through WireGuard was seen within "
                         f"{minutes(delay('switch'))} after SSH was closed to the public: it is open to the public "
                         "again. Check the tunnel of the Device and the session it opens, then run the same command "
                         "again")
    if not prove(ctx, ui):
        still_pending()
    ui.say(f"Seen: a new session of {OPS} from {devices[seen[0]]} ({seen[0]}). SSH listens on WireGuard alone now; "
           "the reopening is disarmed.")


def refuse_root_login(ui):
    if preflight.first(preflight.sshd_settings(), "permitrootlogin", "yes") != "no":
        ui.say("Refusing every SSH session of root; sshd -t checks the configuration before SSH is reloaded...")
        preflight.write_sshd({"PermitRootLogin": "no"})
    ui.say(f"root can no longer open an SSH session: administer the server as {OPS}@{SERVER}, with sudo.")


def account(user):
    """(uid, home) of the user, or None once it no longer exists."""
    result = system.run(["getent", "passwd", user])
    if result.returncode == 2:
        return None
    fields = result.stdout.strip().split(":")
    if not result.ok or len(fields) < 7 or not fields[2].isdigit():
        raise ForgeError(f"getent cannot read the account of {user} ({result.said()}): it was not deleted")
    return int(fields[2]), fields[5]


def processes(user):
    """The processes of the user, as pgrep lists them: empty when it runs none."""
    result = system.run(["pgrep", "--uid", user, "--list-full"])
    if result.returncode == 1:
        return []
    if not result.ok:
        raise ForgeError(f"pgrep cannot list the processes of {user} ({result.said()}): it was not deleted")
    return result.stdout.strip().splitlines() or ["(a process)"]


def shown(running):
    """The processes to show: the first ones, each on one short line, then how many more there are."""
    lines = [line if len(line) <= SHOWN_WIDTH else line[:SHOWN_WIDTH - 3] + "..." for line in running[:SHOWN_PROCESSES]]
    if len(running) > SHOWN_PROCESSES:
        lines.append(f"(and {len(running) - SHOWN_PROCESSES} more)")
    return lines


def deleted_at_the_end(user):
    """Whether the step deletes the initial user, with its home, once the switch is proven."""
    if user in KEPT_USERS:
        return False
    found = account(user)
    return found is not None and found[0] >= FIRST_UID


def warn_of_the_deletion(ui, user):
    """Said before the owner confirms anything of the step: what is in the home of the initial user is lost with it."""
    if not deleted_at_the_end(user):
        return
    home = preflight.home_of(user) or f"the home of {user}"
    ui.say(f"At the end of this step, the initial user {user} is deleted, and {home} with all it holds: {OPS} becomes "
           f"the only user that opens an SSH session. Copy elsewhere what you want to keep of {home} before you go on.")


def delete_initial_user(ui, user):
    if user in KEPT_USERS:
        if user == "root":
            ui.say("root is the user of your host: it is kept, its SSH login refused.")
        return
    found = account(user)
    if found is None:
        ui.say(f"The initial user {user} is deleted already.")
        return
    if found[0] < FIRST_UID:
        ui.say(f"{user} is a user of the system (uid {found[0]}): it is kept.")
        return
    if processes(user):
        ui.say()
        ui.say(f"The initial user {user} is deleted once it runs no process. Close every session of {user}, this one "
               f"too: the installation goes on in its own session. Follow it from a session of {OPS} through "
               "WireGuard:")
        ui.say(f"    ssh {OPS}@{SERVER}")
        ui.say(f"    sudo python3 -I {paths.release_dir() / 'forge/bin/nebula-forge'} install")
        ui.say(f"The Forge waits up to {minutes(delay('logout'))}; it never stops a process of {user}. These hold "
               "it now:")
        for line in shown(processes(user)):
            ui.say(f"    {line}")
        ui.say(f"A process may outlive its session (the helper of a terminal or of an editor). From the session of "
               f"{OPS}, this closes every session of {user} and stops what they left:")
        ui.say(f"    sudo loginctl terminate-user {user}")
        left = wait_for(lambda: True if not processes(user) else None, delay("logout"))
        if left is None:
            running = processes(user)
            raise ForgeError(f"{user} still runs processes ({'; '.join(running[:5])}): log {user} out, then run sudo "
                             "nebula install again from a session of ops; it was not deleted")
    system.run(["userdel", "--remove", user], check=True, what=f"Deleting the initial user {user}")
    if account(user) is not None:
        raise ForgeError(f"{user} still exists after userdel: it was not deleted")
    ui.say(f"The initial user {user} is deleted, with its home.")


def switched():
    return preflight.sshd_settings().get("listenaddress", []) == [network.SSH_ENDPOINT]


def run(ctx):
    ui = ctx.ui
    remind(ui)
    user = initial_user(ctx)
    warn_of_the_deletion(ui, user)
    ensure_ops_keys(ctx, user)
    ui.say(f"Giving these keys to {OPS}...")
    apply_users()
    marker = read_marker()
    if marker is not None and marker.get("status") == PROVEN:
        # Cut once the switch was proven, before its reopening was removed.
        ctx.remember(PROVEN_ANSWER, True)
    if ctx.remembered(PROVEN_ANSWER) and not switched():
        ui.say("SSH no longer listens on WireGuard alone since the switch: it is made again.")
        ctx.forget(PROVEN_ANSWER)
    if ctx.remembered(PROVEN_ANSWER):
        ui.say("SSH listens on WireGuard alone already: the switch was proven.")
        if marker is not None:
            disarm()
            marker_path().unlink(missing_ok=True)
    else:
        switch(ctx)
    refuse_root_login(ui)
    delete_initial_user(ui, user)
