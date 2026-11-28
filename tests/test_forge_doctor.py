"""Tests of the Checkup, nebula doctor (ADR 0038, #252): each check in success and in failure, the JSON and the readable
output, the exit status, what it says without root, and that it changes nothing.

The Forge runs as a command (tests/forge_support.py) on a server in a temporary folder: NEBULA_FORGE_SYSTEM_ROOT puts
that folder in front of every path of the system the Checkup reads, fake programs (sshd, ss, ufw, iptables, ip6tables,
systemctl, docker, ip) answer from a JSON file of answers, keyed by their arguments, and a local HTTP server plays the
resolver of DNS over HTTPS. The healthy server of healthy() passes every check; each test breaks one thing.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import FORGE, LOGGER, ROOT, ForgeTest  # noqa: E402

sys.path.insert(0, str(ROOT / "forge"))
from nebula_forge import doctor  # noqa: E402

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


class DoctorTest(ForgeTest):
    def setUp(self):
        super().setUp()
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

    def healthy(self):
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

    def doctor(self, *arguments, **env):
        self.answers_file.write_text(json.dumps({
            key: value if isinstance(value, dict) else {"stdout": value} for key, value in self.answers.items()}))
        return self.forge("doctor", *arguments, **env)

    def report(self, **env):
        result = self.doctor("--json", **env)
        self.assertIn(result.returncode, (0, 1), result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(result.returncode, 0 if report["ok"] else 1)
        return report

    def check(self, name, **env):
        return next(check for check in self.report(**env)["checks"] if check["name"] == name)

    def assertResult(self, name, result, says=(), **env):
        check = self.check(name, **env)
        self.assertEqual(check["result"], result, check)
        for text in says:
            self.assertIn(text, check["explanation"])
        return check

    def without_root(self):
        return {"NEBULA_FORGE_ROOT_UID": str(os.geteuid() + 1)}

    def as_for_dev(self):
        """The server as dev sees it: the folders of root alone closed. The files of root that dev may see are left out:
        here they belong to the user of the test, who is not root without root."""
        for path in ("etc/traefik/cloudflare-dns-token", "etc/nebula/github-app.pem", "etc/nebula/code-server/config.yaml",
                     "etc/nebula/backup.conf"):
            (self.root / path).unlink()
        shutil.rmtree(self.root / "etc/nebula/forge")
        (self.root / "etc/wireguard").chmod(0o000)


class HealthyServer(DoctorTest):
    def test_every_check_passes_and_the_status_is_zero(self):
        report = self.report()
        self.assertEqual({check["name"]: check["result"] for check in report["checks"]},
                         {function.check_name: "pass" for function in doctor.CHECKS})
        self.assertTrue(report["root"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"], {"pass": len(doctor.CHECKS), "warning": 0, "fail": 0, "unknown": 0})

    def test_each_check_has_a_name_what_it_verifies_a_result_and_an_explanation(self):
        names = [function.check_name for function in doctor.CHECKS]
        self.assertEqual(names, ["ssh-root-login", "ssh-authentication", "ssh-listen", "firewall", "listening-ports",
                                 "docker-daemon", "docker-user-lock", "userns-remap", "secret-files", "dnssec"])
        for check in self.report()["checks"]:
            with self.subTest(check=check["name"]):
                self.assertEqual(set(check), {"name", "title", "result", "explanation", "needs_root"})
                self.assertTrue(check["title"] and check["explanation"])

    def test_the_readable_output_gives_each_check_and_the_summary(self):
        result = self.doctor()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Run as root: each check reads what it needs.", result.stdout)
        for function in doctor.CHECKS:
            self.assertIn(f"[   pass]  {function.check_name}: {function.check_title}", result.stdout)
        self.assertIn(f"Checkup: {len(doctor.CHECKS)} passed, 0 warnings, 0 failed, 0 unknown.", result.stdout)

    def test_says_what_it_cannot_see_and_the_scan_to_run_from_a_device(self):
        report = self.report()
        outside = {item["name"]: item for item in report["outside"]}
        self.assertEqual(set(outside), {"public-ports", "cloudflare-access", "ssh-from-a-device"})
        # The public IP of the configuration of the installation, which root reads.
        self.assertEqual(outside["public-ports"]["command"], "nmap -Pn -sT -p- --open 203.0.113.10")
        self.assertIn("python3 scripts/scan-tcp-ports.py 203.0.113.10", outside["public-ports"]["alternative"])
        self.assertIn("https://<preview>.example.test", outside["cloudflare-access"]["command"])
        result = self.doctor()
        self.assertIn("Not verifiable from the server (run these from a Device):", result.stdout)
        self.assertIn("nmap -Pn -sT -p- --open 203.0.113.10", result.stdout)

    def test_changes_nothing_on_the_server(self):
        def snapshot():
            return {path: (path.stat().st_mode, path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
                    for folder in ("etc", "var", "home", "opt") if (self.root / folder).exists()
                    for path in (self.root / folder).rglob("*")}

        before = snapshot()
        self.assertEqual(self.doctor().returncode, 0)
        self.assertEqual(self.doctor("--json").returncode, 0)
        self.assertEqual(snapshot(), before)
        self.assertFalse(self.state_path.exists(), "the Checkup takes neither the lock nor the state of the Forge")
        allowed = {" ".join(command) for command in doctor.READ_ONLY_COMMANDS} | {"ip -j address show dev eth0"}
        ran = {" ".join([call["program"], *call["argv"]]) for call in self.calls()}
        self.assertTrue(ran)
        self.assertLessEqual(ran, allowed)

    def test_runs_no_program_that_writes(self):
        with self.forge_environment():
            system = doctor.System()
            for argv in (("ufw", "enable"), ("iptables", "-F"), ("systemctl", "restart", "docker.service"),
                         ("ip", "-j", "address", "add")):
                with self.subTest(argv=argv), self.assertRaises(AssertionError):
                    system.run(*argv)

    def test_run_checkup_prints_and_says_whether_a_check_failed(self):
        # What the installation (#250) and the update (#254) call at their end.
        import io

        with self.forge_environment():
            self.answers_file.write_text(json.dumps({key: {"stdout": value} for key, value in self.answers.items()}))
            stream = io.StringIO()
            self.assertTrue(doctor.run_checkup(stream=stream))
            self.assertIn("Checkup: 10 passed", stream.getvalue())
            self.write("etc/ufw/ufw.conf", "ENABLED=no\n")
            stream = io.StringIO()
            self.assertFalse(doctor.run_checkup(stream=stream))
            self.assertIn("Failed: firewall.", stream.getvalue())


class Ssh(DoctorTest):
    def test_root_login_fails_when_sshd_allows_it(self):
        self.answer("sshd -T", SSHD_T.replace("permitrootlogin no", "permitrootlogin prohibit-password"))
        self.assertResult("ssh-root-login", "fail", ["PermitRootLogin is prohibit-password, read from sshd -T"])

    def test_authentication_fails_on_a_password_or_keyboard_interactive(self):
        for old, new, says in (("passwordauthentication no", "passwordauthentication yes", "passwordauthentication is yes"),
                               ("kbdinteractiveauthentication no", "kbdinteractiveauthentication yes",
                                "kbdinteractiveauthentication is yes"),
                               ("authenticationmethods publickey", "authenticationmethods any", "authenticationmethods is any")):
            with self.subTest(new=new):
                self.answer("sshd -T", SSHD_T.replace(old, new))
                self.assertResult("ssh-authentication", "fail", [says])

    def test_listen_fails_when_ssh_listens_elsewhere(self):
        self.answer("sshd -T", SSHD_T.replace("listenaddress 10.8.0.1:22", "listenaddress 0.0.0.0:22"))
        self.answer("ss -H -t -l -n", SS + "LISTEN 0 4096 0.0.0.0:22 0.0.0.0:*\n")
        self.assertResult("ssh-listen", "fail", ["sshd is set to listen on 0.0.0.0:22",
                                                 "a socket listens on port 22 of 0.0.0.0"])

    def test_listen_fails_when_nothing_listens_on_wireguard(self):
        self.answer("ss -H -t -l -n", SS.replace("LISTEN 0 4096 10.8.0.1:22 0.0.0.0:*\n", ""))
        self.assertResult("ssh-listen", "fail", ["nothing listens on 10.8.0.1:22"])

    def test_without_root_reads_the_files_of_sshd(self):
        # sshd -T needs the host keys, which root alone reads: the files of sshd tell instead, the first value winning.
        self.answer("sshd -T", None)
        for name in ("ssh-root-login", "ssh-authentication", "ssh-listen"):
            check = self.assertResult(name, "pass", **self.without_root())
            if name != "ssh-listen":
                self.assertIn("read from the files of sshd", check["explanation"])
        self.write("etc/ssh/sshd_config.d/00-nebula.conf", "PasswordAuthentication yes\n")
        self.assertResult("ssh-root-login", "fail", ["PermitRootLogin is prohibit-password"], **self.without_root())
        self.assertResult("ssh-authentication", "fail", ["passwordauthentication is yes"], **self.without_root())

    def test_without_root_a_missing_listen_address_means_every_address(self):
        self.write("etc/ssh/sshd_config.d/01-nebula-listen.conf", "")
        self.assertResult("ssh-listen", "fail", ["sshd is set to listen on every address"], **self.without_root())

    def test_unknown_when_neither_sshd_nor_its_files_can_be_read(self):
        (self.root / "etc/ssh/sshd_config").unlink()
        self.answer("sshd -T", None)
        self.assertResult("ssh-root-login", "unknown", ["neither sshd -T nor /etc/ssh/sshd_config could be read"])


class Firewall(DoctorTest):
    def test_fails_when_ufw_is_inactive(self):
        self.answer("ufw status verbose", "Status: inactive\n")
        self.assertResult("firewall", "fail", ["UFW is not active"])

    def test_fails_when_the_default_policy_lets_in(self):
        self.answer("ufw status verbose", UFW_STATUS.replace("deny (incoming)", "allow (incoming)"))
        self.assertResult("firewall", "fail", ["its default policy does not deny what comes in"])

    def test_fails_on_a_rule_that_opens_more(self):
        for rule in ("ufw allow 22/tcp", "ufw allow 80/tcp comment 'web'", "ufw limit 22/tcp",
                     "ufw allow from any to any port 8443 proto tcp comment 'Observatory from Traefik'"):
            with self.subTest(rule=rule):
                self.answer("ufw show added", UFW_ADDED + rule + "\n")
                self.assertResult("firewall", "fail", [f"rules open more than Nebula does: {rule}"])

    def test_a_rule_that_denies_opens_nothing(self):
        self.answer("ufw show added", UFW_ADDED + "ufw deny 25/tcp\n")
        self.assertResult("firewall", "pass")

    def test_fails_without_the_nftables_backend(self):
        self.answer("iptables --version", "iptables v1.8.11 (legacy)\n")
        self.assertResult("firewall", "fail", ["iptables does not use the nftables backend"])

    def test_without_root_unknown_but_a_firewall_turned_off_still_fails(self):
        check = self.assertResult("firewall", "unknown", ["sudo nebula doctor"], **self.without_root())
        self.assertTrue(check["needs_root"])
        self.write("etc/ufw/ufw.conf", "ENABLED=no\n")
        self.assertResult("firewall", "fail", ["UFW is turned off"], **self.without_root())
        self.write("etc/ufw/ufw.conf", "ENABLED=yes\n")
        self.write("etc/default/ufw", 'DEFAULT_INPUT_POLICY="ACCEPT"\n')
        self.assertResult("firewall", "fail", ["ACCEPT"], **self.without_root())


class ListeningPorts(DoctorTest):
    def test_fails_on_a_socket_on_every_address_or_the_public_one(self):
        for socket in ("0.0.0.0:8080", "[::]:3000", "*:9000", "203.0.113.10:5432"):
            with self.subTest(socket=socket):
                self.answer("ss -H -t -l -n", SS + f"LISTEN 0 4096 {socket} 0.0.0.0:*\n")
                self.assertResult("listening-ports", "fail", [socket.replace("[", "").replace("]", "")])

    def test_fails_on_another_private_address_once_the_network_of_the_devices_is_known(self):
        self.answer("ss -H -t -l -n", SS + "LISTEN 0 4096 172.18.0.1:9000 0.0.0.0:*\n")
        self.assertResult("listening-ports", "fail", ["172.18.0.1:9000"])

    def test_unknown_when_the_network_of_the_devices_cannot_be_read(self):
        self.answer("docker network inspect devices --format {{json .IPAM.Config}}", None)
        self.assertResult("listening-ports", "unknown", ["172.30.0.1:8443", "may be the network of the Devices"])

    def test_unknown_without_ss(self):
        self.answer("ss -H -t -l -n", None)
        self.assertResult("listening-ports", "unknown", ["ss could not list the listening sockets"])


class Docker(DoctorTest):
    def daemon(self, **changes):
        self.write("etc/docker/daemon.json", json.dumps({**DAEMON, **changes}))

    def test_daemon_fails_when_ports_may_be_published_on_every_address(self):
        self.daemon(ip="0.0.0.0")
        self.assertResult("docker-daemon", "fail", ['ip is "0.0.0.0", not "127.0.0.1"'])
        self.daemon(**{"default-network-opts": {}})
        self.assertResult("docker-daemon", "fail", ["host_binding_ipv4 is null"])

    def test_daemon_fails_when_builds_get_the_network_of_the_server(self):
        self.daemon(builder={"entitlements": {"network-host": True, "security-insecure": False}})
        self.assertResult("docker-daemon", "fail", ["builder.entitlements.network-host is true"])

    def test_daemon_fails_when_its_file_is_missing_or_broken(self):
        self.write("etc/docker/daemon.json", "{not json")
        self.assertResult("docker-daemon", "fail", ["is not valid JSON"])
        (self.root / "etc/docker/daemon.json").unlink()
        self.assertResult("docker-daemon", "fail", ["/etc/docker/daemon.json is missing"])

    def test_lock_fails_when_docker_user_lets_the_public_interface_in(self):
        self.answer("iptables -S DOCKER-USER", "-N DOCKER-USER\n-A DOCKER-USER -j RETURN\n")
        self.assertResult("docker-user-lock", "fail", ["iptables DOCKER-USER holds ['-A DOCKER-USER -j RETURN']"])
        self.answer("iptables -S DOCKER-USER", DOCKER_USER)
        self.answer("ip6tables -S FORWARD", "-P FORWARD DROP\n")
        self.assertResult("docker-user-lock", "fail", ["ip6tables FORWARD does not jump to DOCKER-USER"])

    def test_lock_fails_when_its_unit_does_not_run_before_docker_even_without_root(self):
        self.answer("systemctl is-active nebula-docker-lock.service", "inactive\n", status=3)
        self.assertResult("docker-user-lock", "fail", ["nebula-docker-lock.service is inactive"], **self.without_root())
        self.answer("systemctl is-active nebula-docker-lock.service", "active\n")
        self.answer("systemctl show docker.service --property=Requires --property=After",
                    "Requires=containerd.service\nAfter=network-online.target\n")
        self.assertResult("docker-user-lock", "fail", ["does not have nebula-docker-lock.service in Requires"])

    def test_lock_unknown_without_root(self):
        check = self.assertResult("docker-user-lock", "unknown", ["the DOCKER-USER chain of iptables"],
                                  **self.without_root())
        self.assertTrue(check["needs_root"])

    def test_userns_fails_when_docker_does_not_remap(self):
        self.answer("docker info --format {{json .}}", json.dumps({**DOCKER_INFO, "SecurityOptions": ["name=apparmor"],
                                                                    "DockerRootDir": "/var/lib/docker"}))
        self.assertResult("userns-remap", "fail", ["Docker does not run under userns-remap",
                                                   "its data are in /var/lib/docker, not /var/lib/docker/400000.400000"])

    def test_userns_fails_when_the_daemon_does_not_ask_for_it(self):
        self.daemon(**{"userns-remap": "default"})
        self.assertResult("userns-remap", "fail", ['userns-remap is "default"'])

    def test_userns_unknown_when_docker_cannot_be_asked(self):
        self.answer("docker info --format {{json .}}", None)
        self.assertResult("userns-remap", "unknown", ["docker info could not be read"])


class SecretFiles(DoctorTest):
    def test_fails_on_a_file_too_open(self):
        for path, mode in (("etc/wireguard/wg0.conf", 0o644), ("etc/nebula/github-app.pem", 0o644),
                           ("home/dev/.config/nebula/mcp/shop.env", 0o640),
                           ("home/dev/.config/nebula/connection-keys/7.pem", 0o604)):
            with self.subTest(path=path):
                (self.root / path).chmod(mode)
                self.assertResult("secret-files", "fail", [f"/{path} has the mode {mode:04o}"])
                self.healthy()

    def test_fails_on_a_folder_too_open(self):
        (self.root / "home/dev/.config/nebula").chmod(0o755)
        self.assertResult("secret-files", "fail", ["/home/dev/.config/nebula has the mode 0755, more than 0700"])

    def test_fails_on_the_configuration_of_the_installation_too_open(self):
        (self.root / "etc/nebula/forge/config.json").chmod(0o644)
        self.assertResult("secret-files", "fail", ["/etc/nebula/forge/config.json has the mode 0644",
                                                   "the configuration of the installation"])

    def test_fails_on_a_wrong_owner_or_group(self):
        self.assertResult("secret-files", "fail", ["/home/dev/.config/nebula is owned by the uid"],
                          NEBULA_FORGE_DEV_UID=str(os.geteuid() + 1))
        self.assertResult("secret-files", "fail", ["/etc/nebula/github-app.pem lets the gid"],
                          NEBULA_FORGE_DEV_GID=str(os.getegid() + 1))

    def test_fails_on_a_symbolic_link(self):
        (self.root / "etc/traefik/cloudflare-dns-token").unlink()
        (self.root / "etc/traefik/cloudflare-dns-token").symlink_to(self.root / "etc/nebula/nebula.conf")
        self.assertResult("secret-files", "fail", ["/etc/traefik/cloudflare-dns-token is a symbolic link"])

    def test_a_file_absent_holds_nothing(self):
        for path in ("etc/nebula/backup.conf", "home/dev/.config/nebula/mcp/shop.env", "etc/nebula/github-app.pem"):
            (self.root / path).unlink()
        self.assertResult("secret-files", "pass")

    def test_unknown_without_root_for_what_root_alone_may_see(self):
        self.as_for_dev()
        check = self.assertResult("secret-files", "unknown", ["/etc/wireguard/wg0.conf", "cannot be seen without root"])
        self.assertFalse(check["needs_root"], "run as root, a folder closed to root is not a matter of root")
        check = self.assertResult("secret-files", "unknown", ["sudo nebula doctor"], **self.without_root())
        self.assertTrue(check["needs_root"])


class Dnssec(DoctorTest):
    def test_passes_with_a_ds_record(self):
        self.assertResult("dnssec", "pass", ["example.test has a DS record", "validates it"])
        self.assertEqual(self.resolver.questions, ["/dns-query?name=example.test&type=DS"] * 1)

    def test_a_domain_not_signed_is_a_warning_that_fails_nothing(self):
        self.resolver.answer = UNSIGNED
        result = self.doctor("--json")
        self.assertEqual(result.returncode, 0, result.stdout)
        report = json.loads(result.stdout)
        dnssec = next(check for check in report["checks"] if check["name"] == "dnssec")
        self.assertEqual(dnssec["result"], "warning")
        self.assertIn("example.test has no DS record", dnssec["explanation"])
        self.assertIn("registrar", dnssec["explanation"])
        self.assertTrue(report["ok"])
        self.assertIn("[warning]  dnssec", self.doctor().stdout)

    def test_unknown_when_the_resolver_cannot_be_reached(self):
        self.assertResult("dnssec", "unknown", ["could not be asked"], NEBULA_FORGE_DNS_URL="http://127.0.0.1:9/dns-query")

    def test_unknown_without_a_domain(self):
        (self.root / "etc/nebula/nebula.conf").unlink()
        self.assertResult("dnssec", "unknown", ["the domain of the installation could not be read"],
                          **self.without_root())


class WithoutRoot(DoctorTest):
    def test_says_what_needs_root_and_never_takes_it_for_a_success(self):
        self.as_for_dev()
        result = self.doctor(**self.without_root())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Run without root: 3 checks need what root alone reads (firewall, docker-user-lock, "
                      "secret-files); sudo nebula doctor reads it.", result.stdout)
        report = self.report(**self.without_root())
        self.assertFalse(report["root"])
        results = {check["name"]: check["result"] for check in report["checks"]}
        self.assertEqual({name for name, value in results.items() if value == "unknown"},
                         {"firewall", "docker-user-lock", "secret-files"})
        self.assertNotIn("sshd -T", [" ".join([call["program"], *call["argv"]]) for call in self.calls()])
        # Without the configuration of root, the public IP comes from the public interface.
        outside = {item["name"]: item for item in report["outside"]}
        self.assertEqual(outside["public-ports"]["command"], "nmap -Pn -sT -p- --open 203.0.113.10")

    def test_the_owner_types_nebula_doctor_without_sudo(self):
        # The CLI of the server hands doctor over to the Forge before it reads nebula.conf, without root.
        self.as_for_dev()
        self.answers_file.write_text(json.dumps({key: {"stdout": value} for key, value in self.answers.items()}))
        result = subprocess.run(
            [sys.executable, str(ROOT / "roles/nebula_cli/files/nebula"), "doctor", "--json"], capture_output=True,
            text=True, cwd=self.root, env={**self.env, **self.without_root(), "NEBULA_FORGE_ENTRY": str(FORGE),
                                           "NEBULA_CONFIG": str(self.root / "missing/nebula.conf")})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(json.loads(result.stdout)["root"])

    def test_a_failure_is_an_exit_status_of_one(self):
        self.write("etc/docker/daemon.json", json.dumps({**DAEMON, "ip": "0.0.0.0"}))
        result = self.doctor()
        self.assertEqual(result.returncode, 1)
        self.assertIn("[   FAIL]  docker-daemon", result.stdout)
        self.assertIn("Failed: docker-daemon.", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
