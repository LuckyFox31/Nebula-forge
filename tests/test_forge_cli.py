"""Tests of the hand-over of the commands of the base from the CLI nebula to the Forge (ADR 0038, #244): one command
for the owner, nebula, which runs the Forge of the installed release for install, update, configure, export and
doctor, before it reads nebula.conf (a fresh server has none).

The CLI runs as a command, with NEBULA_FORGE_ENTRY naming a fake Forge that notes how it was run, then the real one.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import FORGE, ROOT, ForgeTest  # noqa: E402

CLI = ROOT / "roles/nebula_cli/files/nebula"
FAKE_FORGE = """
import json, sys
print(json.dumps({"argv": sys.argv[1:], "isolated": sys.flags.isolated}))
sys.exit(7)
"""


class HandOverTest(ForgeTest):
    def nebula(self, *arguments, **env):
        return subprocess.run(
            [sys.executable, str(CLI), *arguments], capture_output=True, text=True, cwd=self.root,
            env={**self.env, "NEBULA_CONFIG": str(self.root / "missing/nebula.conf"), **env},
        )

    def test_hands_the_commands_of_the_base_to_the_forge_before_reading_its_settings(self):
        forge = self.fake("nebula-forge", FAKE_FORGE, folder=self.fake_dir)
        for command in ("install", "update", "configure", "export", "doctor"):
            result = self.nebula(command, "--from", "x.tar.gz", NEBULA_FORGE_ENTRY=str(forge))
            self.assertEqual(result.returncode, 7, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"argv": [command, "--from", "x.tar.gz"], "isolated": 1})

    def test_keeps_the_other_commands(self):
        forge = self.fake("nebula-forge", FAKE_FORGE, folder=self.fake_dir)
        result = self.nebula("proto", "list", NEBULA_FORGE_ENTRY=str(forge))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula.conf", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_says_when_the_forge_is_not_installed(self):
        missing = self.root / "opt/nebula-forge/release/forge/bin/nebula-forge"
        result = self.nebula("update", NEBULA_FORGE_ENTRY=str(missing))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, f"nebula: error: the Forge is not installed on this server: {missing} is missing\n")

    def test_the_forge_refuses_the_base_to_a_user_who_is_not_root(self):
        result = self.nebula("update", "--from", "x.tar.gz", NEBULA_FORGE_ENTRY=str(FORGE),
                             NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nebula: error: nebula update changes the base of the server: it runs as root alone.", result.stderr)

    def test_the_forge_says_clearly_a_command_this_release_does_not_hold_yet(self):
        # The bootstrap of #245 opens forge/bin/nebula-forge install: never an error of usage.
        for command in ("install", "configure", "export", "doctor"):
            with self.subTest(command=command):
                result = self.nebula(command, NEBULA_FORGE_ENTRY=str(FORGE),
                                     NEBULA_FORGE_ROOT_UID=str(os.geteuid()))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"nebula: error: nebula {command} (", result.stderr)
                self.assertIn("is not part of this release of the Forge yet: nothing was changed", result.stderr)

    def test_looks_for_the_forge_in_the_release_the_forge_installs(self):
        from nebula_forge import paths

        entry = f"{paths.FORGE_DIR}/release/{FORGE.relative_to(ROOT).as_posix()}"
        self.assertIn(f'FORGE_ENTRY = "{entry}"', CLI.read_text())


if __name__ == "__main__":
    unittest.main()
