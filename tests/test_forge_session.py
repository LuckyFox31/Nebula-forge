"""Tests of the session of sudo nebula install (#246): the assistant runs in a service of root started by
systemd-run, in a terminal of its own, goes on when the command of the owner is cut (its SSH session), and the same
command run again comes back to it, the question in progress shown again.

The Forge runs as a command on a fake server (tests/forge_support.py, make_server); a fake systemd-run starts the
service apart, with the variables of its --setenv. Each test stops the service it left.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import json
import os
import pty
import select
import signal
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import FORGE, ForgeTest  # noqa: E402

INSECURE = {"passwordauthentication": ["yes"], "permitrootlogin": ["no"]}
NOT_YET = "the rest of the installation is not part of this release of the Forge yet"
TIMEOUT = 60


class SessionTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.make_server()
        self.env["NEBULA_FORGE_LAST_STEP"] = "preflight"
        self.addCleanup(self.stop_service)

    def run_dir(self):
        return self.root / "run"

    def service_pid(self):
        path = self.run_dir() / "install.pid"
        return int(path.read_text()) if path.exists() else None

    def stop_service(self):
        pid = self.service_pid()
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def wait_for_end_of_service(self):
        deadline = time.monotonic() + TIMEOUT
        while self.service_pid() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertIsNone(self.service_pid(), "the session of the installation is still running")

    def install(self, answers="", **env):
        result = subprocess.run(
            [sys.executable, "-I", str(FORGE), "install"], capture_output=True, text=True, input=answers,
            cwd=self.root, env={**self.env, **env}, timeout=TIMEOUT,
        )
        result.output = (result.stdout + result.stderr).replace("\r\n", "\n")
        return result

    def test_tells_needrestart_to_leave_its_session_alone_before_it_starts(self):
        # Ubuntu restarts, after its automatic upgrades, the services that use an upgraded library: never this one.
        folder = self.root / "etc/needrestart/conf.d"
        folder.mkdir(parents=True)
        result = self.install(NEBULA_FORGE_SYSTEM_ROOT=str(self.root))
        self.assertEqual(result.returncode, 1, result.output)
        rule = (folder / "nebula-forge.conf").read_text()
        self.assertIn("$nrconf{override_rc}{qr(^nebula-forge-(install|update)\\.service$)} = 0;\n", rule)
        self.assertEqual((folder / "nebula-forge.conf").stat().st_mode & 0o777, 0o644)
        self.wait_for_end_of_service()

    def test_writes_nothing_for_needrestart_where_it_is_not_installed(self):
        result = self.install(NEBULA_FORGE_SYSTEM_ROOT=str(self.root))
        self.assertEqual(result.returncode, 1, result.output)
        self.assertFalse((self.root / "etc/needrestart").exists())
        self.wait_for_end_of_service()

    def test_runs_the_assistant_in_a_service_of_root_with_the_facts_of_the_ssh_session(self):
        result = self.install()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("== Step 1 of 1: Checks of the server ==", result.output)
        self.assertIn(NOT_YET, result.output)
        [service] = self.calls("systemd-run")
        options = service["argv"][:service["argv"].index("--")]
        self.assertIn("--unit=nebula-forge-install", options)
        self.assertIn("--collect", options)
        facts = [option.partition("=")[2] for option in options if option.startswith("--setenv=NEBULA_FORGE_SESSION_FACTS=")]
        self.assertEqual(json.loads(facts[0].partition("=")[2]),
                         {"ssh": True, "user": "ubuntu", "method": "publickey", "from": "198.51.100.7"})
        self.assertEqual(service["argv"][service["argv"].index("--") + 1:][-3:], [str(FORGE), "session", "install"])
        self.wait_for_end_of_service()
        self.assertFalse((self.run_dir() / "install.sock").exists())

    def test_the_socket_of_the_session_is_for_root_alone(self):
        self.env["FAKE_SSHD"] = json.dumps(INSECURE)
        result = self.install()  # leaves the assistant at its question
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual(oct(self.run_dir().stat().st_mode & 0o777), "0o700")
        self.assertEqual(oct((self.run_dir() / "install.sock").stat().st_mode & 0o777), "0o600")

    def test_the_input_ends_the_installation_goes_on_and_the_command_run_again_comes_back_to_it(self):
        self.env["FAKE_SSHD"] = json.dumps(INSECURE)
        first = self.install()
        self.assertEqual(first.returncode, 0, first.output)
        self.assertIn("SSH accepts to open a session with a password. Correct it", first.output)
        self.assertIn("the installation goes on in its session on the server; run sudo nebula install again to come "
                      "back to it", first.output)
        self.assertTrue(self.service_pid())
        second = self.install("y\n")
        self.assertEqual(second.returncode, 1, second.output)
        self.assertIn("nebula: coming back to the installation in progress.", second.output)
        # The screen as it was, then the rest.
        self.assertIn("SSH accepts to open a session with a password. Correct it", second.output)
        self.assertIn("Corrected.", second.output)
        self.assertIn(NOT_YET, second.output)
        self.assertEqual(len(self.calls("systemd-run")), 1)
        self.assertIn("PasswordAuthentication no", self.sshd_file().read_text())
        self.wait_for_end_of_service()

    def test_the_installation_goes_on_when_the_command_of_the_owner_is_killed(self):
        self.env["FAKE_SSHD"] = json.dumps(INSECURE)
        owner = subprocess.Popen([sys.executable, "-I", str(FORGE), "install"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.root, env=self.env)
        deadline = time.monotonic() + TIMEOUT
        while not (self.run_dir() / "install.sock").exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(1)
        owner.kill()  # what the cut of SSH does to the command
        owner.communicate()
        pid = self.service_pid()
        self.assertTrue(pid)
        os.kill(pid, 0)  # still running
        result = self.install("y\n")
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("coming back to the installation in progress", result.output)
        self.assertIn("Corrected.", result.output)
        self.assertEqual(len(self.calls("systemd-run")), 1)
        self.wait_for_end_of_service()

    def test_the_terminal_of_the_owner_answers_as_the_owner_types(self):
        """The command in a real terminal (a pty, as in an SSH session): raw, each key goes to the assistant."""
        self.env["FAKE_SSHD"] = json.dumps(INSECURE)
        pid, terminal = pty.fork()
        if pid == 0:
            os.chdir(self.root)
            os.execve(sys.executable, [sys.executable, "-I", str(FORGE), "install"], self.env)
        screen = b""

        def read_until(text):
            nonlocal screen
            deadline = time.monotonic() + TIMEOUT
            while text not in screen and time.monotonic() < deadline:
                ready, _, _ = select.select([terminal], [], [], 0.5)
                if ready:
                    try:
                        screen += os.read(terminal, 65536)
                    except OSError:
                        break
            self.assertIn(text, screen, screen.decode(errors="replace"))

        read_until(b"Correct it?")
        os.write(terminal, b"y\r")
        read_until(NOT_YET.encode())
        _, status = os.waitpid(pid, 0)
        os.close(terminal)
        self.assertEqual(os.waitstatus_to_exitcode(status), 1)
        self.assertIn("PasswordAuthentication no", self.sshd_file().read_text())
        self.wait_for_end_of_service()

    def test_a_secret_shown_then_cleared_is_not_shown_again(self):
        from nebula_forge import interact, session

        screen = bytearray()
        session.remember_screen(screen, b"Your key: a-private-key-shown-once\n")
        session.remember_screen(screen, interact.CLEAR_SCREEN.encode() + b"== Step 3 of 6 ==\n")
        self.assertNotIn(b"a-private-key-shown-once", screen)
        self.assertTrue(screen.startswith(interact.CLEAR_SCREEN.encode()))

    def test_a_clear_cut_between_two_reads_still_forgets_the_secret(self):
        from nebula_forge import interact, session

        clear = interact.CLEAR_SCREEN.encode()
        for cut in range(1, len(clear)):
            screen = bytearray()
            session.remember_screen(screen, b"Your key: a-private-key-shown-once\n" + clear[:cut])
            session.remember_screen(screen, clear[cut:] + b"Did phone import its tunnel?")
            self.assertEqual(bytes(screen), clear + b"Did phone import its tunnel?", cut)



class SecretTypedAhead(unittest.TestCase):
    """A token typed before the question that asks it without echo: the terminal echoed it as it came, so it is dropped
    and erased from the screen (and from what the session shows again), then the answer is typed without echo."""

    def test_what_was_typed_before_a_secret_is_dropped_and_erased(self):
        import io
        import threading

        from nebula_forge import interact

        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        typed = os.fdopen(slave, "r", closefd=True)
        self.addCleanup(typed.close)
        output = io.StringIO()
        ui = interact.Terminal(input=typed, output=output)
        os.write(master, b"token-typed-too-early")
        echoed = b""
        deadline = time.monotonic() + TIMEOUT
        while b"token-typed-too-early" not in echoed and time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                echoed += os.read(master, 4096)
        self.assertIn(b"token-typed-too-early", echoed, "the terminal echoes what comes before the question")
        answer = {}
        thread = threading.Thread(target=lambda: answer.setdefault("value", ui.secret("Cloudflare token")))
        thread.start()
        while "(hidden)" not in output.getvalue() and time.monotonic() < deadline:
            time.sleep(0.05)
        os.write(master, b"the-real-token\n")
        thread.join(TIMEOUT)
        self.assertEqual(answer["value"].reveal(), "the-real-token")
        said = output.getvalue()
        self.assertIn(interact.CLEAR_SCREEN, said)
        self.assertLess(said.index(interact.CLEAR_SCREEN), said.index("(hidden)"))
        self.assertIn("What was typed before this question was discarded", said)
        time.sleep(0.2)
        after = b""
        while select.select([master], [], [], 0.1)[0]:
            after += os.read(master, 4096)
        self.assertNotIn(b"the-real-token", after, "the answer is typed without echo")

    def test_a_secret_with_nothing_typed_ahead_is_asked_as_before(self):
        import io
        import threading

        from nebula_forge import interact

        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        typed = os.fdopen(slave, "r", closefd=True)
        self.addCleanup(typed.close)
        output = io.StringIO()
        ui = interact.Terminal(input=typed, output=output)
        answer = {}
        thread = threading.Thread(target=lambda: answer.setdefault("value", ui.secret("Cloudflare token")))
        thread.start()
        deadline = time.monotonic() + TIMEOUT
        while "(hidden)" not in output.getvalue() and time.monotonic() < deadline:
            time.sleep(0.05)
        os.write(master, b"the-real-token\n")
        thread.join(TIMEOUT)
        self.assertEqual(answer["value"].reveal(), "the-real-token")
        self.assertNotIn(interact.CLEAR_SCREEN, output.getvalue())


if __name__ == "__main__":
    unittest.main()
