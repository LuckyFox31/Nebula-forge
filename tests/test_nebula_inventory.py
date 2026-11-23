"""Tests of scripts/nebula-inventory.py, which the installation wizard uses to read and write main.yml.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).parent.parent / "scripts/nebula-inventory.py"
EXAMPLE = pathlib.Path(__file__).parent.parent / "inventory.example/group_vars/nebula/main.yml"

MAIN = """\
---
# Domain managed by Cloudflare.
nebula_domain: example.com

nebula_email: "me@home.org"  # the only identity
nebula_devices:
  - name: mac
    wireguard_ip: 10.8.0.2
    wireguard_public_key: "REPLACE_WITH_THE_DEVICE_WIREGUARD_PUBLIC_KEY="
    ssh_public_key: "ssh-ed25519 AAAA... mac"
  - name: phone
    wireguard_ip: 10.8.0.3
    wireguard_public_key: "REPLACE_WITH_THE_DEVICE_WIREGUARD_PUBLIC_KEY="

# --- Secrets ---
nebula_github_app_private_key: "{{ vault_github_app_private_key }}"
"""


def run(*args, check=True):
    return subprocess.run([sys.executable, SCRIPT, *map(str, args)], capture_output=True, text=True, check=check)


class NebulaInventoryTest(unittest.TestCase):
    def setUp(self):
        self.path = pathlib.Path(tempfile.mkdtemp()) / "main.yml"
        self.path.write_text(MAIN)

    def get(self, key):
        return run("get", self.path, key).stdout

    def test_get_reads_a_plain_value(self):
        self.assertEqual(self.get("nebula_domain"), "example.com")

    def test_get_reads_a_quoted_value_and_ignores_the_comment(self):
        self.assertEqual(self.get("nebula_email"), "me@home.org")

    def test_get_prints_nothing_for_a_missing_key(self):
        self.assertEqual(self.get("nebula_public_ip"), "")

    def test_set_replaces_the_line_and_keeps_the_rest(self):
        run("set", self.path, "nebula_domain", "nebula.dev")
        self.assertEqual(self.get("nebula_domain"), "nebula.dev")
        self.assertEqual(self.path.read_text(), MAIN.replace("nebula_domain: example.com", 'nebula_domain: "nebula.dev"'))

    def test_set_appends_a_missing_key(self):
        run("set", self.path, "nebula_public_ip", "198.51.100.7")
        self.assertEqual(self.get("nebula_public_ip"), "198.51.100.7")
        self.assertTrue(self.path.read_text().startswith(MAIN.rstrip("\n")))

    def test_set_escapes_quotes(self):
        run("set", self.path, "nebula_initial_user", 'a"b')
        self.assertEqual(self.get("nebula_initial_user"), 'a"b')

    def test_devices_lists_names_and_ssh_keys(self):
        self.assertEqual(run("devices", self.path).stdout, "mac\tssh-ed25519 AAAA... mac\nphone\t\n")

    def test_set_device_replaces_a_field_of_that_device_only(self):
        run("set-device", self.path, "mac", "ssh_public_key", "ssh-ed25519 AAAAC3Nz me@mac")
        text = self.path.read_text()
        self.assertIn('    ssh_public_key: "ssh-ed25519 AAAAC3Nz me@mac"\n  - name: phone', text)
        self.assertEqual(text.count("ssh_public_key"), 1)

    def test_set_device_adds_a_missing_field_inside_the_device(self):
        run("set-device", self.path, "phone", "ssh_public_key", "ssh-ed25519 AAAAB phone")
        self.assertIn(
            '  - name: phone\n    wireguard_ip: 10.8.0.3\n'
            '    wireguard_public_key: "REPLACE_WITH_THE_DEVICE_WIREGUARD_PUBLIC_KEY="\n'
            '    ssh_public_key: "ssh-ed25519 AAAAB phone"\n\n# --- Secrets ---',
            self.path.read_text(),
        )

    def test_set_device_fails_for_an_unknown_device(self):
        result = run("set-device", self.path, "tablet", "ssh_public_key", "x", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.path.read_text(), MAIN)

    def test_example_values_are_placeholders(self):
        for value in ["", "example.com", "you@example.com", "203.0.113.10", "my-protos", "my-account/nebula-forge",
                      "ssh-ed25519 AAAA... mac", "REPLACE_WITH_THE_GITHUB_TOKEN",
                      "s3:https://s3.gra.io.cloud.ovh.net/my-nebula-backups"]:
            with self.subTest(value=value):
                self.assertEqual(run("placeholder", value, check=False).returncode, 0)

    def test_a_wrong_number_of_arguments_prints_the_usage(self):
        result = run("get", self.path, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Usage:", result.stderr)

    def test_real_values_are_not_placeholders(self):
        for value in ["nebula.dev", "me@home.org", "198.51.100.7", "ubuntu", "ssh-ed25519 AAAAC3Nz me@mac"]:
            with self.subTest(value=value):
                self.assertEqual(run("placeholder", value, check=False).returncode, 1)

    def test_every_identity_value_of_the_example_inventory_is_a_placeholder(self):
        for key in ["nebula_domain", "nebula_email", "nebula_public_ip", "nebula_github_org",
                    "nebula_backup_repository", "nebula_forge_repository", "nebula_config_repository"]:
            with self.subTest(key=key):
                value = run("get", EXAMPLE, key).stdout
                self.assertEqual(run("placeholder", value, check=False).returncode, 0)


if __name__ == "__main__":
    unittest.main()
