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
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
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
    "nebula_config_repository": "",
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
    if os.environ.get("FAKE_PLAYBOOK_KILL_FORGE"):
        sys.stdout.flush()
        os.kill(os.getppid(), signal.SIGKILL)
        time.sleep(1)
        sys.exit(0)
    failed = 1 if os.environ.get("FAKE_PLAYBOOK_FAILS") else 0
    changed = int(os.environ.get("FAKE_PLAYBOOK_CHANGED", "0"))
    print("PLAY RECAP *****")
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

# wg of the server, after the role wireguard: its peers are the public keys of the Devices of the configuration, plus
# FAKE_WG_STALE (peers left by a reload that did not remove them), less those removed by wg set ... remove (noted in
# FAKE_DIR/wg-removed). FAKE_WG_DOWN: the interface does not exist.
FAKE_WG = LOGGER + """
import pathlib
log("wg")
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
}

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
        self.forge_dir = self.root / "opt/nebula-forge"
        self.system_python = self.fake("python3", FAKE_SYSTEM_PYTHON, folder=self.fake_dir)
        venv_python = self.fake("venv-python", FAKE_VENV_PYTHON, folder=self.fake_dir)
        for name, source in FAKES.items():
            self.fake(name, source)
        self.env = {
            "PATH": f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.root / "home"),
            "LANG": "C.UTF-8",
            "NEBULA_FORGE_CONFIG": str(self.config_path),
            "NEBULA_FORGE_STATE": str(self.state_path),
            "NEBULA_FORGE_DIR": str(self.forge_dir),
            "NEBULA_FORGE_PYTHON": str(self.system_python),
            "NEBULA_FORGE_ROOT_UID": str(os.geteuid()),
            "FAKE_LOG": str(self.log),
            "FAKE_DIR": str(self.fake_dir),
            "FAKE_VENV_PYTHON": str(venv_python),
            "TMPDIR": str(self.root),
        }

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
