"""The Checkup: nebula doctor reads the state of the server and says, check by check, whether it is safe (ADR 0038).

It changes nothing: it reads files, and runs only the programs of READ_ONLY_COMMANDS, which read. Each check has a name,
what it verifies, its result and an explanation:

    pass      what the check verifies holds
    fail      it does not: nebula doctor then exits with the status 1
    warning   worth fixing, but not a hole of the server (DNSSEC absent): the exit status stays 0
    unknown   the check could not conclude, never taken for a success: what it lacks is said (root most often)

It runs without root: what root alone may read (the effective configuration of sshd, the rules of the firewall and of
iptables, the files of /etc/wireguard and /etc/nebula/forge) is then unknown, and the output says that sudo nebula doctor
reads it. The installation (#250) and each update (#254) run it as root, at their end: run_checkup().

What no check can see from inside the server (that no TCP port answers on the public IP, Cloudflare Access) is said
apart, with the commands to run from a Device.

For the tests, NEBULA_FORGE_SYSTEM_ROOT is put in front of every path of the system it reads, NEBULA_FORGE_DNS_URL
replaces the resolver of DNS over HTTPS, NEBULA_FORGE_DEV_UID and NEBULA_FORGE_DEV_GID the ids of dev, and
NEBULA_FORGE_CONTAINER_ROOT_ID that of the root of the containers.
"""

import dataclasses
import glob
import ipaddress
import json
import os
import pathlib
import pwd
import re
import shutil
import stat
import subprocess
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request

from . import config, network, paths
from .errors import ForgeError

PASS, FAIL, WARNING, UNKNOWN = "pass", "fail", "warning", "unknown"
RESULTS = (PASS, WARNING, FAIL, UNKNOWN)
FAILED_STATUS = 1

# What the base of the server sets (CLAUDE.md: WireGuard 10.8.0.0/24, the server at 10.8.0.1, interface wg0).
WIREGUARD_ADDRESS = network.SERVER_ADDRESS
WIREGUARD_INTERFACE = "wg0"
SSH_PORT = network.SSH_PORT
# The roles security, docker and traefik: what they write, and what the Checkup expects of it.
SSHD_CONFIG = "/etc/ssh/sshd_config"
UFW_CONF = "/etc/ufw/ufw.conf"
UFW_DEFAULTS = "/etc/default/ufw"
DOCKER_DAEMON = "/etc/docker/daemon.json"
DOCKER_LOCK_RULES = "/etc/nebula/docker-user.rules"
DOCKER_LOCK_SERVICE = "nebula-docker-lock.service"
DOCKER_SERVICE = "docker.service"
USERNS_USER = "nebula-userns"
CONTAINER_ROOT_ID = 400000
REMAPPED_ROOT = f"/var/lib/docker/{CONTAINER_ROOT_ID}.{CONTAINER_ROOT_ID}"
DEVICES_NETWORK = "devices"
NEBULA_CONF = "/etc/nebula/nebula.conf"
OBSERVATORY_RULE_COMMENT = "Observatory from Traefik"
WIREGUARD_RULE_COMMENT = "WireGuard"
DEV_USER = "dev"
DEV_HOME = "/home/dev"
DNS_URL = "https://cloudflare-dns.com/dns-query"
DS_TYPE = 43
DNS_TIMEOUT = 10
PROGRAM_TIMEOUT = 30
# Where the programs of the system are, after the PATH (sudo gives /usr/sbin, dev may not have it).
SYSTEM_BIN = ("/usr/sbin", "/usr/bin", "/sbin", "/bin")

# The only programs the Checkup runs, each with the only arguments it gives: they all read, none changes anything.
READ_ONLY_COMMANDS = (
    ("sshd", "-T"),
    ("ss", "-H", "-t", "-l", "-n"),
    ("ufw", "status", "verbose"),
    ("ufw", "show", "added"),
    ("iptables", "--version"),
    ("iptables", "-S", "DOCKER-USER"),
    ("iptables", "-S", "FORWARD"),
    ("ip6tables", "-S", "DOCKER-USER"),
    ("ip6tables", "-S", "FORWARD"),
    ("systemctl", "is-active", DOCKER_LOCK_SERVICE),
    ("systemctl", "is-active", DOCKER_SERVICE),
    ("systemctl", "is-enabled", DOCKER_LOCK_SERVICE),
    ("systemctl", "is-enabled", DOCKER_SERVICE),
    ("systemctl", "show", DOCKER_SERVICE, "--property=Requires", "--property=After"),
    ("docker", "info", "--format", "{{json .}}"),
    ("docker", "network", "inspect", DEVICES_NETWORK, "--format", "{{json .IPAM.Config}}"),
    ("ip", "-j", "route", "show", "default"),
)
READ_ONLY_PREFIXES = (("ip", "-j", "address", "show", "dev"),)

# The files that hold a secret, the owner they must have and the most they may allow (CLAUDE.md, security rule 6). A
# group is checked where the mode lets it read. A file absent holds nothing: the backups and the alerts may be skipped,
# the organization of the Protos is connected later, from the Observatory.
ROOT, DEV, CONTAINER = "root", "dev", "the root of the containers"
SECRET_FILES = (
    ("/etc/wireguard/wg0.conf", ROOT, None, 0o600, "the private key of WireGuard"),
    ("/etc/traefik/cloudflare-dns-token", ROOT, None, 0o600, "the DNS token of Cloudflare"),
    ("/etc/nebula/github-app.pem", ROOT, DEV, 0o640, "the key of the GitHub App of the Protos"),
    ("/etc/nebula/code-server/config.yaml", ROOT, CONTAINER, 0o640, "the digest of the password of code-server"),
    ("/etc/nebula/backup.conf", ROOT, None, 0o600, "the password and the keys of the backups"),
    ("/etc/nebula/monitoring.conf", ROOT, None, 0o600, "the topic of the alerts"),
    ("/etc/nebula/forge", ROOT, None, 0o700, "the folder of the configuration of the installation"),
    ("/etc/nebula/forge/config.json", ROOT, None, 0o600, "the configuration of the installation and its secrets"),
    (f"{DEV_HOME}/.config/nebula", DEV, None, 0o700, "the folder of the state of the platform"),
    (f"{DEV_HOME}/.config/nebula/observatory.json", DEV, None, 0o600, "the settings of the Observatory"),
    (f"{DEV_HOME}/.config/nebula/mcp.env", DEV, None, 0o600, "the global tokens of the MCP servers"),
    (f"{DEV_HOME}/.config/nebula/mcp/*.env", DEV, None, 0o600, "the tokens of the MCP servers of a Proto"),
    (f"{DEV_HOME}/.config/nebula/connection-keys", DEV, None, 0o700, "the folder of the keys of the connections"),
    (f"{DEV_HOME}/.config/nebula/connection-keys/*.pem", DEV, None, 0o600, "the key of a GitHub connection"),
)


@dataclasses.dataclass
class Check:
    """A check: its name, what it verifies, its result and why. needs_root: unknown for want of root."""

    name: str
    title: str
    result: str
    explanation: str
    needs_root: bool = False

    def as_json(self):
        return {"name": self.name, "title": self.title, "result": self.result, "explanation": self.explanation,
                "needs_root": self.needs_root}


@dataclasses.dataclass
class Report:
    """The Checkup: whether it ran as root, its checks, and what it cannot see from the server."""

    root: bool
    checks: list
    outside: list

    @property
    def failed(self):
        return [check for check in self.checks if check.result == FAIL]

    @property
    def ok(self):
        return not self.failed

    def counts(self):
        return {result: sum(check.result == result for check in self.checks) for result in RESULTS}

    def as_json(self):
        return {"root": self.root, "ok": self.ok, "summary": self.counts(),
                "checks": [check.as_json() for check in self.checks], "outside": self.outside}


class System:
    """What the Checkup reads of the server: files, and the output of the programs that read. It writes nothing."""

    def __init__(self):
        self.root = paths.running_as_root()
        self.prefix = paths.system_root()
        self._cache = {}

    def path(self, path):
        return pathlib.Path(self.prefix + path)

    def read(self, path):
        """The text of a file of the system; None if it is absent, PermissionError if it cannot be read."""
        try:
            return self.path(path).read_text()
        except FileNotFoundError:
            return None

    def run(self, *argv):
        """The status and the output of a program that reads; None if it is absent or does not answer in time."""
        if argv not in READ_ONLY_COMMANDS and not any(argv[:len(prefix)] == prefix for prefix in READ_ONLY_PREFIXES):
            raise AssertionError(f"the Checkup runs no {argv}: it changes nothing")
        if argv in self._cache:
            return self._cache[argv]
        search = os.pathsep.join([os.environ.get("PATH", ""), *SYSTEM_BIN])
        program = shutil.which(argv[0], path=search)
        answer = None
        if program is not None:
            try:
                done = subprocess.run([program, *argv[1:]], capture_output=True, text=True, timeout=PROGRAM_TIMEOUT,
                                      stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
                answer = (done.returncode, done.stdout, done.stderr)
            except (OSError, subprocess.TimeoutExpired):
                answer = None
        self._cache[argv] = answer
        return answer

    def output(self, *argv):
        """The output of a program that succeeded; None otherwise."""
        answer = self.run(*argv)
        return answer[1] if answer is not None and answer[0] == 0 else None

    def json_output(self, *argv):
        text = self.output(*argv)
        try:
            return json.loads(text) if text is not None else None
        except ValueError:
            return None

    def public_interface(self):
        """The interface of the default route, by which the Internet comes in."""
        routes = self.json_output("ip", "-j", "route", "show", "default")
        if routes:
            return routes[0].get("dev")
        rules = self.read(DOCKER_LOCK_RULES) if self.readable(DOCKER_LOCK_RULES) else None
        match = re.search(r"^-A DOCKER-USER -i (\S+) -j DROP$", rules or "", re.MULTILINE)
        return match.group(1) if match else None

    def public_addresses(self):
        """The addresses of the public interface (link-local ones aside); None if they cannot be read."""
        interface = self.public_interface()
        if interface is None:
            return None
        links = self.json_output("ip", "-j", "address", "show", "dev", interface)
        if links is None:
            return None
        addresses = []
        for link in links:
            for info in link.get("addr_info", []):
                address = ipaddress.ip_address(info.get("local"))
                if not address.is_link_local:
                    addresses.append(str(address))
        return addresses

    def readable(self, path):
        try:
            return self.read(path) is not None
        except PermissionError:
            return False

    def settings(self):
        """The configuration of the installation, which root alone reads; None otherwise."""
        if not self.root:
            return None
        try:
            return config.read().settings
        except ForgeError:
            return None

    def domain(self):
        """The domain of the installation: from nebula.conf, which every user reads, or the configuration."""
        try:
            text = self.read(NEBULA_CONF) or ""
        except PermissionError:
            text = ""
        match = re.search(r"^\s*domain\s*=\s*(\S+)\s*$", text, re.MULTILINE)
        if match:
            return match.group(1)
        return (self.settings() or {}).get("nebula_domain")

    def public_ip(self):
        settings = self.settings() or {}
        if settings.get("nebula_public_ip"):
            return settings["nebula_public_ip"]
        addresses = [address for address in self.public_addresses() or () if ":" not in address]
        return addresses[0] if addresses else None


def check(name, title):
    """Declares a check: the function gives its result and explanation, the name and the title are its own."""

    def declare(function):
        function.check_name, function.check_title = name, title
        return function

    return declare


def unknown_without_root(system, what):
    """The result of a check that needs what root alone reads, run without it."""
    return UNKNOWN, f"root alone reads {what}: sudo nebula doctor does.", True


# --- SSH -------------------------------------------------------------------------------------------------------------

# The defaults of sshd, for what its files do not say.
SSHD_DEFAULTS = {
    "permitrootlogin": "prohibit-password",
    "pubkeyauthentication": "yes",
    "passwordauthentication": "yes",
    "kbdinteractiveauthentication": "yes",
    "permitemptypasswords": "no",
    "authenticationmethods": "any",
}


def sshd_from_files(system):
    """The global settings of sshd as its files give them (the first value of a keyword wins, as in sshd; a Match block
    is left out), with its listen addresses; None if a file cannot be read."""
    settings, listen = {}, []

    def read_file(path):
        text = system.read(path)
        if text is None:
            return
        for line in text.splitlines():
            words = line.split("#", 1)[0].split()
            if not words:
                continue
            keyword, values = words[0].lower(), words[1:]
            if keyword == "match":
                return
            if keyword == "include":
                for pattern in values:
                    pattern = pattern if pattern.startswith("/") else f"/etc/ssh/{pattern}"
                    for included in sorted(glob.glob(system.prefix + pattern)):
                        read_file(included[len(system.prefix):])
            elif keyword == "listenaddress":
                listen.extend(values[:1])
            elif values:
                settings.setdefault(keyword, " ".join(values).lower())

    try:
        if system.read(SSHD_CONFIG) is None:
            return None
        read_file(SSHD_CONFIG)
    except PermissionError:
        return None
    return {**SSHD_DEFAULTS, **settings}, listen


def sshd_settings(system):
    """The settings of sshd, where they come from, and its listen addresses; None if neither sshd nor its files say."""
    if system.root:
        text = system.output("sshd", "-T")
        if text is not None:
            settings, listen = {}, []
            for line in text.splitlines():
                keyword, _, value = line.partition(" ")
                if keyword == "listenaddress":
                    listen.append(value)
                else:
                    settings.setdefault(keyword, value.strip())
            return settings, listen, "sshd -T"
    read = sshd_from_files(system)
    if read is None:
        return None
    return (*read, f"the files of sshd ({SSHD_CONFIG} and what it includes; sudo nebula doctor asks sshd itself)")


def unreadable_sshd():
    return UNKNOWN, f"neither sshd -T nor {SSHD_CONFIG} could be read.", False


@check("ssh-root-login", "SSH refuses root")
def check_ssh_root_login(system):
    read = sshd_settings(system)
    if read is None:
        return unreadable_sshd()
    settings, _, source = read
    value = settings.get("permitrootlogin")
    if value == "no":
        return PASS, f"PermitRootLogin is no, read from {source}.", False
    return FAIL, (f"PermitRootLogin is {value}, read from {source}: root may log in. The role security sets no in "
                  f"/etc/ssh/sshd_config.d/00-nebula.conf: sudo nebula update applies it again."), False


@check("ssh-authentication", "SSH accepts public keys alone")
def check_ssh_authentication(system):
    read = sshd_settings(system)
    if read is None:
        return unreadable_sshd()
    settings, _, source = read
    expected = {"pubkeyauthentication": "yes", "passwordauthentication": "no", "kbdinteractiveauthentication": "no",
                "permitemptypasswords": "no", "authenticationmethods": "publickey"}
    wrong = [f"{keyword} is {settings.get(keyword)}, not {value}" for keyword, value in expected.items()
             if settings.get(keyword) != value]
    if not wrong:
        return PASS, f"public keys alone, no password and no keyboard-interactive login, read from {source}.", False
    return FAIL, (f"{'; '.join(wrong)} (read from {source}): SSH accepts more than a public key. The role security "
                  f"sets them: sudo nebula update applies it again."), False


def listeners(system):
    """The local addresses and ports of the listening TCP sockets; None if ss cannot be run."""
    text = system.output("ss", "-H", "-t", "-l", "-n")
    if text is None:
        return None
    found = []
    for line in text.splitlines():
        columns = line.split()
        if len(columns) < 4:
            continue
        address, _, port = columns[3].rpartition(":")
        address = address.split("%", 1)[0].strip("[]")
        found.append((address, port))
    return found


@check("ssh-listen", f"SSH listens on WireGuard alone ({network.SSH_ENDPOINT})")
def check_ssh_listen(system):
    read, sockets = sshd_settings(system), listeners(system)
    if sockets is None:
        return UNKNOWN, "ss could not list the listening sockets.", False
    ssh_sockets = sorted({address for address, port in sockets if port == SSH_PORT})
    problems = []
    if read is not None:
        configured = [address for address in read[1] if address.rsplit(":", 1)[0].strip("[]") != WIREGUARD_ADDRESS]
        if configured or not read[1]:
            problems.append(f"sshd is set to listen on {', '.join(read[1]) or 'every address'} (read from {read[2]})")
    others = [address for address in ssh_sockets if address != WIREGUARD_ADDRESS]
    if others:
        problems.append(f"a socket listens on port {SSH_PORT} of {', '.join(others)}")
    if WIREGUARD_ADDRESS not in ssh_sockets:
        problems.append(f"nothing listens on {WIREGUARD_ADDRESS}:{SSH_PORT}: the Devices cannot reach SSH")
    if problems:
        return FAIL, ("; ".join(problems) + ". SSH must listen on the WireGuard address alone (the switch at the end "
                      "of the installation)."), False
    source = "" if read is None else f", as {read[2]} sets it"
    return PASS, f"the only socket of port {SSH_PORT} listens on {WIREGUARD_ADDRESS}{source}.", False


# --- Firewall --------------------------------------------------------------------------------------------------------

def firewall_rule_allowed(rule):
    """Whether an added rule of UFW lets in only what Nebula opens: WireGuard, what comes by wg0, the Observatory from
    Traefik; a rule that denies lets in nothing."""
    if re.match(r"ufw (deny|reject)\b", rule):
        return True
    if re.match(rf"ufw allow in on {WIREGUARD_INTERFACE} ", rule):
        return True
    if re.match(rf"ufw allow \d+/udp comment '{WIREGUARD_RULE_COMMENT}'$", rule):
        return True
    return rule.endswith(f"comment '{OBSERVATORY_RULE_COMMENT}'") and " from any " not in rule and " from " in rule


@check("firewall", "The firewall drops what comes in, but WireGuard")
def check_firewall(system):
    try:
        enabled = re.search(r"^ENABLED=(\S+)", system.read(UFW_CONF) or "", re.MULTILINE)
        policy = re.search(r'^DEFAULT_INPUT_POLICY="?(\w+)"?', system.read(UFW_DEFAULTS) or "", re.MULTILINE)
    except PermissionError:
        enabled = policy = None
    if enabled and enabled.group(1) != "yes":
        return FAIL, f"UFW is turned off ({UFW_CONF}: ENABLED={enabled.group(1)}): nothing is filtered.", False
    if policy and policy.group(1) not in ("DROP", "REJECT"):
        return FAIL, f"the default policy of UFW for what comes in is {policy.group(1)} ({UFW_DEFAULTS}).", False
    if not system.root:
        return unknown_without_root(system, "the state and the rules of the firewall (ufw status)")
    status, added, version = (system.output("ufw", "status", "verbose"), system.output("ufw", "show", "added"),
                              system.output("iptables", "--version"))
    if status is None or added is None:
        return UNKNOWN, "ufw could not be read.", False
    problems = []
    if "Status: active" not in status.splitlines():
        problems.append("UFW is not active")
    if "Default: deny (incoming)" not in status:
        problems.append("its default policy does not deny what comes in")
    opened = [rule for rule in added.splitlines()[1:] if rule.strip() and not firewall_rule_allowed(rule.strip())]
    if opened:
        problems.append(f"rules open more than Nebula does: {'; '.join(opened)}")
    if version is not None and "nf_tables" not in version:
        problems.append(f"iptables does not use the nftables backend ({version.strip()})")
    if problems:
        return FAIL, "; ".join(problems) + ". The role security sets the firewall: sudo nebula update applies it.", False
    return PASS, ("UFW is active and denies what comes in; its rules open WireGuard (UDP), SSH by wg0 and the "
                  "Observatory to Traefik alone."), False


@check("listening-ports", "No TCP port listens on a public address")
def check_listening_ports(system):
    sockets = listeners(system)
    if sockets is None:
        return UNKNOWN, "ss could not list the listening sockets.", False
    networks = system.json_output("docker", "network", "inspect", DEVICES_NETWORK, "--format", "{{json .IPAM.Config}}")
    devices = {entry.get("Gateway") for entry in networks or () if entry.get("Gateway")}
    public = set(system.public_addresses() or ())
    refused, unsure = set(), set()
    for address, port in sockets:
        try:
            parsed = ipaddress.ip_address(address) if address != "*" else None
        except ValueError:
            unsure.add(f"{address}:{port}")
            continue
        if parsed is not None and (parsed.is_loopback or address in (WIREGUARD_ADDRESS, *devices)):
            continue
        if parsed is None or parsed.is_unspecified or address in public or networks is not None:
            refused.add(f"{address}:{port}")
        else:
            unsure.add(f"{address}:{port}")
    if refused:
        return FAIL, (f"TCP sockets listen on {', '.join(sorted(refused))}: only loopback, {WIREGUARD_ADDRESS} and the "
                      f"network of the Devices are allowed, so that nothing waits behind a mistake of the firewall. "
                      f"ss -tlnp tells which program it is."), False
    if unsure:
        return UNKNOWN, (f"TCP sockets listen on {', '.join(sorted(unsure))}, which may be the network of the Devices: "
                         f"docker network inspect {DEVICES_NETWORK} could not be read (dev or root reads it)."), False
    return PASS, f"every TCP socket listens on loopback, {WIREGUARD_ADDRESS} or the network of the Devices.", False


# --- Docker ----------------------------------------------------------------------------------------------------------

def docker_daemon(system):
    """The settings of the daemon of Docker; else None, the reason, and whether that reason is itself a failure (a
    file missing or broken) rather than a file that cannot be read."""
    try:
        text = system.read(DOCKER_DAEMON)
    except PermissionError:
        return None, f"{DOCKER_DAEMON} cannot be read", False
    if text is None:
        return None, f"{DOCKER_DAEMON} is missing", True
    try:
        settings = json.loads(text)
    except ValueError:
        return None, f"{DOCKER_DAEMON} is not valid JSON", True
    if not isinstance(settings, dict):
        return None, f"{DOCKER_DAEMON} is not a JSON object", True
    return settings, None, False


@check("docker-daemon", "Docker publishes on loopback alone and refuses the network of the server to builds")
def check_docker_daemon(system):
    settings, reason, failed = docker_daemon(system)
    if settings is None:
        return (FAIL if failed else UNKNOWN), f"{reason}: the first lock of Docker (ADR 0006) cannot be seen.", False
    bridge = settings.get("default-network-opts", {}).get("bridge", {})
    entitlements = settings.get("builder", {}).get("entitlements", {})
    expected = (
        ("ip", settings.get("ip"), "127.0.0.1"),
        ("default-network-opts.bridge.com.docker.network.bridge.host_binding_ipv4",
         bridge.get("com.docker.network.bridge.host_binding_ipv4"), "127.0.0.1"),
        ("builder.entitlements.network-host", entitlements.get("network-host"), False),
        ("builder.entitlements.security-insecure", entitlements.get("security-insecure"), False),
    )
    wrong = [f"{key} is {json.dumps(value)}, not {json.dumps(want)}" for key, value, want in expected if value != want]
    if wrong:
        return FAIL, (f"{'; '.join(wrong)} in {DOCKER_DAEMON}: a published port could listen on a public address. "
                      f"The role docker sets them: sudo nebula update applies it again."), False
    return PASS, (f"{DOCKER_DAEMON} publishes the ports on 127.0.0.1, for the default bridge and every network made "
                  f"after, and refuses builds the network of the server and the extended rights."), False


@check("docker-user-lock", "Docker forwards nothing that comes in by the public interface (DOCKER-USER)")
def check_docker_user_lock(system):
    # systemctl prints the state, and exits with a status other than 0 for any but active and enabled.
    answers = {(question, unit): system.run("systemctl", question, unit)
               for question in ("is-active", "is-enabled") for unit in (DOCKER_LOCK_SERVICE, DOCKER_SERVICE)}
    states = {key: answer[1] if answer is not None and answer[1].strip() else None for key, answer in answers.items()}
    wrong = [f"{unit} is {(state or 'unknown').strip()}" for (question, unit), state in states.items()
             if (state or "").strip() != ("active" if question == "is-active" else "enabled")]
    show = system.output("systemctl", "show", DOCKER_SERVICE, "--property=Requires", "--property=After")
    if show is not None:
        properties = dict(line.partition("=")[::2] for line in show.splitlines())
        for key in ("Requires", "After"):
            if DOCKER_LOCK_SERVICE not in properties.get(key, "").split():
                wrong.append(f"{DOCKER_SERVICE} does not have {DOCKER_LOCK_SERVICE} in {key}")
    if wrong and all(state is not None for state in states.values()):
        return FAIL, (f"{'; '.join(wrong)}: the second lock (ADR 0006) may not be in force before Docker starts. "
                      f"The role docker sets it: sudo nebula update applies it again."), False
    if not system.root:
        return unknown_without_root(system, "the DOCKER-USER chain of iptables")
    interface = system.public_interface()
    if interface is None:
        return UNKNOWN, "the public interface (default route) could not be read.", False
    expected = [f"-A DOCKER-USER -i {interface} -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN",
                f"-A DOCKER-USER -i {interface} -j DROP"]
    problems = []
    for program in ("iptables", "ip6tables"):
        chain, forward = system.output(program, "-S", "DOCKER-USER"), system.output(program, "-S", "FORWARD")
        if chain is None or forward is None:
            problems.append(f"{program} cannot read DOCKER-USER or FORWARD")
            continue
        rules = [line for line in chain.splitlines() if line.startswith("-A ")]
        if rules != expected:
            problems.append(f"{program} DOCKER-USER holds {rules or 'no rule'}")
        if "-A FORWARD -j DOCKER-USER" not in forward.splitlines():
            problems.append(f"{program} FORWARD does not jump to DOCKER-USER")
    if wrong or problems:
        return FAIL, (f"{'; '.join(wrong + problems)}. What comes in by {interface} must be dropped before it reaches a "
                      f"container: the role docker sets it, sudo nebula update applies it again."), False
    return PASS, (f"in IPv4 and IPv6, DOCKER-USER drops what comes in by {interface}, replies aside; "
                  f"{DOCKER_LOCK_SERVICE} loads it before Docker starts."), False


@check("userns-remap", "The containers run under userns-remap: their root is not root of the server")
def check_userns_remap(system):
    settings, reason, failed = docker_daemon(system)
    if failed:
        return FAIL, f"{reason}: Docker sets no userns-remap, the root of a container would be root of the server.", False
    if settings is not None and settings.get("userns-remap") != USERNS_USER:
        return FAIL, (f"userns-remap is {json.dumps(settings.get('userns-remap'))} in {DOCKER_DAEMON}, not "
                      f"{USERNS_USER}: the root of a container would be root of the server."), False
    info = system.json_output("docker", "info", "--format", "{{json .}}")
    if info is None:
        return UNKNOWN, (f"{reason or f'{DOCKER_DAEMON} asks for {USERNS_USER}'}, but docker info could not be read "
                         f"(dev or root reads it): Docker may not run it."), False
    options = info.get("SecurityOptions") or []
    problems = []
    if "name=userns" not in options:
        problems.append(f"Docker does not run under userns-remap ({', '.join(options) or 'no security option'})")
    if info.get("DockerRootDir") != REMAPPED_ROOT:
        problems.append(f"its data are in {info.get('DockerRootDir')}, not {REMAPPED_ROOT}")
    if info.get("Driver") != "overlay2":
        problems.append(f"its storage driver is {info.get('Driver')}, not overlay2")
    if problems:
        return FAIL, "; ".join(problems) + ". The role docker sets it: sudo nebula update applies it again.", False
    return PASS, (f"Docker runs its containers under userns-remap ({USERNS_USER}), with overlay2, in "
                  f"{REMAPPED_ROOT}."), False


# --- Files of secrets ------------------------------------------------------------------------------------------------

def account_ids():
    """The uids and gids the owners of the files of secrets stand for; None for one that does not exist here."""
    try:
        entry = pwd.getpwnam(DEV_USER)
        dev = (entry.pw_uid, entry.pw_gid)
    except KeyError:
        dev = (None, None)
    dev_uid = paths.test_variable("NEBULA_FORGE_DEV_UID")
    dev_gid = paths.test_variable("NEBULA_FORGE_DEV_GID")
    dev_uid = int(dev_uid) if dev_uid else dev[0]
    dev_gid = int(dev_gid) if dev_gid else dev[1]
    container = int(paths.test_variable("NEBULA_FORGE_CONTAINER_ROOT_ID", CONTAINER_ROOT_ID))
    return {"uid": {ROOT: paths.root_uid(), DEV: dev_uid}, "gid": {DEV: dev_gid, CONTAINER: container}}


def secret_file_problem(system, path, owner, group, mode, ids):
    """What is wrong with a file of secrets: None if nothing, UNKNOWN if it cannot be seen."""
    item = system.path(path)
    try:
        status = item.lstat()
    except FileNotFoundError:
        return None
    except PermissionError:
        return UNKNOWN
    if stat.S_ISLNK(status.st_mode):
        return f"{path} is a symbolic link"
    if ids["uid"].get(owner) is None:
        return UNKNOWN
    problems = []
    if status.st_uid != ids["uid"][owner]:
        problems.append(f"is owned by the uid {status.st_uid}, not {owner}")
    if stat.S_IMODE(status.st_mode) & ~mode:
        problems.append(f"has the mode {stat.S_IMODE(status.st_mode):04o}, more than {mode:04o}")
    if group is not None and stat.S_IMODE(status.st_mode) & 0o070 and status.st_gid != ids["gid"].get(group):
        problems.append(f"lets the gid {status.st_gid} read it, not {group}")
    return f"{path} {' and '.join(problems)}" if problems else None


@check("secret-files", "The files of secrets are readable by their owners alone")
def check_secret_files(system):
    ids = account_ids()
    problems, unseen, seen = [], [], 0
    for pattern, owner, group, mode, what in SECRET_FILES:
        if "*" in pattern:
            folder = system.path(pattern.rsplit("/", 1)[0])
            try:
                names = [f"{pattern.rsplit('/', 1)[0]}/{entry.name}" for entry in sorted(folder.iterdir())
                         if entry.match(pattern.rsplit("/", 1)[1])]
            except FileNotFoundError:
                names = []
            except PermissionError:
                unseen.append(pattern)
                continue
        else:
            names = [pattern]
        for path in names:
            problem = secret_file_problem(system, path, owner, group, mode, ids)
            if problem is UNKNOWN:
                unseen.append(path)
            elif problem is not None:
                problems.append(f"{problem} ({what})")
            elif system.path(path).exists():
                seen += 1
    if problems:
        return FAIL, (f"{'; '.join(problems)}. Check who read them, then sudo nebula update sets their owners and "
                      f"modes again."), False
    if unseen:
        return UNKNOWN, (f"{seen} files of secrets have their owners and modes, but {', '.join(unseen)} cannot be seen "
                         f"without root: sudo nebula doctor reads them."), not system.root
    if not seen:
        return PASS, "no file of secrets is present here, so none is too open.", False
    return PASS, (f"the {seen} files of secrets present have the owner and the mode the roles give them (the backups, "
                  f"the alerts and the connections absent hold nothing)."), False


# --- DNSSEC ----------------------------------------------------------------------------------------------------------

@check("dnssec", "The domain is signed (DNSSEC)")
def check_dnssec(system):
    domain = system.domain()
    if domain is None:
        return UNKNOWN, f"the domain of the installation could not be read ({NEBULA_CONF}).", False
    base = paths.test_variable("NEBULA_FORGE_DNS_URL", DNS_URL)
    request = urllib.request.Request(f"{base}?{urllib.parse.urlencode({'name': domain, 'type': 'DS'})}",
                                     headers={"Accept": "application/dns-json"})
    try:
        with urllib.request.urlopen(request, timeout=DNS_TIMEOUT) as response:
            answer = json.loads(response.read())
    except (OSError, ValueError, urllib.error.URLError) as error:
        return UNKNOWN, f"the public resolver {urllib.parse.urlsplit(base).netloc} could not be asked: {error}.", False
    records = [record for record in answer.get("Answer") or () if record.get("type") == DS_TYPE]
    if answer.get("Status") == 0 and records:
        validated = " and validates it" if answer.get("AD") else ""
        return PASS, f"{domain} has a DS record at its parent zone; the public resolver finds it{validated}.", False
    return WARNING, (f"{domain} has no DS record: DNSSEC is off, and a resolver cannot tell a forged answer for the "
                     f"domain from a true one. Turn it on in Cloudflare (DNS, Settings, DNSSEC), then add the DS "
                     f"record it gives at the registrar of {domain}. This does not fail the Checkup."), False


CHECKS = (
    check_ssh_root_login,
    check_ssh_authentication,
    check_ssh_listen,
    check_firewall,
    check_listening_ports,
    check_docker_daemon,
    check_docker_user_lock,
    check_userns_remap,
    check_secret_files,
    check_dnssec,
)


def outside(system):
    """What the Checkup cannot see from inside the server, and how the owner sees it from a Device."""
    address = system.public_ip() or "<public IP of the server>"
    domain = system.domain() or "<domain>"
    return [
        {
            "name": "public-ports",
            "explanation": "That no TCP port answers on the public IP: the server sees its own sockets and its "
                           "firewall, never what the Internet reaches. Scan every TCP port from a Device (its "
                           "WireGuard tunnel carries 10.8.0.0/24 alone, the scan goes by the Internet); nothing may "
                           "answer.",
            "command": f"nmap -Pn -sT -p- --open {address}",
            "alternative": f"python3 scripts/scan-tcp-ports.py {address}   # from a clone of nebula-forge",
        },
        {
            "name": "cloudflare-access",
            "explanation": "That Cloudflare Access protects every Preview: the server holds no token that reads "
                           "Access. Open a Preview in a private window: Access must ask for a code first.",
            "command": f"curl -sI https://<preview>.{domain} | head -n 1   # a redirection to Access, never the page",
        },
        {
            "name": "ssh-from-a-device",
            "explanation": "That SSH refuses a password and root, as seen by a client: the checks above read sshd. "
                           "From a Device, through WireGuard, each must be refused (Permission denied (publickey)).",
            "command": f"ssh -o PubkeyAuthentication=no -o PreferredAuthentications=password ops@{WIREGUARD_ADDRESS}",
        },
    ]


def checkup():
    """Runs every check, without changing anything: the Report."""
    system = System()
    checks = []
    for function in CHECKS:
        try:
            result, explanation, needs_root = function(system)
        except Exception as error:  # noqa: BLE001 - a check that breaks concludes nothing, the others still run
            result, explanation, needs_root = UNKNOWN, f"the check could not run: {error!r}.", False
        checks.append(Check(function.check_name, function.check_title, result, explanation, needs_root))
    return Report(system.root, checks, outside(system))


WIDTH = 110
LABELS = {PASS: "pass", FAIL: "FAIL", WARNING: "warning", UNKNOWN: "unknown"}


def render(report):
    """The Checkup, for the owner to read."""
    lines = ["The Checkup of the server: read, nothing changed."]
    needing_root = [check.name for check in report.checks if check.needs_root]
    if report.root:
        lines.append("Run as root: each check reads what it needs.")
    else:
        lines.append(f"Run without root: {len(needing_root)} checks need what root alone reads "
                     f"({', '.join(needing_root) or 'none'}); sudo nebula doctor reads it.")
    lines.append("")
    for check in report.checks:
        lines.append(f"  [{LABELS[check.result]:>7}]  {check.name}: {check.title}")
        lines += textwrap.wrap(check.explanation, WIDTH, initial_indent=" " * 13, subsequent_indent=" " * 13)
    lines += ["", "Not verifiable from the server (run these from a Device):"]
    for item in report.outside:
        lines += textwrap.wrap(item["explanation"], WIDTH, initial_indent="  - ", subsequent_indent="    ")
        lines.append(f"        {item['command']}")
        if item.get("alternative"):
            lines.append(f"        {item['alternative']}")
    counts = report.counts()
    lines += ["", f"Checkup: {counts[PASS]} passed, {counts[WARNING]} warnings, {counts[FAIL]} failed, "
                  f"{counts[UNKNOWN]} unknown."]
    if not report.ok:
        lines.append(f"Failed: {', '.join(check.name for check in report.failed)}.")
    return "\n".join(lines) + "\n"


def run_checkup(as_json=False, stream=None):
    """Runs the Checkup and prints it; True when no check failed. The installation and each update call it at their
    end (the status of nebula doctor is 1 when it gives False)."""
    report = checkup()
    stream = stream or sys.stdout
    stream.write(json.dumps(report.as_json(), indent=2) + "\n" if as_json else render(report))
    stream.flush()
    return report.ok


def main(as_json=False):
    """nebula doctor: its exit status."""
    return 0 if run_checkup(as_json) else FAILED_STATUS
