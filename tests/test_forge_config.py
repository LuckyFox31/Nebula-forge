"""Tests of the configuration of the installation (forge/nebula_forge/config.py): one file of the server, readable by
root alone, written whole by the Forge alone, with the date of its last change (ADR 0038, #244).

The module is the seam the commands of the Forge write through (install, configure, Recovery Kit): it is tested as
they use it, in a temporary folder where the user of the test counts as root (tests/forge_support.py).

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import json
import os
import pathlib
import re
import stat
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(__file__))

import forge_support  # noqa: E402
from forge_support import ROOT, SETTINGS, ForgeTest  # noqa: E402
from nebula_forge import config  # noqa: E402
from nebula_forge.errors import ConfigError  # noqa: E402

VARIABLE = re.compile(r"\bnebula_[a-z0-9_]+")
KEY = re.compile(r"^([a-z0-9_]+):(?:\s|$)", re.MULTILINE)
REGISTERED = re.compile(r"^\s*register:\s*([a-z0-9_]+)\s*$", re.MULTILINE)
# Settings of the Forge alone, which no role reads: the public IP, for the configuration of the Devices (devices.py)
# and the Checkup (doctor.py), since the Devices get their configuration from the Forge (#247).
FORGE_ONLY = {"nebula_public_ip"}


def variables_of_the_roles():
    """The nebula_* variables the roles and playbooks/site.yml read, but the defaults of the roles themselves."""
    defaults, names, registered = set(), set(), set()
    for path in ROOT.glob("roles/*/defaults/main.yml"):
        defaults.update(KEY.findall(path.read_text()))
    for path in [*(ROOT / "roles").rglob("*"), ROOT / "playbooks/site.yml"]:
        if path.is_file() and "__pycache__" not in path.parts and path.name != "nebula":
            text = path.read_text(errors="ignore")
            names.update(VARIABLE.findall(text))
            registered.update(REGISTERED.findall(text))
    roles = {path.name for path in (ROOT / "roles").iterdir()}
    # The package of the Forge, which the filters of the role cloudflare import: not a variable.
    package = {"nebula_forge"}
    return names - defaults - roles - registered - package


class ConfigTest(ForgeTest):
    def read(self):
        with self.forge_environment():
            return config.read()

    def test_is_written_for_root_alone_with_the_date_of_its_change(self):
        written = self.write_config()
        self.assertEqual(stat.S_IMODE(self.config_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.config_path.parent.stat().st_mode), 0o700)
        self.assertRegex(written.changed_at, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        document = json.loads(self.config_path.read_text())
        self.assertEqual(document["forge_schema"], 1)
        self.assertEqual(document["forge_changed_at"], written.changed_at)
        self.assertEqual(self.read().settings, SETTINGS)

    def test_holds_the_settings_under_the_names_the_roles_read(self):
        """playbooks/site.yml loads the file as it is: every key but those of the Forge is a variable of the roles."""
        self.write_config()
        keys = set(json.loads(self.config_path.read_text())) - {"forge_schema", "forge_changed_at"}
        self.assertEqual(keys, set(SETTINGS))
        self.assertTrue(keys <= variables_of_the_roles() | FORGE_ONLY)

    def test_writing_the_same_settings_changes_nothing(self):
        with unittest.mock.patch.object(config, "now", return_value="2026-11-28T10:00:00Z"):
            self.write_config()
        before = self.config_path.stat()
        with unittest.mock.patch.object(config, "now", return_value="2026-11-28T11:00:00Z"):
            again = self.write_config()
        self.assertEqual(again.changed_at, "2026-11-28T10:00:00Z")
        self.assertEqual(self.config_path.stat().st_ino, before.st_ino)

    def test_a_changed_setting_moves_the_date(self):
        with unittest.mock.patch.object(config, "now", return_value="2026-11-28T10:00:00Z"):
            self.write_config()
        with unittest.mock.patch.object(config, "now", return_value="2026-11-28T11:00:00Z"):
            self.write_config(nebula_timezone="Europe/Madrid")
        self.assertEqual(self.read().changed_at, "2026-11-28T11:00:00Z")
        self.assertEqual(self.read().settings["nebula_timezone"], "Europe/Madrid")

    def refused(self, says, **changes):
        self.write_config()
        before = self.config_path.read_bytes()
        with self.assertRaises(ConfigError) as refusal:
            self.write_config(**changes)
        self.assertIn(says, str(refusal.exception))
        self.assertEqual(self.config_path.read_bytes(), before)

    def test_never_keeps_the_administrator_token_of_cloudflare(self):
        self.refused("is never written on the server", nebula_cloudflare_admin_token="admin-token-0123456789")

    def test_never_keeps_a_password_but_its_digest(self):
        self.refused("nebula_observatory_password_digest", nebula_observatory_password="a password of the test")
        self.refused("nebula_code_server_password_digest", nebula_code_server_password="a password of the test")

    def test_never_keeps_the_private_key_of_a_device(self):
        device = {**SETTINGS["nebula_devices"][0], "wireguard_private_key": "cHJpdmF0ZQ=="}
        self.refused("its private key is refused, the server never keeps it", nebula_devices=[device])

    def test_refuses_what_is_not_a_setting_of_nebula(self):
        self.refused("vault_ntfy_topic is not a setting of Nebula", vault_ntfy_topic="x")
        self.refused("nebula_wireguard_port must be a whole number", nebula_wireguard_port="443")
        self.refused("nebula_wireguard_port must be a whole number", nebula_wireguard_port=True)
        self.refused("unknown keys color", nebula_devices=[{**SETTINGS["nebula_devices"][0], "color": "blue"}])

    def test_an_interrupted_write_keeps_the_previous_file_whole(self):
        self.write_config()
        before = self.config_path.read_bytes()
        with unittest.mock.patch("os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.write_config(nebula_timezone="Europe/Madrid")
        self.assertEqual(self.config_path.read_bytes(), before)
        self.assertEqual([path.name for path in self.config_path.parent.iterdir()], ["config.json"])

    def test_refuses_a_file_other_users_may_read(self):
        self.write_config()
        self.config_path.parent.chmod(0o755)
        with self.assertRaisesRegex(ConfigError, "may be read by other users than root"):
            self.read()

    def test_refuses_a_file_root_does_not_own(self):
        self.write_config()
        with unittest.mock.patch.dict(os.environ, {**self.env, "NEBULA_FORGE_ROOT_UID": str(os.geteuid() + 1)}):
            with self.assertRaisesRegex(ConfigError, "is not owned by root"):
                config.read()

    def test_refuses_a_file_of_a_newer_forge(self):
        self.write_config()
        document = json.loads(self.config_path.read_text())
        self.config_path.write_text(json.dumps({**document, "forge_schema": 2}))
        with self.assertRaisesRegex(ConfigError, r"written by a newer Forge \(format 2\)"):
            self.read()

    def test_knows_every_setting_the_roles_read(self):
        """Each variable of an installation the roles read is a setting, or one the server never keeps."""
        self.assertEqual(sorted(variables_of_the_roles() - set(config.SETTINGS) - set(config.NEVER_KEPT)), [])
        self.assertEqual(sorted(set(config.SETTINGS) - variables_of_the_roles() - FORGE_ONLY), [])
        self.assertEqual(FORGE_ONLY & variables_of_the_roles(), set())

    def test_marks_the_secrets(self):
        secrets = {name for name, setting in config.SETTINGS.items() if setting.secret}
        self.assertEqual(secrets, set(forge_support.SECRETS))
        self.assertEqual(sorted(self.write_config().secrets()), sorted(forge_support.SECRETS.values()))


if __name__ == "__main__":
    unittest.main()
