"""Tests of the Devices (#247, ADR 0039): the step devices of sudo nebula install, and sudo nebula configure devices.

The Forge runs as a command (tests/forge_support.py) on a fake server (make_server), its Ansible fake; fake qrencode
(writes the base64 of what it reads, so that the test reads what a phone scans), wg (its peers follow the configuration)
and ip at the head of the PATH. The proof that matters most: the private key of a Device is in no file, no log, no
argument of a program, nor in the resume state, and it is gone from the screen the session shows again.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(__file__))

import x25519  # noqa: E402
from forge_support import FORGE, ROOT, SETTINGS, ForgeTest  # noqa: E402

from nebula_forge import interact, wgkeys  # noqa: E402

NOT_YET = "the rest of the installation is not part of this release of the Forge yet"
CLEAR = interact.CLEAR_SCREEN
PRIVATE_LINE = re.compile(r"^PrivateKey = ([A-Za-z0-9+/]{43}=)$", re.MULTILINE)
# A public key made by the WireGuard app of a Device.
APP_PRIVATE = x25519.private_key()
APP_PUBLIC = x25519.public_key(APP_PRIVATE)
TIMEOUT = 60


def scanned(output):
    """What each QR code shown would give a phone that scans it."""
    return [base64.b64decode(found).decode() for found in re.findall(r"QR-CODE (\S+)", output)]


def fields(configuration):
    found = {}
    for line in configuration.splitlines():
        name, equal, value = line.partition(" = ")
        if equal:
            found[name] = value
    return found


class DevicesTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.make_server()
        self.env["NEBULA_FORGE_FOREGROUND"] = "1"
        self.env["NEBULA_FORGE_LAST_STEP"] = "devices"
        self.without_recovery_kit()

    def install(self, answers="", **env):
        result = self.forge("install", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def settings(self):
        document = json.loads(self.config_path.read_text())
        return {name: value for name, value in document.items() if not name.startswith("forge_")}

    def devices(self):
        return self.settings().get("nebula_devices", [])

    def server_public(self):
        return x25519.public_key(self.settings()["nebula_wireguard_server_private_key"])

    def assertNowhereKept(self, private):
        """The private key of a Device: in no file of the server, no argument nor environment of a program, no
        resume state."""
        self.assertTrue(wgkeys.is_key(private))
        for path, content in self.everything_written().items():
            self.assertNotIn(private.encode(), content, path)
        self.assertNotIn(private, self.log.read_text() if self.log.exists() else "")
        for leftover in (self.fake_dir / "service.log",):
            if leftover.exists():
                self.assertNotIn(private.encode(), leftover.read_bytes())

    def assertAppliedWireGuard(self, result):
        self.assertIn("--tags", self.calls("playbook")[-1]["argv"])
        argv = self.calls("playbook")[-1]["argv"]
        self.assertEqual(argv[argv.index("--tags") + 1], "wireguard")
        self.assertIn(["is-active", "--quiet", "wg-quick@wg0.service"], [call["argv"] for call in self.calls("systemctl")])
        self.assertIn(["show", "wg0", "peers"], [call["argv"] for call in self.calls("wg")])


class Install(DevicesTest):
    def test_a_phone_gets_a_whole_configuration_by_a_qr_code_shown_once(self):
        result = self.install("\nphone\n1\n\ny\nn\n")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertEqual(self.state()["devices"]["status"], "done")
        [configuration] = scanned(result.stdout)
        values = fields(configuration)
        private = values["PrivateKey"]
        [device] = self.devices()
        # Nothing to complete by hand: the tunnel is whole.
        self.assertEqual(device, {"name": "phone", "wireguard_ip": "10.8.0.2",
                                  "wireguard_public_key": x25519.public_key(private)})
        self.assertEqual(values, {
            "PrivateKey": private, "Address": "10.8.0.2/32", "PublicKey": self.server_public(),
            "Endpoint": "203.0.113.10:443", "AllowedIPs": "10.8.0.0/24", "PersistentKeepalive": "25",
        })
        self.assertIn("[Interface]\n", configuration)
        self.assertIn("[Peer]\n", configuration)
        # Shown once, then the screen is erased, and it never comes again.
        self.assertEqual(result.stdout.count("QR-CODE "), 1)
        self.assertGreater(result.stdout.index(CLEAR), result.stdout.index("QR-CODE "))
        self.assertNotIn("QR-CODE", result.stdout[result.stdout.index(CLEAR):])
        [qrencode] = self.calls("qrencode")
        self.assertEqual(qrencode["argv"], ["-t", "ansiutf8", "-m", "2"])
        self.assertNowhereKept(private)
        # The keys are those of wg itself, a private key on its standard input alone.
        keys = [call["argv"] for call in self.calls("wg") if call["argv"][0] in ("genkey", "pubkey")]
        self.assertEqual(keys, [["genkey"], ["pubkey"], ["genkey"], ["pubkey"]])
        self.assertNotIn(private, json.dumps(self.state()))
        self.assertAppliedWireGuard(result)
        self.assertIn("WireGuard runs on the server, at 10.8.0.1, for phone.", result.stdout)

    def test_installs_wireguard_tools_when_wg_is_missing(self):
        shutil.move(self.bin_dir / "wg", self.fake_dir / "wg")
        result = self.install("\nphone\n1\n\ny\nn\n")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertIn("wireguard-tools", [call["argv"][-1] for call in self.calls("apt-get")])
        self.assertTrue(wgkeys.is_key(self.devices()[0]["wireguard_public_key"]))

    def test_a_key_wg_cannot_make_stops_the_step_without_a_device(self):
        result = self.install("\nphone\n1\n\ny\nn\n", FAKE_WG_KEYS_FAIL="1")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("wg genkey failed: wg: cannot read the random source", result.stderr)
        self.assertFalse(self.config_path.exists() and self.devices())

    def test_a_computer_gets_a_whole_configuration_file_shown_once(self):
        result = self.install("\nlaptop\n2\n\ny\nn\n")
        self.assertEqual(result.returncode, 1, result.output)
        [private] = PRIVATE_LINE.findall(result.stdout)
        self.assertIn("Save these lines in a file named nebula.conf", result.stdout)
        shown = result.stdout[result.stdout.index("[Interface]"):]
        self.assertTrue(shown.startswith(
            f"[Interface]\nPrivateKey = {private}\nAddress = 10.8.0.2/32\n\n[Peer]\nPublicKey = {self.server_public()}\n"
            "Endpoint = 203.0.113.10:443\nAllowedIPs = 10.8.0.0/24\nPersistentKeepalive = 25\n"))
        self.assertNotIn(private, result.stdout[result.stdout.index(CLEAR):])
        self.assertEqual(self.calls("qrencode"), [])
        self.assertEqual(self.devices()[0]["wireguard_public_key"], x25519.public_key(private))
        self.assertNowhereKept(private)

    def test_a_public_key_pasted_gives_a_configuration_without_private_key(self):
        result = self.install(f"\ntablet\n3\n{APP_PUBLIC}\n\nn\n")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertEqual(self.devices(), [{"name": "tablet", "wireguard_ip": "10.8.0.2",
                                           "wireguard_public_key": APP_PUBLIC}])
        self.assertIn("PrivateKey = (the one of the app: it never leaves this Device)\nAddress = 10.8.0.2/32\n",
                      result.stdout)
        self.assertEqual(PRIVATE_LINE.findall(result.stdout), [])
        self.assertIn(f"PublicKey = {self.server_public()}\nEndpoint = 203.0.113.10:443\n", result.stdout)
        self.assertEqual(self.calls("qrencode"), [])

    def test_names_addresses_and_keys_are_unique(self):
        first = self.install("\n")  # the public IP, then the input ends at the first name: the key of the server is made
        answers = [
            "Phone", "phone", "3", "not-a-key", APP_PUBLIC, "",  # a name, then a key, refused before the right ones
            "y", "phone", "laptop", "3", APP_PUBLIC, self.server_public(), x25519.public_key(x25519.private_key()), "",
            "n",
        ]
        result = self.install("\n".join(answers) + "\n")
        self.assertEqual(result.returncode, 1, first.output + result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertIn("A name of lowercase letters, digits and dashes", result.stdout)
        self.assertIn("This is not a public key of WireGuard", result.stdout)
        self.assertIn("A Device is named phone already: choose another name.", result.stdout)
        self.assertIn("Another Device has this public key", result.stdout)
        self.assertIn("This is the public key of the server, not the one of the Device.", result.stdout)
        devices = self.devices()
        self.assertEqual([device["name"] for device in devices], ["phone", "laptop"])
        self.assertEqual([device["wireguard_ip"] for device in devices], ["10.8.0.2", "10.8.0.3"])
        self.assertEqual(len({device["wireguard_public_key"] for device in devices}), 2)

    def test_at_least_one_device_is_asked_before_any_choice_to_stop(self):
        result = self.install("\n")
        self.assertIn("At least one is needed", result.stdout)
        self.assertNotIn("Add another Device?", result.stdout)
        self.assertIn("Name of the Device", result.stdout)
        self.assertEqual(self.calls("playbook"), [])
        checks = (ROOT / "roles/wireguard/tasks/checks.yml").read_text()
        self.assertIn("nebula_devices | default([]) | length > 0", checks)

    def test_a_tunnel_not_imported_gets_a_new_pair(self):
        result = self.install("\nphone\n1\n\nn\n\ny\nn\n")
        self.assertEqual(result.returncode, 1, result.output)
        first, second = (fields(configuration)["PrivateKey"] for configuration in scanned(result.stdout))
        self.assertNotEqual(first, second)
        self.assertIn("A new pair of keys is made for phone", result.stdout)
        self.assertEqual(self.devices()[0]["wireguard_public_key"], x25519.public_key(second))
        # The second QR code comes after the screen was erased, and the screen is erased after it too.
        self.assertEqual(result.stdout.count(CLEAR), 2)
        for private in (first, second):
            self.assertNowhereKept(private)

    def test_a_step_cut_while_a_configuration_is_shown_asks_for_the_device_again(self):
        cut = self.install("\nphone\n1\n")  # the input ends while the QR code is on the screen
        self.assertEqual(cut.returncode, 1, cut.output)
        [lost] = scanned(cut.stdout)
        self.assertNotIn("nebula_devices", self.settings())
        self.assertEqual(self.state()["devices"]["answers"], {"shown_unconfirmed": "phone"})
        again = self.install("phone\n1\n\ny\nn\n")
        self.assertEqual(again.returncode, 1, again.output)
        self.assertIn("The configuration of phone was shown, but the installation stopped before it was confirmed: it "
                      "is not kept.", again.stdout)
        self.assertNotIn("Public IP address", again.stdout)  # what was kept is not asked again
        [kept] = scanned(again.stdout)
        self.assertNotEqual(fields(lost)["PrivateKey"], fields(kept)["PrivateKey"])
        self.assertEqual(self.devices()[0]["wireguard_public_key"], x25519.public_key(fields(kept)["PrivateKey"]))
        self.assertNowhereKept(fields(lost)["PrivateKey"])
        self.assertNowhereKept(fields(kept)["PrivateKey"])
        self.assertEqual(self.state()["devices"]["answers"], {"all_added": True})

    def test_a_step_cut_after_the_devices_applies_wireguard_again_without_asking(self):
        failed = self.install(f"\ntablet\n3\n{APP_PUBLIC}\n\nn\n", FAKE_PLAYBOOK_FAILS="1")
        self.assertEqual(failed.returncode, 1, failed.output)
        self.assertEqual(self.state()["devices"]["status"], "failed")
        again = self.install()
        self.assertEqual(again.returncode, 1, again.output)
        self.assertIn(NOT_YET, again.stderr)
        self.assertNotIn("Name of the Device", again.stdout)
        self.assertNotIn("Add another Device?", again.stdout)
        self.assertIn("Devices already added: tablet (10.8.0.2).", again.stdout)
        self.assertEqual(len(self.calls("playbook")), 2)

    def test_stops_when_wireguard_does_not_run(self):
        # WireGuard alone: ssh.socket runs, as the conditions of the installation ask.
        inactive = json.dumps([["is-active", "--quiet", "wg-quick@wg0.service"]])
        result = self.install(f"\ntablet\n3\n{APP_PUBLIC}\n\nn\n", FAKE_SYSTEMCTL_REFUSE=inactive)
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("WireGuard does not run after it was applied: systemctl status wg-quick@wg0.service tells why",
                      result.stderr)
        self.assertEqual(self.state()["devices"]["status"], "failed")

    def test_the_key_of_the_server_is_made_once_and_kept_for_root_alone(self):
        self.install(f"\ntablet\n3\n{APP_PUBLIC}\n\nn\n")
        private = self.settings()["nebula_wireguard_server_private_key"]
        self.assertTrue(wgkeys.is_key(private))
        self.assertEqual(oct(self.config_path.stat().st_mode & 0o777), "0o600")
        self.assertNotIn(private, json.dumps(self.state()))
        self.assertNotIn(private, self.log.read_text())
        self.install()
        self.assertEqual(self.settings()["nebula_wireguard_server_private_key"], private)

    def test_asks_the_public_ip_without_a_default_behind_a_nat(self):
        result = self.install("nope\n10.8.0.9\n198.51.100.20\ntablet\n", FAKE_IP_SOURCE="10.0.0.5")
        self.assertIn("Public IP address of this server: ", result.stdout)
        self.assertIn("nope is not an IP address", result.stdout)
        self.assertIn("10.8.0.9 is not an address the Devices reach from the Internet", result.stdout)
        self.assertEqual(self.settings()["nebula_public_ip"], "198.51.100.20")
        default = self.install(FAKE_IP_SOURCE="203.0.113.10")  # already kept: not asked again
        self.assertNotIn("Public IP address", default.stdout)


class Configure(DevicesTest):
    def setUp(self):
        super().setUp()
        self.write_config()  # an installed server, with the Device phone

    def configure(self, *arguments, answers="", **env):
        result = self.forge("configure", "devices", *arguments, input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def test_lists_the_devices(self):
        result = self.configure()
        self.assertEqual(result.returncode, 0, result.output)
        phone = SETTINGS["nebula_devices"][0]
        self.assertEqual(result.stdout, f"phone  10.8.0.2    {phone['wireguard_public_key']}\n")
        self.assertEqual(self.calls("playbook"), [])

    def test_adds_a_device_and_applies_wireguard(self):
        result = self.configure("add", "laptop", answers="2\n\ny\n")
        self.assertEqual(result.returncode, 0, result.output)
        [private] = PRIVATE_LINE.findall(result.stdout)
        self.assertEqual(self.devices()[1], {"name": "laptop", "wireguard_ip": "10.8.0.3",
                                             "wireguard_public_key": x25519.public_key(private)})
        self.assertNotIn(private, result.stdout[result.stdout.index(CLEAR):])
        self.assertIn("Endpoint = 203.0.113.10:443", result.stdout)
        self.assertAppliedWireGuard(result)
        self.assertNowhereKept(private)
        self.assertEqual(self.state()["configure-devices"]["status"], "done")
        self.assertNotIn("answers", self.state()["configure-devices"])

    def test_asks_the_name_when_it_is_not_given(self):
        result = self.configure("add", answers=f"phone\ntablet\n3\n{APP_PUBLIC}\n\n")
        self.assertEqual(result.returncode, 0, result.output)
        self.assertIn("A Device is named phone already", result.stdout)
        self.assertEqual(self.devices()[1]["name"], "tablet")
        refused = self.configure("add", "phone")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("A Device is named phone already", refused.stderr)

    def test_removes_a_device_and_cuts_its_access_at_once(self):
        self.configure("add", "tablet", answers=f"3\n{APP_PUBLIC}\n\n")
        phone = SETTINGS["nebula_devices"][0]["wireguard_public_key"]
        # A reload that would leave the peer: the Forge removes it from the interface itself.
        result = self.configure("remove", "phone", answers="y\n", FAKE_WG_STALE=phone)
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual([device["name"] for device in self.devices()], ["tablet"])
        self.assertIn(["set", "wg0", "peer", phone, "remove"], [call["argv"] for call in self.calls("wg")])
        self.assertIn("phone is removed: its access to the server is cut.", result.stdout)
        self.assertEqual(len(self.calls("playbook")), 2)

    def test_removes_nothing_unless_confirmed_known_and_not_the_last(self):
        last = self.configure("remove", "phone")
        self.assertEqual(last.returncode, 1)
        self.assertIn("phone is the last Device: Nebula needs at least one to be reached", last.stderr)
        unknown = self.configure("remove", "watch")
        self.assertEqual(unknown.returncode, 1)
        self.assertIn("no Device is named watch (the Devices: phone); nothing was changed", unknown.stderr)
        self.configure("add", "tablet", answers=f"3\n{APP_PUBLIC}\n\n")
        declined = self.configure("remove", "phone", answers="n\n")
        self.assertEqual(declined.returncode, 0, declined.output)
        self.assertIn("Nothing was changed.", declined.stdout)
        self.assertEqual(len(self.devices()), 2)
        self.assertEqual(len(self.calls("playbook")), 1)

    def test_warns_when_the_session_comes_from_the_device_removed(self):
        self.configure("add", "tablet", answers=f"3\n{APP_PUBLIC}\n\n")
        result = self.configure("remove", "phone", answers="y\n", FAKE_SSH_FROM="10.8.0.2")
        self.assertIn("This SSH session comes from phone, through WireGuard: removing it cuts this session at once.",
                      result.stdout)

    def test_a_change_not_applied_is_applied_by_the_next_command(self):
        self.configure("add", "tablet", answers=f"3\n{APP_PUBLIC}\n\n")
        failed = self.configure("remove", "phone", answers="y\n", FAKE_PLAYBOOK_FAILS="1")
        self.assertEqual(failed.returncode, 1, failed.output)
        self.assertEqual(self.state()["configure-devices"]["status"], "failed")
        listed = self.configure()
        self.assertEqual(listed.returncode, 0, listed.output)
        self.assertIn("The previous change of devices was not applied to its end: it is applied first.", listed.stdout)
        self.assertEqual(len(self.calls("playbook")), 3)
        self.assertEqual(self.state()["configure-devices"]["status"], "done")

    def test_refuses_a_server_not_installed_or_being_installed(self):
        self.config_path.unlink()
        missing = self.configure()
        self.assertEqual(missing.returncode, 1)
        self.assertIn("Nebula is not installed on this server, or its installation is in progress", missing.stderr)
        self.write_config()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps({"forge_state": 1, "steps": {"install": {"status": "running"}}}))
        self.state_path.chmod(0o600)
        running = self.configure()
        self.assertEqual(running.returncode, 1)
        self.assertIn("its installation is in progress", running.stderr)

    def test_needs_root(self):
        result = self.configure(NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula configure changes the base of the server: it runs as root alone.", result.stderr)


class Session(DevicesTest):
    """In the session of nebula install, which a terminal that comes back sees again since the last clear."""

    def setUp(self):
        super().setUp()
        del self.env["NEBULA_FORGE_FOREGROUND"]
        self.addCleanup(self.stop_service)

    def service_pid(self):
        path = self.root / "run/install.pid"
        return int(path.read_text()) if path.exists() else None

    def stop_service(self):
        pid = self.service_pid()
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def attach(self, answers=""):
        result = subprocess.run([sys.executable, "-I", str(FORGE), "install"], capture_output=True, text=True,
                                input=answers, cwd=self.root, env=self.env, timeout=TIMEOUT)
        result.output = (result.stdout + result.stderr).replace("\r\n", "\n")
        return result

    def test_the_private_key_is_not_shown_again_once_the_screen_is_erased(self):
        first = self.attach("\nlaptop\n2\n")  # leaves the configuration on the screen, the assistant at its pause
        [private] = PRIVATE_LINE.findall(first.output)
        back = self.attach()  # not confirmed yet: the screen as it was, the configuration still on it
        self.assertIn(private, back.output)
        confirmed = self.attach("\ny\n")  # Enter: the screen is erased; imported: yes; then Add another Device?
        self.assertIn("Add another Device?", confirmed.output)
        again = self.attach()  # the screen since it was erased
        self.assertIn("Add another Device?", again.output)
        self.assertNotIn(private, again.output)
        end = self.attach("n\n")
        self.assertIn(NOT_YET, end.output)
        self.assertNotIn(private, end.output)
        deadline = time.monotonic() + TIMEOUT
        while self.service_pid() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertNowhereKept(private)  # the output of the service, its journal, included


class Keys(unittest.TestCase):
    def test_refuses_what_is_not_a_key(self):
        for wrong in ("", "abc", "A" * 44, base64.b64encode(b"x" * 31).decode(), base64.b64encode(b"x" * 33).decode()):
            self.assertFalse(wgkeys.is_key(wrong), wrong)
        self.assertTrue(wgkeys.is_key(x25519.private_key()))


class Role(unittest.TestCase):
    def test_opens_the_port_of_wireguard_as_the_role_security_does(self):
        rule = re.compile(r"community\.general\.ufw:\n\s+rule: allow\n\s+port: \"\{\{ (\w+) \}\}\"\n\s+proto: udp\n"
                          r"\s+comment: WireGuard\n")
        self.assertEqual(rule.findall((ROOT / "roles/wireguard/tasks/server.yml").read_text()), ["wireguard_port"])
        self.assertEqual(rule.findall((ROOT / "roles/security/tasks/firewall.yml").read_text()),
                         ["security_wireguard_port"])


if __name__ == "__main__":
    unittest.main()
