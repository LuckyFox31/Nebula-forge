"""Tests of what lets the Forge apply the roles on the server itself (ADR 0038, #244): playbooks/site.yml, the
roles it runs, and the configuration and inventory of Ansible of the Forge.

These read the files: that the roles reach changed=0 on a second run is proven on a real server (#256), and
ansible-lint checks the rest.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import configparser
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).parent.parent
SITE = ROOT / "playbooks/site.yml"
ROLES = sorted(re.findall(r"^    - role: ([a-z_]+)$", SITE.read_text(), re.MULTILINE))


def files_of_the_local_run():
    """playbooks/site.yml and every file of the roles it runs."""
    yield SITE
    for role in ROLES:
        yield from (path for path in (ROOT / "roles" / role).rglob("*") if path.is_file() and "__pycache__" not in path.parts)


class LocalRunTest(unittest.TestCase):
    def test_runs_every_role_and_wireguard(self):
        self.assertIn("wireguard", ROLES)
        self.assertLess(SITE.read_text().index("- role: wireguard"), SITE.read_text().index("- role: security"))
        self.assertEqual(len(ROLES), 19)

    def test_delegates_no_task_to_a_control_machine(self):
        for path in files_of_the_local_run():
            text = path.read_text(errors="ignore")
            for pattern in (r"\bdelegate_to:", r"\blocal_action:", r"^\s*connection:", r"\bdelegate_facts:"):
                self.assertIsNone(re.search(pattern, text, re.MULTILINE), f"{path}: {pattern}")

    def test_reads_neither_the_vault_nor_an_inventory(self):
        for path in files_of_the_local_run():
            text = path.read_text(errors="ignore")
            for pattern in (r"\bvault_[a-z]", r"\binventory_dir\b", r"\binventory_file\b", r"\bgroup_vars\b",
                            r"\bhost_vars\b", r"lookup\(['\"](ansible\.builtin\.)?(env|pipe|password)"):
                self.assertIsNone(re.search(pattern, text), f"{path}: {pattern}")

    def test_sets_no_connection_of_its_own(self):
        text = SITE.read_text()
        for name in ("ansible_host", "ansible_user", "ansible_ssh_common_args", "ansible_connection"):
            self.assertNotIn(name, text)

    def test_reads_the_configuration_of_the_server_without_printing_it(self):
        text = SITE.read_text()
        self.assertIn('file: "{{ forge_config_file }}"', text)
        task = text[text.index("- name: Read the configuration of the installation"):]
        task = task[:task.index("\n\n")]
        self.assertIn("no_log: true", task)
        self.assertIn("tags: always", task)

    def test_the_mac_proofs_of_wireguard_are_gone(self):
        security = ROOT / "roles/security"
        self.assertFalse((security / "tasks/through-wireguard.yml").exists())
        self.assertNotIn("security_ops_probe", (security / "defaults/main.yml").read_text())
        self.assertIn("ssh-on-wireguard.yml", (security / "tasks/main.yml").read_text())
        self.assertIn("ssh-on-wireguard.yml", (security / "tasks/wireguard-only.yml").read_text())


class AnsibleOfTheForgeTest(unittest.TestCase):
    def setUp(self):
        self.settings = configparser.ConfigParser()
        self.settings.read(ROOT / "forge/ansible.cfg")

    def test_writes_no_module_and_no_journal(self):
        self.assertEqual(self.settings.get("connection", "pipelining"), "true")
        self.assertEqual(self.settings.get("defaults", "no_target_syslog"), "true")
        for name in ("log_path", "vault_password_file", "keep_remote_files", "inventory"):
            self.assertFalse(self.settings.has_option("defaults", name), name)

    def test_finds_the_roles_of_its_release(self):
        self.assertEqual((ROOT / "forge" / self.settings.get("defaults", "roles_path")).resolve(), ROOT / "roles")

    def test_has_the_host_server_in_a_local_connection(self):
        inventory = (ROOT / "forge/inventory.yml").read_text()
        self.assertRegex(inventory, r"(?m)^nebula:\n  hosts:\n    server:\n      ansible_connection: local\n")
        self.assertNotRegex(inventory, r"\bnebula_[a-z]")


if __name__ == "__main__":
    unittest.main()
