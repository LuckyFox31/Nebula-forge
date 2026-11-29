"""Tests of the switch of SSH to WireGuard (#248, ADR 0038): the step ssh-switch of sudo nebula install, and
nebula-forge ssh-reopen, which the units of the reopening run.

The Forge runs as a command (tests/forge_support.py) on a fake server that passed the checks and has its Devices: fake
sshd (it listens on 10.8.0.1 alone once 01-nebula-listen.conf is there), ss and journalctl (the owner opens sessions
through WireGuard when the test says so, before or after the close), ufw (its numbered rules), systemctl, pgrep and
userdel. The proofs that matter most: the public access is never closed without a session of ops seen through
WireGuard; once closed, it opens again by itself, by the Forge, by the timer when the Forge is gone, at the boot of the
server; and a cut anywhere leaves a way in.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import datetime
import hashlib
import json
import os
import pathlib
import shlex
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import OWNER_KEY, ROOT, SETTINGS, ForgeTest  # noqa: E402

from nebula_forge import ssh_switch  # noqa: E402
from nebula_forge.state import State  # noqa: E402

NOT_YET = "the rest of the installation is not part of this release of the Forge yet"
UFW_COMMENT = "nebula-forge: public SSH until the switch to WireGuard"
DEVICE = {"name": "phone", "wireguard_ip": "10.8.0.2",
          "wireguard_public_key": SETTINGS["nebula_devices"][0]["wireguard_public_key"]}
SECOND_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAISecondKeyOfTheOwnerOfTheTes tablet"
REMINDER = "Keep this SSH session open until the end of this step"
CONSOLE = "the console of your host (rescue or KVM, in its panel) still reaches the server"


def fingerprint(key):
    blob = key.split()[1]
    digest = hashlib.sha256(base64.b64decode(blob + "=" * (-len(blob) % 4))).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


class SwitchTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.make_server()
        self.env.update(
            NEBULA_FORGE_FOREGROUND="1",
            NEBULA_FORGE_LAST_STEP="ssh-switch",
            NEBULA_FORGE_SYSTEMD_DIR=str(self.root / "etc/systemd/system"),
            NEBULA_FORGE_SSH_PROOF_WAIT="3",
            NEBULA_FORGE_SSH_SWITCH_DELAY="3",
            NEBULA_FORGE_SSH_LOGOUT_WAIT="3",
            NEBULA_FORGE_SSH_MARGIN="60",
            NEBULA_FORGE_SSH_POLL="0.05",
            # The firewall of preflight: SSH open to all, and the port of WireGuard opened by the role wireguard.
            FAKE_UFW_RULES=json.dumps([["22/tcp", "comment", UFW_COMMENT], ["443/udp", "comment", "WireGuard"]]),
            FAKE_OWNER="before,after",
        )
        self.ready_for_the_switch()

    def ready_for_the_switch(self):
        """The server after the steps preflight, devices and cloudflare: the installation in progress, a Device, no key
        of ops."""
        self.write_config(nebula_initial_user=None, nebula_devices=[DEVICE])
        with self.forge_environment():
            state = State()
            state.begin("install")
            state.done("preflight")
            state.done("devices")
            state.done("cloudflare")

    def install(self, answers="y\n", **env):
        result = self.forge("install", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def settings(self):
        return json.loads(self.config_path.read_text())

    def listen_file(self):
        return self.root / "etc/ssh/sshd_config.d/01-nebula-listen.conf"

    def unit(self, name):
        return self.root / "etc/systemd/system" / name

    def marker(self):
        path = self.state_path.parent / "ssh-switch.json"
        return json.loads(path.read_text()) if path.exists() else None

    def rules(self):
        """The rules of UFW, as ufw status numbered gives them: (to, from, comment)."""
        state = self.ufw()
        if state is None:
            # ufw never ran: its rules are those of the server at first.
            state = {"rules": [{"argv": argv, "v6": v6} for argv in json.loads(self.env["FAKE_UFW_RULES"])
                               for v6 in ((False,) if argv[0] == "in" else (False, True))]}
        found = []
        for rule in [rule for rule in state["rules"] if not rule["v6"]] + [rule for rule in state["rules"] if rule["v6"]]:
            argv = rule["argv"]
            comment = argv[argv.index("comment") + 1] if "comment" in argv else None
            if argv[0] == "in":
                found.append((f"{argv[argv.index('port') + 1]}/tcp on {argv[argv.index('on') + 1]}",
                              argv[argv.index("from") + 1], comment))
            else:
                found.append((argv[0] + (" (v6)" if rule["v6"] else ""), "Anywhere", comment))
        return found

    def public_ssh(self):
        return [rule for rule in self.rules() if rule[0].split()[0] in ("22/tcp", "22", "OpenSSH")
                and " on wg0" not in rule[0]]

    def owner_opens_new_sessions(self):
        """The owner comes back: the sessions he opened stay open, and he opens new ones when the test says so."""
        path = self.fake_dir / "ssh-connections.json"
        if path.exists():
            state = json.loads(path.read_text())
            state["looks"] = {}
            path.write_text(json.dumps(state))

    def argvs(self, program):
        return [call["argv"] for call in self.calls(program)]

    def ordered(self):
        return [(call["program"], call["argv"]) for call in self.calls()]

    def assertClosed(self):
        self.assertEqual(self.listen_file().read_text(),
                         (ROOT / "roles/security/templates/01-nebula-listen.conf.j2").read_text()
                         .replace("{{ security_ssh_listen_address }}", "10.8.0.1"))
        self.assertEqual(self.public_ssh(), [])
        self.assertIn(("22/tcp on wg0", "10.8.0.0/24", "SSH from the Devices"), self.rules())
        self.assertIn(("443/udp", "Anywhere", "WireGuard"), self.rules())

    def assertOpenToThePublic(self):
        self.assertFalse(self.listen_file().exists())
        self.assertIn(("22/tcp", "Anywhere", UFW_COMMENT), self.rules())
        self.assertIn(("22/tcp (v6)", "Anywhere", UFW_COMMENT), self.rules())
        # SSH was checked by sshd -t, then restarted, after the file was removed.
        last_restart = max(index for index, call in enumerate(self.ordered())
                           if call == ("systemctl", ["restart", "ssh.socket"]))
        checks = [index for index, call in enumerate(self.ordered()) if call == ("sshd", ["-t"])]
        self.assertTrue(any(index < last_restart for index in checks))

    def assertAWayIn(self):
        """Whatever was cut: SSH is open to the public, or its reopening is armed and does not need the Forge, or the
        switch was proven through WireGuard."""
        open_to_all = not self.listen_file().exists() and self.public_ssh()
        marker = self.marker()
        armed = (marker is not None and marker["status"] in ("armed", "closed") and self.unit(ssh_switch.TIMER).exists()
                 and self.unit(ssh_switch.SERVICE).exists())
        proven = (marker is not None and marker["status"] == "proven") or (
            self.state().get("ssh-switch", {}).get("answers", {}).get("proven"))
        self.assertTrue(open_to_all or armed or proven, (marker, self.rules(), self.listen_file().exists()))

    def assertSwitched(self, result):
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertEqual(self.state()["ssh-switch"]["status"], "done", result.output)
        self.assertClosed()
        self.assertIsNone(self.marker())
        self.assertFalse(self.unit(ssh_switch.TIMER).exists())
        self.assertFalse(self.unit(ssh_switch.SERVICE).exists())

    def fire(self, unit=ssh_switch.SERVICE):
        """systemd runs the service of the reopening, as the timer or the boot does: its own command, alone."""
        text = self.unit(unit).read_text()
        [line] = [line for line in text.splitlines() if line.startswith("ExecStart=")]
        command = shlex.split(line[len("ExecStart="):])
        return subprocess.run(command, capture_output=True, text=True, cwd="/", env=self.env)


class Switch(SwitchTest):
    def test_closes_ssh_to_the_public_once_a_session_of_ops_is_seen_through_wireguard(self):
        result = self.install()
        self.assertSwitched(result)
        out = result.stdout
        # The reminder comes first, before anything changes.
        self.assertIn(REMINDER, out)
        self.assertIn(CONSOLE, out)
        self.assertLess(out.index(REMINDER), out.index("Give these keys to ops?"))
        self.assertLess(out.rindex(REMINDER), out.index("SSH is closed to the public"))
        # The keys of the initial user, shown, then the keys of ops once confirmed, applied by the role users.
        self.assertIn(f"ssh-ed25519 {fingerprint(OWNER_KEY)} owner@laptop", out)
        settings = self.settings()
        self.assertEqual(settings["nebula_ops_ssh_keys"], [OWNER_KEY])
        self.assertEqual(settings["nebula_initial_user"], "ubuntu")
        [playbook] = self.calls("playbook")
        self.assertEqual(playbook["argv"][playbook["argv"].index("--tags") + 1], "users")
        self.assertIn("ssh ops@10.8.0.1", out)
        self.assertIn("Seen: a session of ops from phone (10.8.0.2), through WireGuard.", out)
        self.assertIn("Seen: a new session of ops from phone (10.8.0.2).", out)
        calls = self.ordered()
        # The reopening is armed before anything closes: a timer, and a service run at boot.
        arm = calls.index(("systemctl", ["restart", ssh_switch.TIMER]))
        self.assertIn(("systemctl", ["enable", ssh_switch.SERVICE]), calls[:arm])
        first_restart = calls.index(("systemctl", ["restart", "ssh.socket"]))
        self.assertLess(arm, first_restart)
        # sshd -t checks the configuration before SSH is restarted.
        self.assertIn(("sshd", ["-t"]), calls[arm:first_restart])
        # The firewall is closed after SSH: its public rules of SSH are deleted, IPv4 and IPv6.
        deletes = [index for index, call in enumerate(calls) if call[0] == "ufw" and call[1][:2] == ["--force", "delete"]]
        self.assertEqual(len(deletes), 2)
        self.assertLess(first_restart, deletes[0])
        # Disarmed once proven.
        self.assertIn(("systemctl", ["disable", "--now", ssh_switch.TIMER]), calls)
        # root was refused already: SSH is not reloaded for it.
        self.assertNotIn(("systemctl", ["try-reload-or-restart", "ssh.service"]), calls)
        # The initial user, logged out, is deleted.
        self.assertEqual(self.argvs("userdel"), [["--remove", "ubuntu"]])
        self.assertIn("The initial user ubuntu is deleted, with its home.", out)
        # Warned before anything was confirmed: what the home holds is lost with the user.
        warning = out.index("At the end of this step, the initial user ubuntu is deleted, and ")
        self.assertIn("with all it holds", out[warning:])
        self.assertLess(warning, out.index("Give these keys to ops?"))

    def test_deletes_every_rule_that_lets_ssh_in_from_the_public(self):
        self.env["FAKE_UFW_RULES"] = json.dumps([["OpenSSH"], ["22"], ["22/tcp", "comment", UFW_COMMENT],
                                                 ["443/udp", "comment", "WireGuard"], ["80/tcp"]])
        result = self.install()
        self.assertSwitched(result)
        self.assertEqual(self.public_ssh(), [])
        self.assertIn(("80/tcp", "Anywhere", None), self.rules())

    def test_the_timer_and_the_boot_do_nothing_once_the_switch_is_proven(self):
        self.assertSwitched(self.install())
        before = len(self.calls("ufw"))
        result = self.forge("ssh-reopen")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing to open again", result.stdout)
        self.assertEqual(len(self.calls("ufw")), before)
        self.assertClosed()


class NeverWithoutProof(SwitchTest):
    def assertNothingClosed(self, result):
        self.assertEqual(result.returncode, 1, result.output)
        self.assertFalse(self.listen_file().exists())
        self.assertNotIn(["restart", "ssh.socket"], self.argvs("systemctl"))
        self.assertNotIn(["enable", ssh_switch.SERVICE], self.argvs("systemctl"))
        self.assertEqual([argv for argv in self.argvs("ufw") if "delete" in argv], [])
        self.assertIn(("22/tcp", "Anywhere", UFW_COMMENT), self.rules())
        self.assertEqual(self.state()["ssh-switch"]["status"], "failed")
        self.assertEqual(self.argvs("userdel"), [])

    def test_closes_nothing_on_a_confirmation_alone(self):
        result = self.install("y\n" + "y\nyes\n\n" * 5, FAKE_OWNER="")
        self.assertNothingClosed(result)
        self.assertIn("no SSH session of ops through WireGuard was seen within 1 minute: nothing was closed",
                      result.stderr)

    def test_a_session_that_does_not_come_through_wireguard_from_a_device_is_no_proof(self):
        for name, env in {
            "from another address of the network": {"FAKE_OWNER_FROM": "10.8.0.9"},
            "to the public address": {"FAKE_OWNER_TO": "203.0.113.10"},
            "of another user": {"FAKE_OWNER_USER": "ubuntu"},
            "not accepted by sshd": {"FAKE_OWNER_UNACCEPTED": "1"},
            "closed at once": {"FAKE_OWNER_GONE": "1"},
        }.items():
            with self.subTest(name):
                self.setUp()
                result = self.install(**env)
                self.assertNothingClosed(result)
                self.assertIn("nothing was closed", result.stderr)

    def test_refuses_another_port_of_ssh(self):
        result = self.install(FAKE_SSHD=json.dumps({"port": ["2222"]}))
        self.assertNothingClosed(result)
        self.assertIn("SSH listens on the port 2222", result.stderr)

    def test_closes_nothing_when_the_reopening_cannot_be_armed(self):
        refused = [["is-active", "--quiet", ssh_switch.TIMER]]
        result = self.install(FAKE_SYSTEMCTL_REFUSE=json.dumps(refused))
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(f"the timer {ssh_switch.TIMER} does not run: the public access was not closed", result.stderr)
        self.assertFalse(self.listen_file().exists())
        self.assertEqual([argv for argv in self.argvs("ufw") if "delete" in argv], [])
        self.assertNotIn(("sshd", ["-t"]), self.ordered()[:self.ordered().index(("systemctl", refused[0]))])
        self.assertIsNone(self.marker())

    def test_sshd_refusing_ssh_on_wireguard_opens_it_again_at_once(self):
        result = self.install(FAKE_SSHD_T_FAILS_LISTEN="1")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("sshd -t refuses the configuration of SSH on WireGuard", result.stderr)
        self.assertFalse(self.listen_file().exists())
        self.assertEqual([argv for argv in self.argvs("ufw") if "delete" in argv], [])
        self.assertIn("SSH is open to the public again (closing failed).", result.stdout)
        self.assertIsNone(self.marker())
        self.assertFalse(self.unit(ssh_switch.TIMER).exists())


class Reopening(SwitchTest):
    def test_opens_again_by_itself_when_no_session_comes_after_the_close_and_says_it(self):
        result = self.install(FAKE_OWNER="before")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("SSH is open to the public again (no connection through WireGuard was seen within 1 minute).",
                      result.stdout)
        self.assertIn("no new SSH session of ops through WireGuard was seen within 1 minute after SSH was closed to "
                      "the public: it is open to the public again", result.stderr)
        self.assertOpenToThePublic()
        self.assertIsNone(self.marker())
        self.assertFalse(self.unit(ssh_switch.TIMER).exists())
        self.assertEqual(self.argvs("userdel"), [])
        self.assertEqual(self.state()["ssh-switch"]["status"], "failed")
        # Run again: the session already open counts before the close, a new one is needed after it.
        self.owner_opens_new_sessions()
        self.assertSwitched(self.install(""))

    def test_the_session_seen_before_the_close_is_no_proof_after_it(self):
        result = self.install(FAKE_OWNER="before", FAKE_OWNER_LOOKS="1")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertOpenToThePublic()

    def test_the_timer_opens_it_again_when_the_forge_is_gone(self):
        result = self.install(FAKE_KILL_FORGE_AT="ss after-close", NEBULA_FORGE_SSH_SWITCH_DELAY="1",
                              NEBULA_FORGE_SSH_MARGIN="1")
        self.assertEqual(result.returncode, -9, result.output)
        # Closed, and the reopening armed in systemd: a timer at the deadline, a service at every boot.
        self.assertClosed()
        marker = self.marker()
        self.assertEqual(marker["status"], "closed")
        deadline = datetime.datetime.fromtimestamp(marker["deadline"], datetime.timezone.utc)
        timer = self.unit(ssh_switch.TIMER).read_text()
        self.assertIn(f"OnCalendar={deadline:%Y-%m-%d %H:%M:%S} UTC\n", timer)
        self.assertEqual(marker["deadline"], marker["armed_at"] + 2)
        self.assertIn("WantedBy=timers.target", timer)
        self.assertIn(["enable", ssh_switch.TIMER], self.argvs("systemctl"))
        # The timer fires once the deadline is passed: the service runs alone, the Forge is gone.
        while time.time() <= marker["deadline"]:
            time.sleep(0.1)
        fired = self.fire()
        self.assertEqual(fired.returncode, 0, fired.stderr)
        self.assertOpenToThePublic()
        self.assertEqual(self.marker()["status"], "reopened")
        self.assertIn("the Forge was gone", self.marker()["reason"])
        # The installation taken up again says it, then switches again.
        self.owner_opens_new_sessions()
        again = self.install("")
        self.assertIn("the server opened SSH to the public again by itself at", again.stdout)
        self.assertIn("no connection through WireGuard was seen within the delay, and the Forge was gone",
                      again.stdout)
        self.assertSwitched(again)

    def test_a_restart_of_the_server_opens_it_again(self):
        result = self.install(FAKE_KILL_FORGE_AT="ss after-close")
        self.assertEqual(result.returncode, -9, result.output)
        service = self.unit(ssh_switch.SERVICE).read_text()
        self.assertIn("WantedBy=multi-user.target", service)
        self.assertIn("Type=oneshot", service)
        self.assertIn(["enable", ssh_switch.SERVICE], self.argvs("systemctl"))
        # The server starts again before the deadline: the service run at boot opens SSH at once.
        self.assertLess(time.time(), self.marker()["deadline"])
        booted = self.fire()
        self.assertEqual(booted.returncode, 0, booted.stderr)
        self.assertOpenToThePublic()
        self.assertEqual(self.marker()["reason"],
                         "the server started again before a connection through WireGuard was seen")
        # Run twice, as the timer would after it: nothing more.
        before = len(self.calls("ufw"))
        self.assertEqual(self.fire(ssh_switch.SERVICE).returncode, 0)
        self.assertEqual(len(self.calls("ufw")), before)

    def test_a_marker_that_cannot_be_read_opens_ssh_again(self):
        path = self.state_path.parent / "ssh-switch.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json")
        result = self.forge("ssh-reopen")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertOpenToThePublic()

    def test_ssh_reopen_needs_root(self):
        result = self.forge("ssh-reopen", NEBULA_FORGE_ROOT_UID="0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("runs as root alone", result.stderr)


class Resume(SwitchTest):
    CUTS = (
        "systemctl enable nebula-forge-ssh-reopen.service",  # the reopening half armed
        "sshd -t",  # the file of SSH on WireGuard written, not yet checked
        "systemctl restart ssh.socket",  # SSH not yet moved
        "ufw --force delete",  # the firewall half closed
        "ss after-close",  # closed, waiting for the proof
        "systemctl disable --now nebula-forge-ssh-reopen.timer",  # proven, its reopening being removed
        "pgrep",  # proven, the initial user not yet deleted
        "userdel",
    )

    def test_a_cut_anywhere_leaves_a_way_in_and_is_taken_up(self):
        for cut in self.CUTS:
            with self.subTest(cut):
                self.setUp()
                first = self.install(FAKE_KILL_FORGE_AT=cut)
                self.assertEqual(first.returncode, -9, first.output)
                self.assertTrue((self.fake_dir / "forge-killed").exists())
                self.assertAWayIn()
                self.owner_opens_new_sessions()
                again = self.install("")
                self.assertSwitched(again)
                self.assertEqual(self.argvs("userdel"), [["--remove", "ubuntu"]])
                # The keys were asked once.
                self.assertNotIn("Give these keys to ops?", again.stdout)


class Keys(SwitchTest):
    def test_refusing_the_keys_changes_nothing_and_asks_again(self):
        result = self.install("n\n")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("the keys were not given to ops", result.stderr)
        self.assertNotIn("nebula_ops_ssh_keys", self.settings())
        self.assertEqual(self.calls("playbook"), [])
        self.assertFalse(self.listen_file().exists())
        again = self.install("y\n")
        self.assertIn("Give these keys to ops?", again.stdout)
        self.assertSwitched(again)

    def test_gives_ops_each_key_once_without_its_options(self):
        self.authorize_key("ubuntu", "# a comment\n\n"
                           f'no-port-forwarding,command="echo hello" {OWNER_KEY}\n{OWNER_KEY}\n'
                           "ssh-ed25519 notbase64!! broken\n")
        (self.fake_dir / "home/ubuntu/.ssh/authorized_keys2").write_text(SECOND_KEY + "\n")
        result = self.install()
        self.assertSwitched(result)
        self.assertEqual(self.settings()["nebula_ops_ssh_keys"], [OWNER_KEY, SECOND_KEY])
        self.assertIn("The options written before a key in authorized_keys (command=, from=...) are not given to ops.",
                      result.stdout)
        self.assertIn(f"ssh-ed25519 {fingerprint(SECOND_KEY)} tablet", result.stdout)

    def test_the_role_users_gives_ops_the_keys_of_the_configuration(self):
        tasks = (ROOT / "roles/users/tasks/ops.yml").read_text()
        self.assertIn("nebula_ops_ssh_keys | default([])", tasks)
        self.assertIn("exclusive: true", tasks)


class InitialUser(SwitchTest):
    def test_waits_for_the_initial_user_to_be_logged_out_and_never_stops_its_processes(self):
        result = self.install(FAKE_USER_PROCESSES="3")
        self.assertSwitched(result)
        self.assertIn("Close every session of ubuntu", result.stdout)
        # What holds the user is shown, with the command that closes it: the Forge never runs it itself.
        self.assertIn("    4242 sshd-session: ubuntu@pts/0", result.stdout)
        self.assertIn("    sudo loginctl terminate-user ubuntu", result.stdout)
        self.assertGreaterEqual(len(self.calls("pgrep")), 4)
        calls = self.ordered()
        self.assertLess(max(index for index, call in enumerate(calls) if call[0] == "pgrep"),
                        calls.index(("userdel", ["--remove", "ubuntu"])))
        for program in ("kill", "pkill", "loginctl"):
            self.assertNotIn(program, self.programs())

    def test_keeps_an_initial_user_that_still_runs_processes_then_deletes_it_later(self):
        result = self.install(FAKE_USER_PROCESSES="100000")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("ubuntu still runs processes", result.stderr)
        self.assertEqual(self.argvs("userdel"), [])
        # The switch stays proven: taken up again, the step deletes the user, without a new switch.
        self.assertClosed()
        restarts = self.argvs("systemctl").count(["restart", "ssh.socket"])
        again = self.install("", FAKE_USER_PROCESSES="0")
        self.assertSwitched(again)
        self.assertIn("SSH listens on WireGuard alone already: the switch was proven.", again.stdout)
        self.assertEqual(self.argvs("systemctl").count(["restart", "ssh.socket"]), restarts)
        self.assertEqual(self.argvs("userdel"), [["--remove", "ubuntu"]])

    def test_root_is_refused_its_login_never_deleted(self):
        self.make_server(user="root")
        self.ready_for_the_switch()
        result = self.install(FAKE_SSHD=json.dumps({"permitrootlogin": ["prohibit-password"]}))
        self.assertSwitched(result)
        self.assertEqual(self.settings()["nebula_initial_user"], "root")
        self.assertIn("\nPermitRootLogin no\n", self.sshd_file().read_text())
        calls = self.ordered()
        reload = calls.index(("systemctl", ["try-reload-or-restart", "ssh.service"]))
        self.assertEqual(calls[reload - 1], ("sshd", ["-t"]))
        self.assertEqual(self.argvs("userdel"), [])
        self.assertEqual(self.argvs("pgrep"), [])
        self.assertIn("root is the user of your host: it is kept, its SSH login refused.", result.stdout)
        self.assertNotIn("At the end of this step, the initial user", result.stdout)

    def test_never_deletes_ops_dev_nor_a_user_of_the_system(self):
        for user, env in (("ops", {}), ("dev", {}), ("daemon", {"FAKE_UID": "1"})):
            with self.subTest(user):
                self.setUp()
                self.write_config(nebula_initial_user=user, nebula_devices=[DEVICE])
                self.authorize_key(user)
                result = self.install(**env)
                self.assertSwitched(result)
                self.assertEqual(self.argvs("userdel"), [])


class Roles(unittest.TestCase):
    def test_the_forge_writes_ssh_and_the_firewall_as_the_role_security_does(self):
        """A full run of the roles after the switch finds what the Forge wrote, and changes nothing."""
        listen = (ROOT / "roles/security/tasks/wireguard-only.yml").read_text()
        self.assertIn("src: 01-nebula-listen.conf.j2", listen)
        self.assertIn("dest: /etc/ssh/sshd_config.d/01-nebula-listen.conf", listen)
        template = (ROOT / ssh_switch.LISTEN_TEMPLATE).read_text()
        self.assertEqual(template.count("{{"), 1)
        self.assertIn(ssh_switch.LISTEN_VARIABLE, template)
        defaults = (ROOT / "roles/security/defaults/main.yml").read_text()
        self.assertIn(f"security_ssh_listen_address: {ssh_switch.SERVER}\n", defaults)
        self.assertIn(f"security_wireguard_network: {ssh_switch.DEVICES_NETWORK}\n", defaults)
        self.assertIn(f"security_wireguard_interface: {ssh_switch.INTERFACE}\n", defaults)
        firewall = (ROOT / "roles/security/tasks/firewall.yml").read_text()
        rule = dict(zip(ssh_switch.DEVICES_RULE[2::2], ssh_switch.DEVICES_RULE[3::2]))
        self.assertIn(
            "    rule: allow\n    direction: in\n    interface: \"{{ security_wireguard_interface }}\"\n"
            "    from_ip: \"{{ security_wireguard_network }}\"\n"
            f"    port: \"{rule['port']}\"\n    proto: {rule['proto']}\n    comment: {ssh_switch.DEVICES_RULE[-1]}\n",
            firewall)
        check = (ROOT / "roles/security/tasks/ssh-on-wireguard.yml").read_text()
        self.assertIn("security_ssh_listen_address ~ ':22'", check)

    def test_the_end_of_site_yml_deletes_the_same_users_never_while_they_run_a_process(self):
        tasks = (ROOT / "roles/security/tasks/wireguard-only.yml").read_text()
        self.assertIn(f"nebula_initial_user not in {list(ssh_switch.KEPT_USERS)}", tasks)
        self.assertIn("pgrep --uid", tasks)


if __name__ == "__main__":
    unittest.main()
