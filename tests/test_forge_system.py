"""Tests of the launcher of the programs of the Forge (forge/nebula_forge/system.py) and of its one reader of sshd -T
(forge/nebula_forge/sshd.py): every step and the Checkup run their programs through the same run(), in the C locale,
given up after a delay; the conditions of the installation, the switch of SSH and the Checkup read sshd -T alike.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "forge"))

from nebula_forge import doctor, sshd, system  # noqa: E402
from nebula_forge.errors import ForgeError  # noqa: E402


class Run(unittest.TestCase):
    def test_a_program_that_hangs_is_given_up(self):
        started = time.monotonic()
        result = system.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)
        self.assertLess(time.monotonic() - started, 10)
        self.assertTrue(result.timed_out)
        self.assertEqual(result.returncode, system.TIMED_OUT)
        self.assertIn("no answer in 0.5 seconds", result.said())
        with self.assertRaisesRegex(ForgeError, "Waiting failed: .*no answer in 0.5 seconds"):
            system.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5, check=True, what="Waiting")

    def test_a_delay_by_default_for_the_programs_that_ask_nothing(self):
        self.assertEqual(system.run.__defaults__[-1], system.DEFAULT_TIMEOUT)
        self.assertGreater(system.DEFAULT_TIMEOUT, doctor.PROGRAM_TIMEOUT)

    def test_runs_in_the_c_locale_the_environment_given_on_top(self):
        script = "import os; print(os.environ.get('LC_ALL'), os.environ.get('NEBULA_TEST'))"
        self.assertEqual(system.run([sys.executable, "-c", script]).stdout, "C None\n")
        self.assertEqual(system.run([sys.executable, "-c", script], env={"NEBULA_TEST": "1"}).stdout, "C 1\n")

    def test_a_missing_program_answers_127(self):
        result = system.run(["nebula-forge-no-such-program"])
        self.assertEqual((result.returncode, result.timed_out), (127, False))

    def test_the_checkup_runs_its_programs_through_it(self):
        calls = []
        real = system.run

        def noted(argv, **options):
            calls.append(options)
            return real([sys.executable, "-c", "print('read')"], **options)

        argv = doctor.READ_ONLY_COMMANDS[0]
        with mock.patch.object(doctor.shutil, "which", return_value=sys.executable), \
                mock.patch.object(system, "run", side_effect=noted):
            answer = doctor.System().run(*argv)
        self.assertEqual(calls, [{"timeout": doctor.PROGRAM_TIMEOUT}])
        self.assertEqual(answer, (0, "read\n", ""))


class EffectiveConfiguration(unittest.TestCase):
    def test_one_reader_of_sshd_t_for_every_use(self):
        text = "Port 22\nport 2222\nlistenaddress 10.8.0.1:22\nlistenaddress [::1]:22\npermitrootlogin no \n\n"
        self.assertEqual(sshd.parse_effective(text), {
            "port": ["22", "2222"], "listenaddress": ["10.8.0.1:22", "[::1]:22"], "permitrootlogin": ["no"]})


class PrivilegeSeparationFolder(unittest.TestCase):
    def test_sshd_is_asked_with_its_folder_made_when_ssh_service_is_stopped(self):
        import pathlib
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            (pathlib.Path(root) / "run").mkdir()
            seen = []

            def fake(argv, **_):
                seen.append((argv, (pathlib.Path(root) / "run/sshd").is_dir()))
                return system.Result(0, "", "")

            with mock.patch.dict(os.environ, {"NEBULA_FORGE_SYSTEM_ROOT": root}), mock.patch.object(system, "run", fake):
                sshd.run("-T")
                sshd.run("-t")  # there already: asked all the same
            self.assertEqual(seen, [(["sshd", "-T"], True), (["sshd", "-t"], True)])
            self.assertEqual((pathlib.Path(root) / "run/sshd").stat().st_mode & 0o777, 0o755)


if __name__ == "__main__":
    unittest.main()
