"""Tests of the hand-over of the commands of the base from the CLI nebula to the Forge (ADR 0038, #244): one command
for the owner, nebula, which runs the Forge of the installed release for install, update, configure, export and
doctor, before it reads nebula.conf (a fresh server has none).

The CLI runs as a command, with NEBULA_FORGE_ENTRY naming a fake Forge that notes how it was run, then the real one.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import unittest
from unittest import mock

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

    def test_the_forge_exports_the_recovery_kit_of_an_installed_server_alone(self):
        result = self.nebula("export", NEBULA_FORGE_ENTRY=str(FORGE), NEBULA_FORGE_ROOT_UID=str(os.geteuid()))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("nebula: error: Nebula is not installed on this server, or its installation is in progress",
                      result.stderr)
        self.assertNotIn("not part of this release", result.stderr)

    def test_looks_for_the_forge_in_the_release_the_forge_installs(self):
        from nebula_forge import paths

        entry = f"{paths.FORGE_DIR}/release/{FORGE.relative_to(ROOT).as_posix()}"
        self.assertIn(f'FORGE_ENTRY = "{entry}"', CLI.read_text())


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


class TestVariablesAsRoot(unittest.TestCase):
    """The variables of the tests (NEBULA_FORGE_*, NEBULA_VERSION_FILE) are ignored when the process is really root:
    sudo -E, an env_keep or root in SSH never moves what the Forge reads, downloads or trusts. The decision is the
    effective uid (release.really_root), replaced here in the process alone: no variable makes a root process honour
    them."""

    VARIABLES = {
        "NEBULA_FORGE_CONFIG": "/tmp/elsewhere/config.json",
        "NEBULA_FORGE_STATE": "/tmp/elsewhere/state.json",
        "NEBULA_FORGE_DIR": "/tmp/elsewhere/forge",
        "NEBULA_FORGE_RELEASE_DIR": "/tmp/elsewhere/release",
        "NEBULA_FORGE_PYTHON": "/tmp/elsewhere/python",
        "NEBULA_FORGE_RUN_DIR": "/tmp/elsewhere/run",
        "NEBULA_FORGE_STATUS": "/tmp/elsewhere/status.json",
        "NEBULA_FORGE_SYSTEM_ROOT": "/tmp/elsewhere",
        "NEBULA_FORGE_ROOT_UID": "4242",
        "NEBULA_FORGE_GH": "/tmp/elsewhere/gh",
        "NEBULA_FORGE_GITHUB_API": "http://127.0.0.1:1",
        "NEBULA_FORGE_CLOUDFLARE_API": "http://127.0.0.1:1",
        "NEBULA_FORGE_LAST_STEP": "preflight",
        "NEBULA_FORGE_FOREGROUND": "1",
        "NEBULA_VERSION_FILE": "/tmp/elsewhere/version",
        "NEBULA_FORGE_ENTRY": "/tmp/elsewhere/nebula-forge",
    }

    def setUp(self):
        from nebula_forge import cloudflare, paths, release

        self.paths, self.release, self.cloudflare = paths, release, cloudflare
        patcher = mock.patch.dict(os.environ, self.VARIABLES)
        patcher.start()
        self.addCleanup(patcher.stop)

    def as_root(self, really):
        return mock.patch.object(self.release, "really_root", return_value=really)

    def test_the_package_ignores_them_when_really_root(self):
        with self.as_root(True):
            self.assertEqual(str(self.paths.config_file()), self.paths.CONFIG_FILE)
            self.assertEqual(str(self.paths.state_file()), self.paths.STATE_FILE)
            self.assertEqual(str(self.paths.release_dir()), f"{self.paths.FORGE_DIR}/release")
            self.assertEqual(self.paths.system_python(), self.paths.SYSTEM_PYTHON)
            self.assertEqual(str(self.paths.version_file()), self.paths.VERSION_FILE)
            self.assertEqual(str(self.paths.system_path("/etc/ssh")), "/etc/ssh")
            self.assertEqual(self.paths.root_uid(), 0)
            self.assertEqual(self.cloudflare.api_base(), self.cloudflare.API)
            self.assertIsNone(self.paths.test_variable("NEBULA_FORGE_FOREGROUND"))
            self.assertIsNone(self.paths.test_variable("NEBULA_FORGE_LAST_STEP"))

    def test_the_package_reads_them_unprivileged(self):
        with self.as_root(False):
            self.assertEqual(str(self.paths.config_file()), "/tmp/elsewhere/config.json")
            self.assertEqual(self.paths.root_uid(), 4242)
            self.assertEqual(self.cloudflare.api_base(), "http://127.0.0.1:1")

    def test_the_bootstrap_alone_ignores_them_when_really_root(self):
        bootstrap = load("nebula_bootstrap_alone", ROOT / "forge/nebula_forge/release.py")
        with mock.patch.object(bootstrap.os, "geteuid", return_value=0):
            self.assertIsNone(bootstrap.test_variable("NEBULA_FORGE_GH"))
            self.assertEqual(bootstrap.test_variable("NEBULA_FORGE_GITHUB_API", bootstrap.GITHUB_API),
                             bootstrap.GITHUB_API)
            self.assertIsNone(bootstrap.installation(), "the state and configuration of the tests were read")
        self.assertEqual(bootstrap.test_variable("NEBULA_FORGE_GH"), "/tmp/elsewhere/gh")

    def test_the_cli_hands_over_to_the_installed_forge_when_really_root(self):
        cli = load("nebula_cli_for_the_guard", CLI)
        with mock.patch.object(cli.os, "geteuid", return_value=0):
            self.assertEqual(cli.forge_entry(), cli.FORGE_ENTRY)
        with mock.patch.object(cli.os, "geteuid", return_value=1000):
            self.assertEqual(cli.forge_entry(), "/tmp/elsewhere/nebula-forge")

    def test_no_module_of_the_forge_reads_them_but_through_the_one_reader(self):
        reader = re.compile(r"(os\.environ(\.get)?|os\.getenv)\s*[\(\[]\s*[\"'](NEBULA_FORGE_|NEBULA_VERSION_FILE)")
        for path in sorted((ROOT / "forge").rglob("*.py")) + [ROOT / "forge/bin/nebula-forge"]:
            with self.subTest(path.name):
                self.assertIsNone(reader.search(path.read_text()), f"{path} reads a variable of the tests itself")
        self.assertRegex(pathlib.Path(CLI).read_text(), r"if os\.geteuid\(\) == 0:\n        return FORGE_ENTRY")


if __name__ == "__main__":
    unittest.main()
