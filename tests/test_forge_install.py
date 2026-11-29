"""Tests of sudo nebula install, its first step (#246): the blocking conditions, the corrections proposed then applied
after agreement, the validation of sshd before any reload, and the installation taken up where it stopped without
asking again; and the frame of the steps of the assistant, on which the next steps hang.

The Forge runs as a command (tests/forge_support.py) on a fake server (make_server): fake ps, journalctl, sshd,
systemctl, ufw, timedatectl, ss, apt-get at the head of the PATH, the answers on the standard input. Here the
assistant runs in the command itself (NEBULA_FORGE_FOREGROUND); tests/test_forge_session.py runs it in its session.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import ForgeTest  # noqa: E402

NOT_YET = "the rest of the installation is not part of this release of the Forge yet"
INSECURE = {"passwordauthentication": ["yes"], "kbdinteractiveauthentication": ["yes"], "permitrootlogin": ["yes"]}


class InstallTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.make_server()
        self.env["NEBULA_FORGE_FOREGROUND"] = "1"
        # The steps after the checks of the server have their own tests (tests/test_forge_devices.py...).
        self.env["NEBULA_FORGE_LAST_STEP"] = "preflight"

    def install(self, answers="", **env):
        result = self.forge("install", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def insecure(self, **changes):
        """SSH accepts passwords and root, UFW is off, the clock is not synchronized."""
        self.env.update(FAKE_SSHD=json.dumps({**INSECURE, **changes}), FAKE_UFW_ACTIVE="", FAKE_NTP_OFF="1")

    def assertReachedTheEndOfThisRelease(self, result):
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn(NOT_YET, result.stderr)
        self.assertEqual(self.state()["preflight"]["status"], "done")
        self.assertEqual(self.state()["install"]["status"], "running")

    def assertNothingChanged(self, result):
        self.assertEqual(result.returncode, 1, result.output)
        self.assertFalse(self.sshd_file().exists())
        # systemctl reads alone: whether ssh.socket runs.
        self.assertEqual([call["argv"] for call in self.calls("systemctl") if call["argv"][0] != "is-active"], [])
        self.assertEqual([call["argv"] for call in self.calls("ufw")], [["status"]] * len(self.calls("ufw")))
        self.assertEqual([call for call in self.calls("timedatectl") if call["argv"][0] != "show"], [])
        self.assertEqual(self.calls("apt-get"), [])


class Conditions(InstallTest):
    def test_a_server_that_meets_the_conditions_needs_no_answer(self):
        result = self.install()
        self.assertReachedTheEndOfThisRelease(result)
        self.assertIn("The server meets the conditions of Nebula", result.stdout)
        self.assertIn("Nothing to correct.", result.stdout)
        self.assertNothingChanged(result)

    def test_each_blocking_condition_stops_the_installation_and_says_what_to_do(self):
        cases = {
            "debian": ({"os": 'PRETTY_NAME="Debian GNU/Linux 13"\nID=debian\nVERSION_ID="13"\n'},
                       "This server runs Debian GNU/Linux 13: Nebula installs on Ubuntu 26.04 LTS alone.",
                       "Reinstall the server with Ubuntu 26.04 LTS"),
            "older ubuntu": ({"os": 'PRETTY_NAME="Ubuntu 24.04.3 LTS"\nID=ubuntu\nVERSION_ID="24.04"\n'},
                             "This server runs Ubuntu 24.04.3 LTS", "Reinstall the server with Ubuntu 26.04 LTS"),
            "no ssh": ({"FAKE_NO_SSH": "1"}, "The installation does not run in an SSH session.",
                       "Open an SSH session to this server with your key"),
            "password": ({"FAKE_SSH_METHOD": "password"}, "Your SSH session was opened by password, not with a key.",
                         "ssh-copy-id ubuntu@<server>"),
            "unknown": ({"FAKE_SSH_NO_JOURNAL": "1"}, "The Forge cannot tell how your SSH session was opened",
                        "Open a new SSH session with your key"),
            "no key": ({"keys": "# nothing here\n\n"}, "No SSH key is authorized for ubuntu",
                       "Add your public key there"),
            "docker": ({"docker": True}, "Docker is already installed on this server",
                       "Nebula installs on a fresh server alone"),
            "web port": ({"FAKE_SS": 'LISTEN 0 511 0.0.0.0:443 0.0.0.0:* users:(("nginx",pid=812,fd=6))\n'},
                         "Something already listens on the TCP port 443 (nginx)", "Remove what listens there"),
            "another port of ssh": ({"FAKE_SSHD": json.dumps({"port": ["2222"]})},
                                    "SSH listens on the port 2222: Nebula keeps it on the port 22 alone",
                                    "Set Port 22 alone in /etc/ssh/sshd_config"),
            "a second port of ssh": ({"FAKE_SSHD": json.dumps({"port": ["22", "2222"]})},
                                     "SSH listens on the port 22, 2222", "systemctl restart ssh.socket"),
            "no ssh.socket": ({"FAKE_SYSTEMCTL_REFUSE": json.dumps([["is-active", "--quiet", "ssh.socket"]])},
                              "SSH is not started by ssh.socket, as on Ubuntu 26.04 LTS",
                              "Run systemctl enable --now ssh.socket"),
        }
        for name, (change, what, fix) in cases.items():
            with self.subTest(name):
                self.setUp()
                change = dict(change)
                if "os" in change:
                    (self.root / "etc/os-release").write_text(change.pop("os"))
                if "keys" in change:
                    self.authorize_key("ubuntu", change.pop("keys"))
                if change.pop("docker", False):
                    self.fake("docker", "")
                result = self.install(**change)
                self.assertNothingChanged(result)
                self.assertIn("This server cannot receive Nebula yet:", result.stdout)
                self.assertIn(f"  x {what}", result.stdout)
                self.assertIn(fix, result.stdout)
                self.assertIn("nebula: error: the server does not meet the conditions of Nebula: fix what is listed "
                              "above, then run the same command again; nothing was changed", result.stderr)
                self.assertNotIn("install", self.state())

    def test_says_every_condition_missing_at_once(self):
        self.fake("docker", "")
        result = self.install(FAKE_SSH_METHOD="keyboard-interactive",
                              FAKE_SS="LISTEN 0 4096 *:80 *:*\n")
        self.assertNothingChanged(result)
        for what in ("opened by keyboard-interactive", "Docker is already installed", "the TCP port 80 (a program)"):
            self.assertIn(what, result.stdout)

    def test_needs_root(self):
        result = self.install(NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula: error: nebula install changes the base of the server: it runs as root alone. Run it "
                      "with sudo", result.stderr)
        self.assertFalse(self.state_path.exists())

    def test_reads_the_keys_where_sshd_looks_for_them(self):
        self.authorize_key("ubuntu", "")
        keys = self.root / "etc/ssh/keys/ubuntu"
        keys.parent.mkdir(parents=True)
        keys.write_text("ssh-ed25519 AAAA owner\n")
        result = self.install(FAKE_SSHD=json.dumps({"authorizedkeysfile": [f"{self.root}/etc/ssh/keys/%u"]}))
        self.assertReachedTheEndOfThisRelease(result)

    def test_an_installation_interrupted_is_taken_up_not_refused_as_a_server_that_is_not_fresh(self):
        self.assertEqual(self.install(FAKE_SSHD=json.dumps(INSECURE)).returncode, 1)  # cut at its first question
        self.assertEqual(self.state()["install"]["status"], "running")
        # Docker came with the installation, and a web port is taken by Traefik: still the same installation.
        self.fake("docker", "")
        result = self.install("y\ny\n", FAKE_SSHD=json.dumps(INSECURE),
                              FAKE_SS='LISTEN 0 4096 0.0.0.0:443 0.0.0.0:* users:(("docker-proxy",pid=1,fd=4))\n')
        self.assertReachedTheEndOfThisRelease(result)
        self.assertIn("An installation of Nebula is in progress on this server: it goes on where it stopped",
                      result.stdout)
        self.assertNotIn("Docker is already installed", result.stdout)

    def test_refuses_a_server_where_nebula_is_installed(self):
        self.state_path.parent.mkdir(mode=0o700, parents=True)
        self.state_path.write_text(json.dumps({"forge_state": 1, "steps": {"install": {"status": "done"}}}))
        self.state_path.chmod(0o600)
        result = self.install()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Nebula is already installed on this server: sudo nebula update applies a new version, sudo "
                      "nebula configure changes a setting", result.stderr)
        self.assertEqual(self.calls("sshd"), [])

    def test_refuses_a_server_with_a_configuration_and_no_installation_in_progress(self):
        self.write_config()
        result = self.install()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Nebula is already installed on this server", result.stderr)


class Corrections(InstallTest):
    def test_lists_the_corrections_then_applies_each_only_once_agreed(self):
        self.insecure()
        result = self.install("y\ny\ny\ny\n")
        self.assertReachedTheEndOfThisRelease(result)
        listing = result.stdout.index("The Forge can correct this, if you agree:")
        first_question = result.stdout.index("Correct it?")
        self.assertLess(listing, first_question)
        for problem in ("SSH accepts to open a session with a password.", "SSH lets root open a session",
                        "No firewall refuses what comes in.", "The clock of the server is not synchronized."):
            self.assertIn(problem, result.stdout[listing:first_question])
        self.assertIn("Correction (security, needed)", result.stdout)
        self.assertIn("Correction (optional)", result.stdout)
        # SSH: the corrections in the file of the role security, checked by sshd -t before SSH is reloaded.
        written = self.sshd_file().read_text()
        for line in ("PasswordAuthentication no", "KbdInteractiveAuthentication no", "PermitRootLogin no"):
            self.assertIn(f"\n{line}\n", f"\n{written}")
        self.assertEqual(oct(self.sshd_file().stat().st_mode & 0o777), "0o644")
        order = [(call["program"], call["argv"]) for call in self.calls() if call["program"] in ("sshd", "systemctl")
                 and call["argv"][:1] != ["is-active"]]
        check = order.index(("sshd", ["-t"]))
        reload = order.index(("systemctl", ["try-reload-or-restart", "ssh.service"]))
        self.assertLess(check, reload)
        self.assertEqual([argv for program, argv in order if program == "systemctl"],
                         [["try-reload-or-restart", "ssh.service"]])
        # The firewall: SSH open to all before it is turned on.
        ufw = [call["argv"] for call in self.calls("ufw") if call["argv"] != ["status"]]
        self.assertEqual(ufw, [
            ["allow", "22/tcp", "comment", "nebula-forge: public SSH until the switch to WireGuard"],
            ["default", "deny", "incoming"],
            ["default", "allow", "outgoing"],
            ["--force", "enable"],
        ])
        self.assertTrue(self.ufw()["active"])
        self.assertIn(["set-ntp", "true"], [call["argv"] for call in self.calls("timedatectl")])
        self.assertIn("Corrected.", result.stdout)

    def test_another_port_of_ssh_stops_the_installation_before_the_firewall_and_the_devices(self):
        self.env.update(FAKE_UFW_ACTIVE="", FAKE_SSHD=json.dumps({"port": ["22", "2222"]}))
        result = self.install("y\n")
        self.assertNothingChanged(result)
        self.assertIn("SSH listens on the port 22, 2222", result.stdout)
        self.assertEqual([call["argv"] for call in self.calls("ufw") if call["argv"] != ["status"]], [])
        self.assertNotIn("install", self.state())

    def test_installs_ufw_when_it_is_missing(self):
        (self.bin_dir / "ufw").unlink()
        result = self.install("y\n")
        self.assertReachedTheEndOfThisRelease(result)
        [apt] = self.calls("apt-get")
        self.assertEqual(apt["argv"][-1], "ufw")
        self.assertIn("No firewall refuses what comes in.", result.stdout)
        self.assertTrue(self.ufw()["active"])

    def test_refusing_a_correction_of_security_stops_the_installation_before_any_change(self):
        for answers, refused in (("n\n", "SSH accepts to open a session with a password."),
                                 ("y\nn\n", "SSH lets root open a session (PermitRootLogin yes)."),
                                 ("y\ny\nn\n", "No firewall refuses what comes in.")):
            with self.subTest(answers=answers):
                self.setUp()
                self.insecure()
                result = self.install(answers)
                self.assertNothingChanged(result)
                self.assertIn(f"nebula: error: the correction refused is one of security ({refused}): Nebula never "
                              "runs on a server without it; nothing was changed, and the same command asks again",
                              result.stderr)
                self.assertEqual(self.state()["preflight"]["status"], "failed")
                # Asked again by the next run, not kept as an answer.
                again = self.install("y\n" * 4)
                self.assertReachedTheEndOfThisRelease(again)

    def test_refusing_an_optional_correction_goes_on_and_is_not_asked_again(self):
        self.env["FAKE_NTP_OFF"] = "1"
        result = self.install("n\n")
        self.assertReachedTheEndOfThisRelease(result)
        self.assertIn("Left as it is.", result.stdout)
        self.assertNotIn(["set-ntp", "true"], [call["argv"] for call in self.calls("timedatectl")])
        self.assertEqual(self.state()["preflight"]["answers"], {"clock": False})

    def test_never_reloads_ssh_when_sshd_refuses_its_configuration(self):
        self.insecure()
        self.sshd_file().write_text("# from a previous correction\nPermitRootLogin no\n")
        result = self.install("y\ny\ny\ny\n", FAKE_SSHD_T_FAILS="1")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("sshd -t refuses the configuration of SSH with the correction", result.stderr)
        self.assertIn("it was put back as it was and SSH was not reloaded", result.stderr)
        self.assertEqual(self.sshd_file().read_text(), "# from a previous correction\nPermitRootLogin no\n")
        self.assertEqual([call for call in self.calls("systemctl") if call["argv"][0] != "is-active"], [])

    def test_says_when_another_file_of_sshd_keeps_the_old_value(self):
        self.env["FAKE_SSHD"] = json.dumps({"passwordauthentication": ["yes"]})
        result = self.install("y\n", FAKE_SSHD_FIRST=json.dumps({"passwordauthentication": ["yes"]}))
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("SSH still says PasswordAuthentication yes after the correction", result.stderr)

    def test_root_as_the_owner_keeps_its_login_by_key_until_the_switch(self):
        self.make_server(user="root")
        self.env["FAKE_SSHD"] = json.dumps({"permitrootlogin": ["yes"]})
        result = self.install("y\n")
        self.assertReachedTheEndOfThisRelease(result)
        self.assertIn("SSH lets root open a session with a password.", result.stdout)
        self.assertIn("\nPermitRootLogin prohibit-password\n", self.sshd_file().read_text())
        # Root by key alone is the access of the owner: nothing to correct before the switch.
        self.setUp()
        self.make_server(user="root")
        result = self.install(FAKE_SSHD=json.dumps({"permitrootlogin": ["prohibit-password"]}))
        self.assertReachedTheEndOfThisRelease(result)
        self.assertIn("Nothing to correct.", result.stdout)

    def test_takes_the_step_up_again_without_asking_what_was_answered(self):
        self.insecure()
        first = self.install("y\ny\n")  # the input ends at the third question: the Forge stops there
        self.assertEqual(first.returncode, 1)
        self.assertIn("the input ended before an answer", first.stderr)
        self.assertEqual(self.state()["preflight"]["answers"], {"password": True, "root-login": True})
        self.assertFalse(self.sshd_file().exists())
        second = self.install("y\nn\n")
        self.assertReachedTheEndOfThisRelease(second)
        self.assertNotIn("with a password. Correct it", second.stdout)
        self.assertNotIn("root open a session (PermitRootLogin yes). Correct it", second.stdout)
        self.assertEqual(second.stdout.count("Correct it?"), 2)
        self.assertIn("No firewall refuses what comes in. Correct it", second.stdout)
        self.assertIn("The clock of the server is not synchronized. Correct it", second.stdout)
        self.assertIn("PasswordAuthentication no", self.sshd_file().read_text())
        # A step done is not run again.
        third = self.install()
        self.assertIn("Done already.", third.stdout)
        self.assertNotIn("Correct it", third.stdout)


class Steps(InstallTest):
    def test_each_step_is_explained_in_one_sentence_before_it_runs(self):
        from nebula_forge import install

        install.check_steps(install.STEPS)
        # Each step shows its heading before it asks: with no answer, the steps up to the first question show theirs.
        result = self.install(NEBULA_FORGE_LAST_STEP="rebuild")
        # The steps up to rebuild run, as in a release that would end there.
        for number, step in enumerate(install.STEPS[:2], 1):
            heading = f"== Step {number} of 2: {step.TITLE} ==\n{step.EXPLANATION}\n"
            self.assertIn(heading, result.stdout)
        for wrong in ("Two sentences. Here.", "No final point", "On\ntwo lines."):
            fake = type("Step", (), {"NAME": "x", "TITLE": "X", "EXPLANATION": wrong, "run": staticmethod(print)})
            with self.subTest(wrong), self.assertRaises(ValueError):
                install.check_steps([fake])

    def test_the_resume_state_holds_no_secret(self):
        """A step keeps a secret in the configuration of root alone: the state refuses it."""
        from nebula_forge import install, interact
        from nebula_forge.errors import ForgeError

        class Step:
            NAME, TITLE, EXPLANATION = "secrets", "Secrets", "Asks a secret and a fact."
            ENDS_INSTALLATION = True

            @staticmethod
            def run(ctx):
                with self.assertRaises(ForgeError):
                    ctx.save_settings(nebula_domain="example.test")
                ctx.start_installation()
                ctx.ask_setting("nebula_domain", "Domain")
                ctx.secret_setting("nebula_cloudflare_dns_token", "Token")
                ctx.confirm("ready", "Ready?")
                with self.assertRaises(TypeError):
                    ctx.remember("token", interact.Secret("a-secret-of-the-test"))

        ui = interact.Terminal(io.StringIO("example.test\ndns-token-of-the-test-xyz\ny\n"), io.StringIO())
        with self.forge_environment():
            install.run(ui, {"ssh": True}, steps=[Step])
        self.assertNotIn("dns-token-of-the-test-xyz", ui.output.getvalue())
        self.assertNotIn("dns-token-of-the-test-xyz", self.state_path.read_text())
        self.assertIn("dns-token-of-the-test-xyz", self.config_path.read_text())
        self.assertEqual(oct(self.config_path.stat().st_mode & 0o777), "0o600")
        self.assertEqual(self.state()["secrets"]["answers"], {"ready": True})
        self.assertEqual(self.state()["install"]["status"], "done")

    def test_a_step_taken_up_again_asks_nothing_already_answered(self):
        from nebula_forge import install, interact

        runs = []

        class Step:
            NAME, TITLE, EXPLANATION = "questions", "Questions", "Asks two questions."
            ENDS_INSTALLATION = True

            @staticmethod
            def run(ctx):
                runs.append(ctx.resuming)
                ctx.start_installation()
                ctx.ask("name", "Name")
                ctx.ask_setting("nebula_email", "Email")
                ctx.confirm("go", "Go?")

        first = interact.Terminal(io.StringIO("phone\nowner@example.test\n"), io.StringIO())
        with self.forge_environment(), self.assertRaises(interact.NoAnswer):
            install.run(first, {}, steps=[Step])
        second = interact.Terminal(io.StringIO("y\n"), io.StringIO())
        with self.forge_environment():
            install.run(second, {}, steps=[Step])
        self.assertEqual(runs, [False, True])
        self.assertNotIn("Name", second.output.getvalue())
        self.assertNotIn("Email", second.output.getvalue())
        self.assertIn("Go?", second.output.getvalue())


if __name__ == "__main__":
    unittest.main()
