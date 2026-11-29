"""Common helpers of the tests of the Forge (tests/test_forge_*.py), not a test module itself.

The Forge runs as a command, forge/bin/nebula-forge, in a temporary folder: every path of the server is replaced by a
NEBULA_FORGE_* variable (forge/nebula_forge/paths.py), and the user of the test counts as root
(NEBULA_FORGE_ROOT_UID). Fake programs at the head of the PATH, and a fake Python of the system, note their arguments
in a log, one JSON object per line ({"program", "argv", "cwd", "env"}); variables FAKE_* drive what they answer.

    class MyTest(forge_support.ForgeTest):
        def test_something(self):
            self.write_config()
            result = self.forge("update", "--from", self.make_archive())
            self.assertEqual(self.calls("playbook")[0]["argv"][:2], [...])

Later tickets extend this module rather than copying it: a fake program is one more entry of FAKES, written by
self.fake(name, source).

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import contextlib
import http.server
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).parent.parent
FORGE = ROOT / "forge/bin/nebula-forge"
sys.path.insert(0, str(ROOT / "forge"))

from nebula_forge import config as forge_config  # noqa: E402

# Values of the secret settings of the test configuration: none may reach an argument, a log or the state.
SECRETS = {
    "nebula_wireguard_server_private_key": "c2VydmVyLXByaXZhdGUta2V5LW9mLXRoZS10ZXN0LTE=",
    "nebula_github_app_private_key": "-----BEGIN RSA PRIVATE KEY-----\nTESTKEYLINEOFTHEGITHUBAPPTESTKEY\n-----END RSA PRIVATE KEY-----\n",
    "nebula_cloudflare_tunnel_secret": "dHVubmVsLXNlY3JldC1vZi10aGUtdGVzdC0zMi1ieXQ=",
    "nebula_cloudflare_dns_token": "dns-token-of-the-test-0123456789",
    "nebula_cloudflare_access_token": "access-token-of-the-test-0123456789",
    "nebula_observatory_password_digest": "scrypt$32768$8$1$c2FsdC1vZi10aGUtdGVzdA$a2V5LW9mLXRoZS10ZXN0LW9mLXRoZS1vYnNlcnZhdG9yeQ",
    "nebula_code_server_password_digest": "0" * 63 + "1",
    "nebula_ntfy_topic": "ntfy-topic-of-the-test-0123456789abcdef",
    "nebula_backup_password": "backup-password-of-the-test-0123456789",
    "nebula_backup_access_key_id": "backup-access-key-of-the-test",
    "nebula_backup_secret_access_key": "backup-secret-key-of-the-test-0123456789",
}

SETTINGS = {
    "nebula_domain": "example.test",
    "nebula_email": "owner@example.test",
    "nebula_public_ip": "203.0.113.10",
    "nebula_initial_user": "ubuntu",
    "nebula_github_org": "protos-of-the-test",
    "nebula_github_app_id": 123456,
    "nebula_forge_repository": "owner/nebula-forge",
    "nebula_cloudflare_account_id": "0123456789abcdef0123456789abcdef",
    "nebula_cloudflare_tunnel_id": "01234567-89ab-cdef-0123-456789abcdef",
    "nebula_backup_repository": "s3:https://s3.example.test/backups",
    "nebula_backup_region": "gra",
    "nebula_devices": [
        {
            "name": "phone",
            "wireguard_ip": "10.8.0.2",
            "wireguard_public_key": "cGhvbmUtcHVibGljLWtleS1vZi10aGUtdGVzdC0xMjM=",
            "ssh_public_key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyOfThePhone phone",
        }
    ],
    **SECRETS,
}

LOGGER = """
import json, os, sys

def log(program, **extra):
    with open(os.environ["FAKE_LOG"], "a") as file:
        file.write(json.dumps({"program": program, "argv": sys.argv[1:], "cwd": os.getcwd(), **extra}) + "\\n")

def maybe_kill_forge(call):
    # FAKE_KILL_FORGE_AT: the Forge, the parent of this program, is killed (SIGKILL) at the first call that starts with
    # it, once (FAKE_DIR/forge-killed), before the call does anything.
    import signal, time
    wanted = os.environ.get("FAKE_KILL_FORGE_AT")
    marker = os.path.join(os.environ["FAKE_DIR"], "forge-killed")
    if wanted and call.startswith(wanted) and not os.path.exists(marker):
        open(marker, "w").write(call)
        os.kill(os.getppid(), signal.SIGKILL)
        time.sleep(1)
        sys.exit(0)
"""

# The Python of the system: probes venv (FAKE_NO_VENV_MODULE until apt-get installs python3-venv) and creates an
# environment whose Python is FAKE_VENV_PYTHON.
FAKE_SYSTEM_PYTHON = LOGGER + """
import pathlib, shutil
arguments = sys.argv[1:]
log("python3")
if arguments[:1] == ["-c"]:
    missing = os.environ.get("FAKE_NO_VENV_MODULE") and not os.path.exists(os.environ["FAKE_DIR"] + "/python3-venv")
    sys.exit(1 if missing else 0)
if arguments[:2] == ["-m", "venv"]:
    if os.environ.get("FAKE_VENV_FAILS"):
        print("Error: venv failed", file=sys.stderr)
        sys.exit(1)
    folder = pathlib.Path(arguments[2])
    (folder / "bin").mkdir(parents=True)
    (folder / "pyvenv.cfg").write_text("home = /usr/bin\\n")
    python = folder / "bin/python"
    shutil.copy(os.environ["FAKE_VENV_PYTHON"], python)
    python.chmod(0o755)
    sys.exit(0)
sys.exit(2)
"""

# The Python of the environment of Ansible: pip, ansible-galaxy and ansible-playbook (python -m ansible <command>).
FAKE_VENV_PYTHON = LOGGER + """
import pathlib, signal, time
arguments = sys.argv[1:]
settings = {name: value for name, value in os.environ.items() if name.startswith(("ANSIBLE_", "PYTHON"))}
if arguments[:2] == ["-m", "pip"]:
    log("pip", env=settings)
    if os.environ.get("FAKE_PIP_FAILS"):
        print("ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.", file=sys.stderr)
        sys.exit(1)
    sys.exit(0)
if arguments[:3] == ["-m", "ansible", "galaxy"]:
    log("galaxy", env=settings)
    (pathlib.Path(arguments[arguments.index("-p") + 1]) / "ansible_collections").mkdir(parents=True)
    sys.exit(0)
if arguments[:3] == ["-m", "ansible", "playbook"]:
    log("playbook", env=settings)
    print("PLAY [Configure Nebula] *****")
    if os.environ.get("FAKE_PLAYBOOK_ECHO"):
        print("TASK [something] " + os.environ["FAKE_PLAYBOOK_ECHO"])
    for line in json.loads(os.environ.get("FAKE_PLAYBOOK_LINES", "[]")):
        # What the roles print, as the test wrote it.
        print(line)
    if os.environ.get("FAKE_PLAYBOOK_WAIT_FOR"):
        # Holds the roles until the test lets them go on: the update is cut meanwhile.
        print("TASK [waiting for the test]", flush=True)
        deadline = time.monotonic() + 60
        while not os.path.exists(os.environ["FAKE_PLAYBOOK_WAIT_FOR"]) and time.monotonic() < deadline:
            time.sleep(0.05)
    if os.environ.get("FAKE_PLAYBOOK_KILL_FORGE"):
        sys.stdout.flush()
        os.kill(os.getppid(), signal.SIGKILL)
        time.sleep(1)
        sys.exit(0)
    failed = 1 if os.environ.get("FAKE_PLAYBOOK_FAILS") else 0
    # What the role first_light does once Claude is logged in: First Light created, its marker written.
    marker = os.environ.get("FAKE_FIRST_LIGHT_MARKER")
    if not failed and marker and os.path.exists(os.environ["FAKE_DIR"] + "/claude-logged-in"):
        pathlib.Path(marker).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(marker).touch()
    changed = int(os.environ.get("FAKE_PLAYBOOK_CHANGED", "0"))
    # What the nebula_cli role writes: the version of the release applied.
    if not failed and os.environ.get("NEBULA_VERSION_FILE"):
        version_file = pathlib.Path(os.environ["NEBULA_VERSION_FILE"])
        version_file.parent.mkdir(parents=True, exist_ok=True)
        version_file.write_text(pathlib.Path("VERSION").read_text())
    print("PLAY RECAP *****")
    if os.environ.get("ANSIBLE_FORCE_COLOR"):
        # As Ansible colors its recap in a terminal.
        print(f"\\x1b[0;33mserver\\x1b[0m                     : \\x1b[0;32mok=42  \\x1b[0m "
              f"\\x1b[0;33mchanged={changed}   \\x1b[0m unreachable=0    \\x1b[0;31mfailed={failed}   \\x1b[0m "
              "\\x1b[0;36mskipped=3   \\x1b[0m rescued=0    ignored=0   ")
    else:
        print(f"server                     : ok=42   changed={changed}    unreachable=0    failed={failed}    "
              "skipped=3    rescued=0    ignored=0")
    sys.exit(2 if failed else 0)
sys.exit(2)
"""

FAKE_APT_GET = LOGGER + """
import shutil
log("apt-get")
if "python3-venv" in sys.argv:
    open(os.environ["FAKE_DIR"] + "/python3-venv", "w").close()
if "ufw" in sys.argv and os.environ.get("FAKE_BIN"):
    shutil.copy(os.environ["FAKE_DIR"] + "/ufw", os.environ["FAKE_BIN"] + "/ufw")
if "wireguard-tools" in sys.argv and os.environ.get("FAKE_BIN") and os.path.exists(os.environ["FAKE_DIR"] + "/wg"):
    # wg, set aside by a test (FAKE_DIR/wg), comes with its package.
    shutil.copy(os.environ["FAKE_DIR"] + "/wg", os.environ["FAKE_BIN"] + "/wg")
"""

# The processes above the Forge (ps -eo pid=,ppid=,comm=): its parent is the Forge, under sudo, bash and the two
# processes of sshd of the session of the owner, unless FAKE_NO_SSH.
FAKE_PS = LOGGER + """
log("ps")
forge = os.getppid()
if os.environ.get("FAKE_NO_SSH"):
    print(f"{forge} 1 python3")
else:
    print(f"{forge} 4300 python3\\n4300 4243 sudo\\n4243 4242 bash\\n4242 4241 sshd-session\\n4241 900 sshd-session\\n"
          "900 1 sshd")
print("1 0 systemd")
"""

# What sshd wrote for the session: FAKE_SSH_METHOD (publickey), FAKE_SSH_USER (ubuntu) and FAKE_SSH_FROM
# (198.51.100.7), nothing with FAKE_SSH_NO_JOURNAL. Asked for the sessions sshd accepted (SYSLOG_IDENTIFIER), the lines
# of the connections of FAKE_DIR/ssh-connections.json (see FAKE_SS) accepted since --since=@<seconds>, but those
# marked unaccepted, and the session of the owner.
FAKE_JOURNALCTL = LOGGER + """
import pathlib
log("journalctl")
if "SYSLOG_IDENTIFIER=sshd-session" in sys.argv:
    since = 0.0
    for argument in sys.argv:
        if argument.startswith("--since=@"):
            since = float(argument[len("--since=@"):])
    print("Accepted publickey for ubuntu from 198.51.100.7 port 51515 ssh2: ED25519 SHA256:abcdefTheKeyOfTheTest")
    path = pathlib.Path(os.environ["FAKE_DIR"]) / "ssh-connections.json"
    connections = json.loads(path.read_text())["connections"] if path.exists() else []
    for connection in connections:
        if connection["at"] >= since and connection["accepted"]:
            print(f"Accepted {connection['method']} for {connection['user']} from {connection['from']} port "
                  f"{connection['port']} ssh2: ED25519 SHA256:abcdefTheKeyOfTheTest")
elif "_PID=4241" in sys.argv and not os.environ.get("FAKE_SSH_NO_JOURNAL"):
    method = os.environ.get("FAKE_SSH_METHOD", "publickey")
    user = os.environ.get("FAKE_SSH_USER", "ubuntu")
    address = os.environ.get("FAKE_SSH_FROM", "198.51.100.7")
    print(f"Connection from {address} port 51515 on 203.0.113.10 port 22")
    print(f"Accepted {method} for {user} from {address} port 51515 ssh2: ED25519 SHA256:abcdefTheKeyOfTheTest")
"""

# The users: each has its home in FAKE_DIR/home/<user> and the uid FAKE_UID (1000); none once userdel deleted it.
FAKE_GETENT = LOGGER + """
log("getent")
user = sys.argv[-1]
if os.path.exists(os.path.join(os.environ["FAKE_DIR"], f"deleted-{user}")):
    sys.exit(2)
uid = os.environ.get("FAKE_UID", "1000")
print(f"{user}:x:{uid}:{uid}::{os.environ['FAKE_DIR']}/home/{user}:/bin/bash")
"""

# pgrep --uid <user> --list-full: the user runs a process for the FAKE_USER_PROCESSES first calls (0), then none.
FAKE_PGREP = LOGGER + """
import pathlib
maybe_kill_forge("pgrep " + " ".join(sys.argv[1:]))
log("pgrep")
counter = pathlib.Path(os.environ["FAKE_DIR"]) / "pgrep-calls"
calls = int(counter.read_text()) + 1 if counter.exists() else 1
counter.write_text(str(calls))
if calls <= int(os.environ.get("FAKE_USER_PROCESSES", "0")):
    print(f"4242 sshd-session: {sys.argv[2]}@pts/0")
    sys.exit(0)
sys.exit(1)
"""

# userdel: the user no longer exists for getent.
FAKE_USERDEL = LOGGER + """
maybe_kill_forge("userdel " + " ".join(sys.argv[1:]))
log("userdel")
open(os.path.join(os.environ["FAKE_DIR"], f"deleted-{sys.argv[-1]}"), "w").close()
"""

# sshd -T: a hardened sshd, changed by FAKE_SSHD (JSON), then by the file of the Forge in the folder of sshd, then by
# FAKE_SSHD_FIRST (a file read before the Forge's). It listens on 10.8.0.1:22 alone once 01-nebula-listen.conf is
# there, on every address otherwise. sshd -t fails with FAKE_SSHD_T_FAILS, and with FAKE_SSHD_T_FAILS_LISTEN while
# 01-nebula-listen.conf is there.
FAKE_SSHD = LOGGER + """
import pathlib
maybe_kill_forge("sshd " + " ".join(sys.argv[1:]))
log("sshd")
folder = pathlib.Path(os.environ.get("NEBULA_FORGE_SSHD_CONFIG_DIR", "/nonexistent"))
if "-t" in sys.argv:
    if os.environ.get("FAKE_SSHD_T_FAILS"):
        print("/etc/ssh/sshd_config.d/00-nebula.conf line 2: Bad configuration option: Nope", file=sys.stderr)
        sys.exit(255)
    if os.environ.get("FAKE_SSHD_T_FAILS_LISTEN") and (folder / "01-nebula-listen.conf").exists():
        print("/etc/ssh/sshd_config.d/01-nebula-listen.conf line 4: Bad listen address", file=sys.stderr)
        sys.exit(255)
    sys.exit(0)
values = {"port": ["22"], "passwordauthentication": ["no"], "kbdinteractiveauthentication": ["no"],
          "permitrootlogin": ["no"], "authorizedkeysfile": [".ssh/authorized_keys .ssh/authorized_keys2"]}
values["listenaddress"] = (["10.8.0.1:22"] if (folder / "01-nebula-listen.conf").exists()
                           else ["[::]:22", "0.0.0.0:22"])
values.update(json.loads(os.environ.get("FAKE_SSHD") or "{}"))
written = folder / "00-nebula.conf"
if written.exists():
    for line in written.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            key, value = line.split(None, 1)
            values[key.lower()] = [value]
values.update(json.loads(os.environ.get("FAKE_SSHD_FIRST") or "{}"))
for key, items in values.items():
    for value in items:
        print(f"{key} {value}")
"""

# systemctl: every unit is active, unless FAKE_SYSTEMCTL_INACTIVE; the calls of FAKE_SYSTEMCTL_REFUSE (a JSON list of
# argument lists) fail.
FAKE_SYSTEMCTL = LOGGER + """
maybe_kill_forge("systemctl " + " ".join(sys.argv[1:]))
log("systemctl")
if sys.argv[1:2] == ["is-active"] and os.environ.get("FAKE_SYSTEMCTL_INACTIVE"):
    sys.exit(3)
if sys.argv[1:] in json.loads(os.environ.get("FAKE_SYSTEMCTL_REFUSE") or "[]"):
    print("Failed: refused by the test", file=sys.stderr)
    sys.exit(1)
"""

# UFW, its state in FAKE_DIR/ufw.json: on with FAKE_UFW_ACTIVE until it is changed, the rules of FAKE_UFW_RULES (a JSON
# list of argument lists of ufw allow) at first. A simple rule (allow 22/tcp) holds an IPv4 and an IPv6 rule, as ufw
# does; status numbered lists them as ufw does, and delete <number> deletes one.
FAKE_UFW = LOGGER + """
import pathlib
maybe_kill_forge("ufw " + " ".join(sys.argv[1:]))
log("ufw")
path = pathlib.Path(os.environ["FAKE_DIR"]) / "ufw.json"
def added(argv):
    return [{"argv": argv, "v6": False}] + ([] if argv[0] == "in" else [{"argv": argv, "v6": True}])
if path.exists():
    state = json.loads(path.read_text())
else:
    rules = []
    for argv in json.loads(os.environ.get("FAKE_UFW_RULES") or "[]"):
        rules += added(argv)
    state = {"active": bool(os.environ.get("FAKE_UFW_ACTIVE")), "rules": rules, "defaults": {}}
def ordered():
    return [rule for rule in state["rules"] if not rule["v6"]] + [rule for rule in state["rules"] if rule["v6"]]
def line(number, rule):
    argv = rule["argv"]
    comment = argv[argv.index("comment") + 1] if "comment" in argv else None
    if argv[0] == "in":
        to = f"{argv[argv.index('port') + 1]}/{argv[argv.index('proto') + 1]} on {argv[argv.index('on') + 1]}"
        source = argv[argv.index("from") + 1]
    else:
        to, source = argv[0] + (" (v6)" if rule["v6"] else ""), "Anywhere" + (" (v6)" if rule["v6"] else "")
    text = f"[{number:2}] {to:<26} ALLOW IN    {source:<26}"
    return text + (f" # {comment}" if comment else "")
arguments = sys.argv[1:]
if arguments == ["status"]:
    print("Status: active" if state["active"] else "Status: inactive")
elif arguments == ["status", "numbered"]:
    print("Status: active" if state["active"] else "Status: inactive")
    print()
    print("     To                         Action      From")
    print("     --                         ------      ----")
    for number, rule in enumerate(ordered(), 1):
        print(line(number, rule))
    print()
elif arguments[:1] == ["allow"]:
    for rule in added(arguments[1:]):
        if rule not in state["rules"]:
            state["rules"].append(rule)
elif arguments[:2] == ["--force", "delete"]:
    rules = ordered()
    state["rules"].remove(rules[int(arguments[2]) - 1])
elif arguments[:1] == ["default"]:
    state["defaults"][arguments[2]] = arguments[1]
elif arguments == ["--force", "enable"]:
    state["active"] = True
path.write_text(json.dumps(state))
"""

# The clock: synchronized, unless FAKE_NTP_OFF until timedatectl set-ntp true.
FAKE_TIMEDATECTL = LOGGER + """
log("timedatectl")
marker = os.environ["FAKE_DIR"] + "/ntp-on"
if sys.argv[1:2] == ["show"]:
    print("no" if os.environ.get("FAKE_NTP_OFF") and not os.path.exists(marker) else "yes")
elif sys.argv[1:] == ["set-ntp", "true"]:
    open(marker, "w").close()
"""

# ss. The ports in use (ss -Hltnp): FAKE_SS, one line of ss each. What listens on the port of SSH (ss -Hltn): 10.8.0.1
# alone once 01-nebula-listen.conf is there, every address otherwise, or FAKE_SS_LISTEN. The connections established on
# it: the public session of the owner, then those of FAKE_DIR/ssh-connections.json. The owner opens one there (as the
# user FAKE_OWNER_USER, ops, from FAKE_OWNER_FROM, 10.8.0.2, to FAKE_OWNER_TO, 10.8.0.1) the FAKE_OWNER_LOOKS-th (2)
# time the Forge looks, before SSH is closed ("before" in FAKE_OWNER, a list) and after ("after"); FAKE_OWNER_UNACCEPTED:
# sshd accepts none of them, FAKE_OWNER_GONE: each closes at once. Looking after the close is the call "ss after-close"
# of FAKE_KILL_FORGE_AT.
FAKE_SS = LOGGER + """
import pathlib, time
arguments = sys.argv[1:]
listen = pathlib.Path(os.environ.get("NEBULA_FORGE_SSHD_CONFIG_DIR", "/nonexistent")) / "01-nebula-listen.conf"
if "established" in arguments and listen.exists():
    maybe_kill_forge("ss after-close")
log("ss")
if arguments[:1] == ["-Hltnp"]:
    sys.stdout.write(os.environ.get("FAKE_SS", ""))
elif arguments[:1] == ["-Hltn"]:
    if "FAKE_SS_LISTEN" in os.environ:
        sys.stdout.write(os.environ["FAKE_SS_LISTEN"])
    elif listen.exists():
        print("LISTEN 0      4096       10.8.0.1:22        0.0.0.0:*")
    else:
        print("LISTEN 0      4096        0.0.0.0:22        0.0.0.0:*")
        print("LISTEN 0      4096           [::]:22           [::]:*")
elif "established" in arguments:
    phase = "after" if listen.exists() else "before"
    path = pathlib.Path(os.environ["FAKE_DIR"]) / "ssh-connections.json"
    state = json.loads(path.read_text()) if path.exists() else {"connections": [], "looks": {}}
    looks = state["looks"].get(phase, 0) + 1
    state["looks"][phase] = looks
    if phase in os.environ.get("FAKE_OWNER", "").split(",") and looks == int(os.environ.get("FAKE_OWNER_LOOKS", "2")):
        state["connections"].append({
            "from": os.environ.get("FAKE_OWNER_FROM", "10.8.0.2"), "to": os.environ.get("FAKE_OWNER_TO", "10.8.0.1"),
            "user": os.environ.get("FAKE_OWNER_USER", "ops"), "method": "publickey",
            "port": 50000 + len(state["connections"]), "at": time.time(),
            "accepted": not os.environ.get("FAKE_OWNER_UNACCEPTED"), "open": not os.environ.get("FAKE_OWNER_GONE"),
        })
    path.write_text(json.dumps(state))
    print("0      0      203.0.113.10:22      198.51.100.7:51515")
    for connection in state["connections"]:
        if connection["open"]:
            print(f"0      0      {connection['to']}:22      {connection['from']}:{connection['port']}")
"""

# systemd-run: starts the command of the service apart, with the variables of --setenv, its output in
# FAKE_DIR/service.log.
FAKE_SYSTEMD_RUN = LOGGER + """
import subprocess
log("systemd-run")
arguments = sys.argv[1:]
options, command = arguments[:arguments.index("--")], arguments[arguments.index("--") + 1:]
environment = dict(os.environ)
for option in options:
    if option.startswith("--setenv="):
        name, _, value = option[len("--setenv="):].partition("=")
        environment[name] = value
output = open(os.environ["FAKE_DIR"] + "/service.log", "ab")
subprocess.Popen(command, env=environment, stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                 start_new_session=True, cwd="/")
"""

# qrencode: the QR code of what it reads on its standard input, written as "QR-CODE <base64 of the input>", for the
# tests to read what a phone would scan. It notes its arguments alone, never what it reads.
FAKE_QRENCODE = LOGGER + """
import base64
log("qrencode")
print("QR-CODE " + base64.b64encode(sys.stdin.buffer.read()).decode())
"""

# wg: genkey and pubkey make the keys, as the real one (the private key on its standard input, never an argument). On the
# server, after the role wireguard: its peers are the public keys of the Devices of the configuration, plus
# FAKE_WG_STALE (peers left by a reload that did not remove them), less those removed by wg set ... remove (noted in
# FAKE_DIR/wg-removed). FAKE_WG_DOWN: the interface does not exist.
FAKE_WG = LOGGER + "sys.path.insert(0, " + repr(os.path.dirname(os.path.abspath(__file__))) + ")\n" + """
import pathlib
log("wg")
if sys.argv[1:] in (["genkey"], ["pubkey"]):
    # The keys the real wg would give (tests/x25519.py). FAKE_WG_KEYS_FAIL: wg cannot make one.
    import x25519
    if os.environ.get("FAKE_WG_KEYS_FAIL"):
        print("wg: cannot read the random source", file=sys.stderr)
        sys.exit(1)
    print(x25519.private_key() if sys.argv[1] == "genkey" else x25519.public_key(sys.stdin.read()))
    sys.exit(0)
removed_file = pathlib.Path(os.environ["FAKE_DIR"]) / "wg-removed"
removed = set(removed_file.read_text().split()) if removed_file.exists() else set()
arguments = sys.argv[1:]
if os.environ.get("FAKE_WG_DOWN"):
    print("Unable to access interface: No such device", file=sys.stderr)
    sys.exit(1)
if arguments[:1] == ["show"] and arguments[2:] == ["peers"]:
    settings = json.loads(pathlib.Path(os.environ["NEBULA_FORGE_CONFIG"]).read_text())
    peers = [device["wireguard_public_key"] for device in settings.get("nebula_devices", [])]
    peers += os.environ.get("FAKE_WG_STALE", "").split()
    for peer in peers:
        if peer not in removed:
            print(peer)
elif arguments[:1] == ["set"] and arguments[-1] == "remove":
    with open(removed_file, "a") as file:
        file.write(arguments[3] + "\\n")
else:
    sys.exit(2)
"""

# ip -j -4 route get 1.1.1.1: the server goes out with FAKE_IP_SOURCE (203.0.113.10).
FAKE_IP = LOGGER + """
log("ip")
source = os.environ.get("FAKE_IP_SOURCE", "203.0.113.10")
print(json.dumps([{"dst": "1.1.1.1", "gateway": "203.0.113.1", "dev": "eth0", "prefsrc": source}]))
"""

# sudo -iu dev <command>: the command, as dev; nothing else.
FAKE_SUDO = LOGGER + """
log("sudo")
if sys.argv[1:3] != ["-iu", "dev"]:
    sys.exit(1)
try:
    os.execvp(sys.argv[3], sys.argv[3:])
except OSError:
    sys.exit(127)
"""

# runuser -u dev -- <command>: the command, as dev.
FAKE_RUNUSER = LOGGER + """
log("runuser")
if sys.argv[1:3] != ["-u", "dev"] or "--" not in sys.argv:
    sys.exit(1)
command = sys.argv[sys.argv.index("--") + 1:]
try:
    os.execvp(command[0], command)
except OSError:
    sys.exit(127)
"""

# Claude Code of the platform (NEBULA_FORGE_CLAUDE): logged in with claude.ai once FAKE_DIR/claude-logged-in exists;
# auth login creates it, but for its FAKE_CLAUDE_LOGIN_FAILS first calls. It never reads its input.
FAKE_CLAUDE = LOGGER + """
import pathlib
maybe_kill_forge("claude " + " ".join(sys.argv[1:]))
log("claude")
marker = pathlib.Path(os.environ["FAKE_DIR"]) / "claude-logged-in"
if sys.argv[1:] == ["auth", "status", "--json"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"} if marker.exists() else {"loggedIn": False}))
elif sys.argv[1:] == ["auth", "login", "--claudeai"]:
    counter = pathlib.Path(os.environ["FAKE_DIR"]) / "claude-logins"
    calls = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(calls))
    print("Browser didn't open? Use the url below to sign in: https://claude.ai/oauth/authorize?code=true")
    print("Paste code here if prompted >")
    if calls > int(os.environ.get("FAKE_CLAUDE_LOGIN_FAILS", "0")):
        marker.touch()
        print("Login successful.")
    else:
        print("OAuth error: invalid code", file=sys.stderr)
        sys.exit(1)
else:
    sys.exit(2)
"""

# restic --no-cache cat config: FAKE_RESTIC says what the bucket holds: empty (exit 10, the default), exists (0), wrong
# (12, the password does not open it), error (1) or silent (it answers nothing). It notes the names of the variables of restic it was given, never
# their values.
FAKE_RESTIC = LOGGER + """
names = sorted(name for name in os.environ if name.startswith(("RESTIC_", "AWS_")))
log("restic", variables=names)
answer = os.environ.get("FAKE_RESTIC", "empty")
if answer == "silent":
    import time
    time.sleep(30)
if answer == "error":
    print("Fatal: unable to open repository: Access Denied", file=sys.stderr)
sys.exit({"exists": 0, "empty": 10, "wrong": 12, "error": 1}[answer])
"""

# nebula-backup (roles/backup): state says FAKE_BACKUP_STATE (new), in-service once start-fresh or restore ran.
# restic snapshots lists FAKE_BACKUP_SNAPSHOTS (JSON; one snapshot of old-server by default), restic ls --json <id>
# <folder> the paths of FAKE_BACKUP_LS ({folder: [paths]}) in that folder; restore <id> refuses an id that is neither
# latest nor the start of a listed one.
FAKE_NEBULA_BACKUP = LOGGER + """
import pathlib
maybe_kill_forge("nebula-backup " + " ".join(sys.argv[1:]))
log("nebula-backup")
marker = pathlib.Path(os.environ["FAKE_DIR"]) / "backup-in-service"
snapshots = json.loads(os.environ.get("FAKE_BACKUP_SNAPSHOTS") or json.dumps([
    {"id": "a1b2c3d4" + "0" * 56, "short_id": "a1b2c3d4", "time": "2026-11-27T03:00:05.123Z", "hostname": "old-server"},
]))
arguments = sys.argv[1:]
if arguments == ["state"]:
    print("in-service" if marker.exists() else os.environ.get("FAKE_BACKUP_STATE", "new"))
elif arguments == ["start-fresh"]:
    marker.touch()
elif arguments[:2] == ["restic", "snapshots"]:
    print(json.dumps(snapshots))
elif arguments[:3] == ["restic", "ls", "--json"]:
    folder = arguments[4]
    print(json.dumps({"struct_type": "snapshot", "id": arguments[3]}))
    for path in json.loads(os.environ.get("FAKE_BACKUP_LS") or "{}").get(folder, []):
        print(json.dumps({"struct_type": "node", "path": path}))
elif arguments[:1] == ["restore"] and len(arguments) == 2:
    if arguments[1] != "latest" and not any(entry["id"].startswith(arguments[1]) for entry in snapshots):
        print(f"nebula-backup: restic restore failed: no snapshot {arguments[1]}", file=sys.stderr)
        sys.exit(1)
    marker.touch()
    print(f"Snapshot {arguments[1]} restored: this server backs up from now on.")
else:
    sys.exit(2)
"""

# nebula, the CLI of the platform (sudo -iu dev nebula proto delete first-light): notes its arguments.
FAKE_NEBULA = LOGGER + """
log("nebula")
"""

# gpg: with FAKE_GPG_REAL (the GnuPG of the machine), notes its call, then runs it as it is called (the pipe of the
# passphrase and the standard input inherited). Otherwise a stand-in of the tests alone, no cryptography: a keyed hash
# of the passphrase marks a wrong one, another the content, so that a wrong passphrase, a changed file and a file that
# is no message are told apart as gpg tells them, with its status lines. It notes the names of its variables, never a
# value, and never reads the passphrase but from its pipe.
FAKE_GPG = LOGGER + """
import base64, hashlib, hmac
real = os.environ.get("FAKE_GPG_REAL")
if real:
    log("gpg", variables=sorted(os.environ))
    os.execv(real, [real, *sys.argv[1:]])
arguments = sys.argv[1:]
descriptor = int(arguments[arguments.index("--passphrase-fd") + 1])
with os.fdopen(descriptor, "rb") as pipe:
    phrase = pipe.read().split(b"\\n")[0]
# Whether the passphrase reached gpg another way too: an argument, or a variable of its environment.
elsewhere = bool(phrase) and any(phrase.decode() in value for value in [*arguments, *os.environ.values()])
log("gpg", variables=sorted(os.environ), phrase_elsewhere=elsewhere)
data = sys.stdin.buffer.read()
key = hashlib.sha256(b"fake-gpg-key" + phrase).digest()
check = hashlib.sha256(b"fake-gpg-check" + key).digest()[:8]

def stream(length):
    out, counter = b"", 0
    while len(out) < length:
        out += hashlib.sha256(key + counter.to_bytes(8, "big")).digest()
        counter += 1
    return out[:length]

def status(*lines):
    for line in lines:
        print(f"[GNUPG:] {line}", file=sys.stderr)

if "--symmetric" in arguments:
    body = bytes(a ^ b for a, b in zip(data, stream(len(data))))
    mac = hmac.new(key, body, "sha256").digest()
    comment = arguments[arguments.index("--comment") + 1] if "--comment" in arguments else ""
    encoded = base64.b64encode(b"FAKEGPG" + check + mac + body).decode()
    lines = [encoded[index:index + 64] for index in range(0, len(encoded), 64)]
    sys.stdout.write("-----BEGIN PGP MESSAGE-----\\nComment: " + comment + "\\n\\n" + "\\n".join(lines)
                     + "\\n-----END PGP MESSAGE-----\\n")
    status("BEGIN_ENCRYPTION 2 9", "END_ENCRYPTION")
    sys.exit(0)
text = data.decode(errors="replace")
try:
    inner = text.split("-----BEGIN PGP MESSAGE-----", 1)[1].split("-----END PGP MESSAGE-----", 1)[0]
    raw = base64.b64decode("".join(inner.split("\\n\\n", 1)[1].split()), validate=True)
    assert raw.startswith(b"FAKEGPG")
except Exception:
    print("gpg: no valid OpenPGP data found.", file=sys.stderr)
    status("NODATA 1", "FAILURE gpg-exit 33554433")
    sys.exit(2)
raw = raw[len(b"FAKEGPG"):]
stored_check, mac, body = raw[:8], raw[8:40], raw[40:]
status("NEED_PASSPHRASE_SYM 9 3 10", "BEGIN_DECRYPTION", "DECRYPTION_INFO 2 9 0 0")
if not hmac.compare_digest(stored_check, check):
    status("ERROR symkey_decrypt.maybe_error 11_BAD_PASSPHRASE", "DECRYPTION_FAILED")
    print("gpg: decryption failed: Bad session key", file=sys.stderr)
    status("END_DECRYPTION")
    sys.exit(2)
if not hmac.compare_digest(mac, hmac.new(key, body, "sha256").digest()):
    print("gpg: WARNING: encrypted message has been manipulated!", file=sys.stderr)
    status("BADMDC", "DECRYPTION_FAILED", "END_DECRYPTION")
    sys.exit(2)
sys.stdout.buffer.write(bytes(a ^ b for a, b in zip(body, stream(len(body)))))
status("DECRYPTION_OKAY", "GOODMDC", "END_DECRYPTION")
"""

FAKES = {
    "apt-get": FAKE_APT_GET,
    "ps": FAKE_PS,
    "journalctl": FAKE_JOURNALCTL,
    "getent": FAKE_GETENT,
    "sshd": FAKE_SSHD,
    "systemctl": FAKE_SYSTEMCTL,
    "ufw": FAKE_UFW,
    "timedatectl": FAKE_TIMEDATECTL,
    "ss": FAKE_SS,
    "systemd-run": FAKE_SYSTEMD_RUN,
    "qrencode": FAKE_QRENCODE,
    "wg": FAKE_WG,
    "ip": FAKE_IP,
    "pgrep": FAKE_PGREP,
    "userdel": FAKE_USERDEL,
    "sudo": FAKE_SUDO,
    "runuser": FAKE_RUNUSER,
    "claude": FAKE_CLAUDE,
    "restic": FAKE_RESTIC,
    "nebula-backup": FAKE_NEBULA_BACKUP,
    "nebula": FAKE_NEBULA,
    "gpg": FAKE_GPG,
}
# The GnuPG of the machine of the tests, for the tests that prove the Recovery Kit with the real one (FAKE_GPG_REAL).
REAL_GPG = shutil.which("gpg")

class FakeCloudflare:
    """The API of Cloudflare that the Forge calls (cloudflare.py), served on 127.0.0.1 for the length of a test, its
    resources in memory. Each token has its permissions: tunnel, access_apps, access_org, access_audit, dns; an unknown
    or revoked token is answered 401, a missing permission 403, as Cloudflare does. Every request is noted
    (self.requests: method, path, query, body, token).

        cloudflare = FakeCloudflare(self)           # stopped at the end of the test
        cloudflare.add_token(ADMIN, ADMIN_PERMISSIONS)
        self.env["NEBULA_FORGE_CLOUDFLARE_API"] = cloudflare.url
    """

    ACCOUNT = "0123456789abcdef0123456789abcdef"
    ZONE = "fedcba9876543210fedcba9876543210"
    ROUTES = (
        ("zones", r"/zones", "dns"),
        ("records", r"/zones/(?P<zone>\w+)/dns_records(?:/(?P<id>[\w-]+))?", "dns"),
        ("organization", r"/accounts/(?P<account>\w+)/access/organizations", "access_org"),
        ("identity_providers", r"/accounts/(?P<account>\w+)/access/identity_providers(?:/(?P<id>[\w-]+))?",
         "access_org"),
        ("policies", r"/accounts/(?P<account>\w+)/access/policies(?:/(?P<id>[\w-]+))?", "access_apps"),
        ("apps", r"/accounts/(?P<account>\w+)/access/apps(?:/(?P<id>[\w-]+))?", "access_apps"),
        ("users", r"/accounts/(?P<account>\w+)/access/users", "access_audit"),
        ("tunnels", r"/accounts/(?P<account>\w+)/cfd_tunnel", "tunnel"),
        ("tunnel_configuration", r"/accounts/(?P<account>\w+)/cfd_tunnel/(?P<id>[\w-]+)/configurations", "tunnel"),
        ("verify", r"/user/tokens/verify", None),
        ("account_verify", r"/accounts/(?P<account>\w+)/tokens/verify", None),
    )

    def __init__(self, test, domain="example.test"):
        import http.server
        import re
        import threading

        self.domain = domain
        self.tokens = {}
        self.revoked = set()
        self.revoked_at_verify = set()
        self.zones = [{"id": self.ZONE, "name": domain, "status": "active", "account": {"id": self.ACCOUNT}}]
        # Zero Trust set up, with the fields the API computes and an inactivity rule of service tokens that is off.
        self.organization = {
            "name": "team", "auth_domain": "team.cloudflareaccess.com", "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z", "is_ui_read_only": False, "has_migrated_private_apps": False,
            "service_token_inactivity": {"enabled": False, "duration": None},
        }
        self.collections = {"identity_providers": [], "policies": [], "apps": [], "tunnels": [], "records": []}
        self.configurations = {}
        self.secrets = {}
        self.requests = []
        self.routes = [(name, re.compile(rf"^/client/v4{pattern}$"), permission) for name, pattern, permission
                       in self.ROUTES]
        self.counter = 0
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *arguments):
                pass

            def answer(self):
                fake.handle(self)

            do_GET = do_POST = do_PUT = do_DELETE = answer

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        test.addCleanup(self.server.server_close)
        test.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/client/v4"

    def add_token(self, token, permissions):
        self.tokens[token] = set(permissions)

    def writes(self):
        return [(request["method"], request["path"]) for request in self.requests if request["method"] != "GET"]

    def items(self, collection, **match):
        return [item for item in self.collections[collection] if all(item.get(k) == v for k, v in match.items())]

    def new_id(self, uuid=True):
        self.counter += 1
        return f"00000000-0000-4000-8000-{self.counter:012d}" if uuid else f"{self.counter:032x}"

    def handle(self, handler):
        import urllib.parse

        url = urllib.parse.urlsplit(handler.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        length = int(handler.headers.get("Content-Length") or 0)
        body = json.loads(handler.rfile.read(length)) if length else None
        authorization = handler.headers.get("Authorization", "")
        token = authorization[len("Bearer "):] if authorization.startswith("Bearer ") else None
        self.requests.append({"method": handler.command, "path": url.path, "query": query, "body": body,
                              "token": token})
        status, document = self.route(handler.command, url.path, query, body, token)
        data = json.dumps(document).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    @staticmethod
    def error(status, code, message):
        return status, {"success": False, "errors": [{"code": code, "message": message}], "result": None}

    @staticmethod
    def ok(result, listing=False):
        document = {"success": True, "errors": [], "result": result}
        if listing:
            document["result_info"] = {"page": 1, "per_page": 1000, "count": len(result), "total_pages": 1}
        return 200, document

    def route(self, method, path, query, body, token):
        for name, pattern, permission in self.routes:
            match = pattern.match(path)
            if match:
                break
        else:
            return self.error(404, 7003, "No route for that URI")
        # The owner revoked these tokens by the time the Forge checks them.
        if name in ("verify", "account_verify") and token in self.revoked_at_verify:
            self.revoked.add(token)
        if token not in self.tokens or token in self.revoked:
            return self.error(401, 1000, "Invalid API Token")
        if name in ("verify", "account_verify"):
            return self.ok({"id": "token-id", "status": "active"})
        if permission not in self.tokens[token]:
            return self.error(403, 10000, "Authentication error")
        arguments = {key: value for key, value in match.groupdict().items() if value is not None}
        if arguments.get("account", self.ACCOUNT) != self.ACCOUNT or arguments.get("zone", self.ZONE) != self.ZONE:
            return self.error(403, 10000, "Authentication error")
        return getattr(self, f"on_{name}")(method, query, body, arguments.get("id"))

    def on_zones(self, method, query, body, _):
        return self.ok([zone for zone in self.zones if zone["name"] == query.get("name")], listing=True)

    def on_organization(self, method, query, body, _):
        if self.organization is None:
            return self.error(404, 12130, "access.api.error.not_found: organization not found")
        if method == "PUT":
            refused = [key for key in ("created_at", "updated_at", "is_ui_read_only", "has_migrated_private_apps")
                       if key in body]
            inactivity = body.get("service_token_inactivity")
            if refused or (inactivity is not None and inactivity.get("duration") is None):
                return self.error(400, 12000, f"invalid fields {refused or ['service_token_inactivity']}")
            self.organization = {**self.organization, **body}
        return self.ok(self.organization)

    def collection(self, name, method, body, item_id, match=None):
        items = self.collections[name]
        if method == "GET":
            return self.ok([item for item in items if all(item.get(k) == v for k, v in (match or {}).items())],
                           listing=True)
        if method == "POST":
            item = {**copy_json(body), "id": self.new_id(), "created_at": "2026-11-28T00:00:00Z"}
            items.append(item)
            return self.ok(item)
        if method == "PUT":
            for index, item in enumerate(items):
                if item["id"] == item_id:
                    items[index] = {**copy_json(body), "id": item_id, "created_at": item["created_at"]}
                    return self.ok(items[index])
            return self.error(404, 7003, "not found")
        return self.error(405, 10000, "method not allowed")

    def on_identity_providers(self, method, query, body, item_id):
        return self.collection("identity_providers", method, body, item_id)

    def on_policies(self, method, query, body, item_id):
        return self.collection("policies", method, body, item_id)

    def on_apps(self, method, query, body, item_id):
        return self.collection("apps", method, body, item_id)

    def on_users(self, method, query, body, _):
        return self.ok([], listing=True)

    def on_records(self, method, query, body, item_id):
        return self.collection("records", method, body, item_id, {"name": query["name"]} if "name" in query else None)

    def on_tunnels(self, method, query, body, _):
        if method == "POST":
            tunnel = {"id": self.new_id(), "name": body["name"], "config_src": body["config_src"],
                      "status": "inactive", "created_at": "2026-11-28T00:00:00Z"}
            self.secrets[tunnel["id"]] = body["tunnel_secret"]
            self.collections["tunnels"].append(tunnel)
            return self.ok(tunnel)
        return self.ok([tunnel for tunnel in self.collections["tunnels"] if tunnel["name"] == query.get("name")],
                       listing=True)

    def on_tunnel_configuration(self, method, query, body, tunnel_id):
        if method == "PUT":
            self.configurations[tunnel_id] = copy_json(body["config"])
        return self.ok({"tunnel_id": tunnel_id, "config": self.configurations.get(tunnel_id), "version": 1})


def copy_json(value):
    return json.loads(json.dumps(value))


# The healthy server of the Checkup (make_checked_server): its files, and what the programs that read answer, keyed
# by their arguments. Each test of nebula doctor breaks one thing; the update runs the Checkup on it at its end.

# A program of the system that reads: its answer for its arguments, from FAKE_ANSWERS; absent, it fails.
FAKE_READER = LOGGER + """
log(os.path.basename(sys.argv[0]))
answers = json.load(open(os.environ["FAKE_ANSWERS"]))
answer = answers.get(" ".join([os.path.basename(sys.argv[0]), *sys.argv[1:]]))
if answer is None:
    print("fake: no answer", file=sys.stderr)
    sys.exit(1)
sys.stdout.write(answer.get("stdout", ""))
sys.exit(answer.get("status", 0))
"""
READERS = ("sshd", "ss", "ufw", "iptables", "ip6tables", "systemctl", "docker", "ip")

SSHD_T = """port 22
permitrootlogin no
pubkeyauthentication yes
passwordauthentication no
kbdinteractiveauthentication no
permitemptypasswords no
authenticationmethods publickey
listenaddress 10.8.0.1:22
"""
SS = """LISTEN 0 4096 10.8.0.1:22 0.0.0.0:*
LISTEN 0 4096 127.0.0.53%lo:53 0.0.0.0:*
LISTEN 0 4096 [::1]:8080 [::]:*
LISTEN 0 4096 172.30.0.1:8443 0.0.0.0:*
"""
UFW_STATUS = """Status: active
Logging: on (low)
Default: deny (incoming), allow (outgoing), deny (routed)
New profiles: skip
"""
UFW_ADDED = """Added user rules (see 'ufw status' for running firewall):
ufw allow 443/udp comment 'WireGuard'
ufw allow in on wg0 from 10.8.0.0/24 to any port 22 proto tcp comment 'SSH from the Devices'
ufw allow from 172.30.0.2 to 172.30.0.1 port 8443 proto tcp comment 'Observatory from Traefik'
"""
DOCKER_USER = """-N DOCKER-USER
-A DOCKER-USER -i eth0 -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN
-A DOCKER-USER -i eth0 -j DROP
"""
FORWARD = "-P FORWARD DROP\n-A FORWARD -j DOCKER-USER\n-A FORWARD -j DOCKER-FORWARD\n"
DOCKER_INFO = {"SecurityOptions": ["name=apparmor", "name=seccomp,profile=builtin", "name=userns", "name=cgroupns"],
               "Driver": "overlay2", "DockerRootDir": "/var/lib/docker/400000.400000"}
DAEMON = {
    "ip": "127.0.0.1",
    "default-network-opts": {"bridge": {"com.docker.network.bridge.host_binding_ipv4": "127.0.0.1"}},
    "firewall-backend": "iptables",
    "userns-remap": "nebula-userns",
    "features": {"containerd-snapshotter": False},
    "builder": {"entitlements": {"network-host": False, "security-insecure": False}},
}

ANSWERS = {
    "sshd -T": SSHD_T,
    "ss -H -t -l -n": SS,
    "ufw status verbose": UFW_STATUS,
    "ufw show added": UFW_ADDED,
    "iptables --version": "iptables v1.8.11 (nf_tables)\n",
    "iptables -S DOCKER-USER": DOCKER_USER,
    "ip6tables -S DOCKER-USER": DOCKER_USER,
    "iptables -S FORWARD": FORWARD,
    "ip6tables -S FORWARD": FORWARD,
    "systemctl is-active nebula-docker-lock.service": "active\n",
    "systemctl is-active docker.service": "active\n",
    "systemctl is-enabled nebula-docker-lock.service": "enabled\n",
    "systemctl is-enabled docker.service": "enabled\n",
    "systemctl show docker.service --property=Requires --property=After":
        "Requires=nebula-docker-lock.service containerd.service\nAfter=nebula-docker-lock.service network-online.target\n",
    "docker info --format {{json .}}": json.dumps(DOCKER_INFO) + "\n",
    "docker network inspect devices --format {{json .IPAM.Config}}":
        json.dumps([{"Subnet": "172.30.0.0/24", "Gateway": "172.30.0.1"}]) + "\n",
    "ip -j route show default": json.dumps([{"dst": "default", "gateway": "203.0.113.1", "dev": "eth0"}]) + "\n",
    "ip -j address show dev eth0": json.dumps([{"ifname": "eth0", "addr_info": [
        {"family": "inet", "local": "203.0.113.10"}, {"family": "inet6", "local": "fe80::1"}]}]) + "\n",
}

# The files of the healthy server: path, text, mode.
FILES = (
    ("etc/ssh/sshd_config", "Include /etc/ssh/sshd_config.d/*.conf\nPort 22\nPermitRootLogin prohibit-password\n"
                            "Match User sftp\n  PasswordAuthentication yes\n", 0o644),
    ("etc/ssh/sshd_config.d/00-nebula.conf", "# Managed by Ansible\nPermitRootLogin no\nPubkeyAuthentication yes\n"
                                             "PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
                                             "PermitEmptyPasswords no\nAuthenticationMethods publickey\n", 0o644),
    ("etc/ssh/sshd_config.d/01-nebula-listen.conf", "ListenAddress 10.8.0.1\n", 0o644),
    ("etc/ufw/ufw.conf", "ENABLED=yes\nLOGLEVEL=low\n", 0o644),
    ("etc/default/ufw", 'IPV6=yes\nDEFAULT_INPUT_POLICY="DROP"\n', 0o644),
    ("etc/docker/daemon.json", json.dumps(DAEMON, indent=2), 0o644),
    ("etc/nebula/nebula.conf", "[nebula]\n# A Preview is served on <subdomain>.<domain>.\ndomain = example.test\n", 0o644),
    ("etc/nebula/docker-user.rules", DOCKER_USER, 0o644),
    ("etc/wireguard/wg0.conf", "[Interface]\nPrivateKey = secret\n", 0o600),
    ("etc/traefik/cloudflare-dns-token", "token\n", 0o600),
    ("etc/nebula/github-app.pem", "key\n", 0o640),
    ("etc/nebula/code-server/config.yaml", "hashed-password: x\n", 0o640),
    ("etc/nebula/backup.conf", "password\n", 0o600),
    ("home/dev/.config/nebula/observatory.json", "{}\n", 0o600),
    ("home/dev/.config/nebula/mcp.env", "NEBULA_MCP_X=y\n", 0o600),
    ("home/dev/.config/nebula/mcp/shop.env", "NEBULA_MCP_X=y\n", 0o600),
    ("home/dev/.config/nebula/connection-keys/7.pem", "key\n", 0o600),
)
FOLDERS = (("home/dev/.config/nebula", 0o700), ("home/dev/.config/nebula/connection-keys", 0o700),
           ("etc/wireguard", 0o700))


class Resolver(http.server.BaseHTTPRequestHandler):
    """The resolver of DNS over HTTPS: answers the DS question of the test, as its server says."""

    def do_GET(self):
        self.server.questions.append(self.path)
        body = json.dumps(self.server.answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/dns-json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *arguments):
        pass


SIGNED = {"Status": 0, "AD": True, "Answer": [{"name": "example.test.", "type": 43, "data": "2371 13 2 ABCDEF"}]}
UNSIGNED = {"Status": 0, "AD": False, "Authority": [{"name": "test.", "type": 6}]}


class FakeGitHub(http.server.ThreadingHTTPServer):
    """The API of GitHub for the releases, and the downloads of their files, on the loopback address: routes (path with
    its query: status, body) set by the test. Each request is noted, with its Authorization header."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), FakeGitHubHandler)
        self.routes = {}
        self.requests = []

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class FakeGitHubHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append({"path": self.path, "authorization": self.headers.get("Authorization")})
        status, body = self.server.routes.get(self.path, (404, b'{"message": "Not Found"}'))
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *arguments):
        pass


REPOSITORY = "LuckyFox31/Nebula-forge"

# gh attestation verify, as for a real release of the repository: the attestation of the archive it is given (its
# SHA-256, the tag of its name), unless the archive is named in forged beside it (one name per line), whose
# attestation gh refuses. The Forge gives gh an environment of its own: it notes its arguments in gh-calls.jsonl beside
# it.
FAKE_GH = """
import hashlib, json, os, pathlib, re, sys
here = pathlib.Path(__file__).parent
with open(here / "gh-calls.jsonl", "a") as calls:
    calls.write(json.dumps({"argv": sys.argv[1:], "env": sorted(os.environ)}) + "\\n")
archive = pathlib.Path(sys.argv[3])
forged = here / "forged"
if forged.exists() and archive.name in forged.read_text().split():
    print("Error: verifying with issuer \\"sigstore.dev\\": no matching attestation", file=sys.stderr)
    sys.exit(1)
version = re.fullmatch(r"nebula-(.+)\\.tar\\.gz", archive.name).group(1)
tag = f"refs/tags/v{version}"
repository = "https://github.com/LuckyFox31/Nebula-forge"
print(json.dumps([{"verificationResult": {
    "signature": {"certificate": {"sourceRepositoryURI": repository, "sourceRepositoryRef": tag,
                                  "buildSignerURI": f"{repository}/.github/workflows/release.yml@{tag}",
                                  "runnerEnvironment": "github-hosted"}},
    "statement": {"subject": [{"name": archive.name,
                               "digest": {"sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}}]}}}]))
"""


UBUNTU = 'PRETTY_NAME="Ubuntu 26.04 LTS"\nNAME="Ubuntu"\nVERSION_ID="26.04"\nID=ubuntu\nID_LIKE=debian\n'
OWNER_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITheKeyOfTheOwnerOfTheTest owner@laptop"


class ForgeTest(unittest.TestCase):
    """A server in a temporary folder, where the user of the test is root."""

    maxDiff = None

    def setUp(self):
        # Resolved: on macOS the temporary folder is behind a link, which the Forge resolves.
        self.root = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.bin_dir = self.root / "bin"
        self.fake_dir = self.root / "fakes"
        for folder in (self.bin_dir, self.fake_dir):
            folder.mkdir()
        self.log = self.root / "calls.jsonl"
        self.config_path = self.root / "etc/nebula/forge/config.json"
        self.state_path = self.root / "var/lib/nebula-forge/state.json"
        self.status_path = self.root / "etc/nebula/forge-status.json"
        self.forge_dir = self.root / "opt/nebula-forge"
        self.system_python = self.fake("python3", FAKE_SYSTEM_PYTHON, folder=self.fake_dir)
        venv_python = self.fake("venv-python", FAKE_VENV_PYTHON, folder=self.fake_dir)
        for name, source in FAKES.items():
            self.fake(name, source)
        self.env = {
            "PATH": f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.root / "home"),
            "LANG": "C.UTF-8",
            # The plain sentences, even where the Forge writes to a terminal (its session): forge_in_a_terminal
            # alone reads the colors.
            "NO_COLOR": "1",
            "NEBULA_FORGE_CONFIG": str(self.config_path),
            "NEBULA_FORGE_STATE": str(self.state_path),
            "NEBULA_FORGE_DIR": str(self.forge_dir),
            "NEBULA_FORGE_PYTHON": str(self.system_python),
            "NEBULA_FORGE_ROOT_UID": str(os.geteuid()),
            "FAKE_LOG": str(self.log),
            "FAKE_DIR": str(self.fake_dir),
            "FAKE_VENV_PYTHON": str(venv_python),
            "TMPDIR": str(self.root),
            "NEBULA_VERSION_FILE": str(self.root / "etc/nebula/version"),
            "NEBULA_FORGE_STATUS": str(self.status_path),
            # Nothing reaches GitHub: a test that reads its releases sets its own fake (forge_support.FakeGitHub).
            "NEBULA_FORGE_GITHUB_API": "http://127.0.0.1:9",
            # Claude Code of the platform, run as dev by the step finish: the fake one.
            "NEBULA_FORGE_CLAUDE": str(self.bin_dir / "claude"),
        }

    def start_github(self):
        """A fake GitHub for the releases (self.publish), and a gh that verifies what it publishes."""
        self.github = FakeGitHub()
        threading.Thread(target=self.github.serve_forever, daemon=True).start()
        self.addCleanup(self.github.server_close)
        self.addCleanup(self.github.shutdown)
        self.gh_dir = self.root / "gh"
        self.gh_dir.mkdir()
        self.published = []
        self.route_releases()
        self.env.update(NEBULA_FORGE_GITHUB_API=self.github.url,
                        NEBULA_FORGE_GH=str(self.fake("gh", FAKE_GH, folder=self.gh_dir)))

    def publish(self, version, notes="", prerelease=None, files=None, draft=False):
        """Publishes a version on the fake GitHub, its archive a release of the Forge (make_archive), with the bundle of
        its attestation; the newest published comes first in the list, as GitHub gives it."""
        name = f"nebula-{version}.tar.gz"
        archive = self.make_archive(version, files=files, name=f"published-{name}")
        base = f"/download/v{version}"
        self.github.routes[f"{base}/{name}"] = (200, archive.read_bytes())
        self.github.routes[f"{base}/{name}.sigstore.json"] = (200, b'{"mediaType": "bundle"}')
        entry = {
            "tag_name": f"v{version}", "draft": draft, "body": notes,
            "prerelease": "-" in version if prerelease is None else prerelease,
            # Never followed: the Forge builds the address of a version itself.
            "html_url": f"https://elsewhere.example/{version}",
            "assets": [{"name": name, "browser_download_url": f"{self.github.url}{base}/{name}"},
                       {"name": f"{name}.sigstore.json",
                        "browser_download_url": f"{self.github.url}{base}/{name}.sigstore.json"}],
        }
        self.github.routes[f"/repos/{REPOSITORY}/releases/tags/v{version}"] = (200, json.dumps(entry).encode())
        self.published.insert(0, entry)
        self.route_releases()
        return archive

    def route_releases(self, status=200):
        self.github.routes[f"/repos/{REPOSITORY}/releases?per_page=100&page=1"] = (
            status, json.dumps(self.published).encode() if status == 200 else b'{"message": "Server Error"}')

    def forge_attestation(self, version):
        """gh refuses the attestation of that version, as for an archive changed after its build."""
        with open(self.gh_dir / "forged", "a") as forged:
            forged.write(f"nebula-{version}.tar.gz\n")

    def gh_calls(self):
        path = self.gh_dir / "gh-calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def make_checked_server(self):
        """The healthy server of the Checkup: every check of nebula doctor passes on it. NEBULA_FORGE_SYSTEM_ROOT puts
        this folder in front of every path of the system the Checkup reads; the programs that read (READERS) answer
        from self.answers (changed by self.answer), and a local resolver of DNS over HTTPS says that DNSSEC is on."""
        for name in READERS:
            self.fake(name, FAKE_READER)
        self.answers = dict(ANSWERS)
        self.answers_file = self.root / "answers.json"
        self.resolver = http.server.HTTPServer(("127.0.0.1", 0), Resolver)
        self.resolver.answer, self.resolver.questions = SIGNED, []
        threading.Thread(target=self.resolver.serve_forever, daemon=True).start()
        self.addCleanup(self.resolver.server_close)
        self.addCleanup(self.resolver.shutdown)
        self.env.update({
            "NEBULA_FORGE_SYSTEM_ROOT": str(self.root),
            "NEBULA_FORGE_DEV_UID": str(os.geteuid()),
            "NEBULA_FORGE_DEV_GID": str(os.getegid()),
            "NEBULA_FORGE_CONTAINER_ROOT_ID": str(os.getegid()),
            "NEBULA_FORGE_DNS_URL": f"http://127.0.0.1:{self.resolver.server_port}/dns-query",
            "FAKE_ANSWERS": str(self.answers_file),
        })
        self.healthy()
        self.write_answers()

    def healthy(self):
        """The files of the healthy server, as they were: a test that broke one puts them back."""
        for path, text, mode in FILES:
            self.write(path, text, mode)
        for path, mode in FOLDERS:
            (self.root / path).chmod(mode)
        self.write_config()
        self.addCleanup(self.open_folders)

    def open_folders(self):
        """Lets the cleanup remove what a test closed."""
        for folder in (self.root / "etc").rglob("*"):
            if folder.is_dir() and not folder.is_symlink():
                folder.chmod(0o755)
        (self.root / "etc").chmod(0o755)

    def write(self, path, text, mode=0o644):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        file.chmod(mode)

    def answer(self, command, stdout=None, status=0):
        """Changes what a program answers; stdout None makes it fail."""
        if stdout is None:
            self.answers.pop(command, None)
        else:
            self.answers[command] = {"stdout": stdout, "status": status}
        self.write_answers()

    def write_answers(self):
        self.answers_file.write_text(json.dumps({
            key: value if isinstance(value, dict) else {"stdout": value} for key, value in self.answers.items()}))

    def make_server(self, user="ubuntu"):
        """A fresh Ubuntu 26.04 LTS, ready for Nebula, for nebula install: the owner in an SSH session opened with
        his key, the key authorized, sshd hardened, UFW on, the clock synchronized, nothing on the web ports. The PATH
        holds the fakes and the system alone, so that no Docker of the machine of the tests is seen. Tests change one
        thing each (FAKE_* variables, files)."""
        etc = self.root / "etc"
        (etc / "ssh/sshd_config.d").mkdir(parents=True, exist_ok=True)
        (etc / "os-release").write_text(UBUNTU)
        self.authorize_key(user)
        self.fake("ufw", FAKE_UFW, folder=self.fake_dir)
        self.env.update(
            PATH=f"{self.bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin",
            NEBULA_FORGE_OS_RELEASE=str(etc / "os-release"),
            NEBULA_FORGE_SSHD_CONFIG_DIR=str(etc / "ssh/sshd_config.d"),
            NEBULA_FORGE_RUN_DIR=str(self.root / "run"),
            # The release the assistant applies: this repository, whose Ansible is fake.
            NEBULA_FORGE_RELEASE_DIR=str(ROOT),
            FAKE_BIN=str(self.bin_dir),
            FAKE_UFW_ACTIVE="1",
            FAKE_SSH_USER=user,
        )

    def authorize_key(self, user, text=OWNER_KEY + "\n"):
        ssh = self.fake_dir / "home" / user / ".ssh"
        ssh.mkdir(parents=True, exist_ok=True)
        (ssh / "authorized_keys").write_text(text)

    def sshd_file(self):
        return self.root / "etc/ssh/sshd_config.d/00-nebula.conf"

    def ufw(self):
        path = self.fake_dir / "ufw.json"
        return json.loads(path.read_text()) if path.exists() else None

    def fake(self, name, source, folder=None):
        """A fake program, in Python, at the head of the PATH unless another folder is given."""
        path = (folder or self.bin_dir) / name
        path.write_text(f"#!{sys.executable}\n{source}")
        path.chmod(0o755)
        return path

    def forge(self, *arguments, input=None, **env):
        """Runs the Forge as the owner does (python -I, as nebula hands it over)."""
        return subprocess.run(
            [sys.executable, "-I", str(FORGE), *arguments],
            capture_output=True, text=True, input=input, cwd=self.root, env={**self.env, **env},
        )

    def forge_in_a_terminal(self, *arguments, **env):
        """Runs the Forge with a terminal as its output, as the owner sees it, colors included: (exit code, what it
        wrote)."""
        import pty

        environment = {name: value for name, value in {**self.env, **env}.items() if name != "NO_COLOR"}
        master, slave = pty.openpty()
        try:
            process = subprocess.Popen(
                [sys.executable, "-I", str(FORGE), *arguments], stdin=subprocess.DEVNULL, stdout=slave, stderr=slave,
                cwd=self.root, env=environment,
            )
            os.close(slave)
            slave = None
            written = b""
            while True:
                try:
                    piece = os.read(master, 65536)
                except OSError:
                    break
                if not piece:
                    break
                written += piece
            return process.wait(), written.decode(errors="replace").replace("\r\n", "\n")
        finally:
            os.close(master)
            if slave is not None:
                os.close(slave)

    def calls(self, program=None):
        if not self.log.exists():
            return []
        entries = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [entry for entry in entries if program is None or entry["program"] == program]

    def programs(self):
        return [entry["program"] for entry in self.calls()]

    @contextlib.contextmanager
    def forge_environment(self):
        """The variables of the Forge, for code of the Forge imported by the test."""
        with unittest.mock.patch.dict(os.environ, self.env):
            yield

    def without_recovery_kit(self):
        """The question of the Recovery Kit answered no, at the start of nebula install (rebuild.py): for the tests of
        the steps after it, so that each answers its own step alone."""
        from nebula_forge.state import State

        with self.forge_environment():
            State().done("rebuild")

    def write_config(self, **changes):
        """Writes the configuration of the test server through the Forge itself, with changes (None removes)."""
        settings = {**SETTINGS, **changes}
        settings = {name: value for name, value in settings.items() if value is not None}
        with self.forge_environment():
            return forge_config.write(settings)

    def make_archive(self, version="1.0.0-test", files=None, omit=(), members=None, name=None):
        """An archive of a release: the Forge of this repository, playbooks/site.yml and requirements.yml, a stand-in
        for the roles; files (path: text) are added or replace, omit removes, members (TarInfo, data) are added raw."""
        top = f"nebula-{version}"
        content = {
            "VERSION": f"{version}\n",
            "playbooks/site.yml": (ROOT / "playbooks/site.yml").read_text(),
            "requirements.yml": (ROOT / "requirements.yml").read_text(),
            "roles/base/tasks/main.yml": "---\n",
        }
        for path in sorted((ROOT / "forge").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                content[path.relative_to(ROOT).as_posix()] = path.read_text()
        content.update(files or {})
        for path in omit:
            content = {key: value for key, value in content.items() if key != path and not key.startswith(path + "/")}
        archive = self.root / (name or f"{top}-{len(list(self.root.glob('*.tar.gz')))}.tar.gz")
        with tarfile.open(archive, "w:gz") as tar:
            for path, text in content.items():
                data = text.encode()
                info = tarfile.TarInfo(f"{top}/{path}")
                info.size = len(data)
                info.mode = 0o755 if path.startswith("forge/bin/") else 0o644
                tar.addfile(info, io.BytesIO(data))
            for info, data in members or ():
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return archive

    def release(self):
        """The folder of the installed release."""
        return self.forge_dir / "release"

    def state(self):
        return json.loads(self.state_path.read_text())["steps"]

    def everything_written(self):
        """Every file the Forge left on the server, with its content, to look for a secret in it."""
        return {
            path: path.read_bytes()
            for folder in (self.root / "etc", self.root / "var", self.forge_dir)
            if folder.exists()
            for path in folder.rglob("*")
            if path.is_file()
        }
