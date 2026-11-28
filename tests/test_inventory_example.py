"""Tests of inventory.example/: every setting of an installation is there, and documented.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).parent.parent
EXAMPLE = ROOT / "inventory.example/group_vars/nebula"
SOURCES = ("roles", "playbooks", "scripts")
VARIABLE = re.compile(r"\bnebula_[a-z0-9_]+")
VAULT_VARIABLE = re.compile(r"\bvault_[a-z0-9_]+")
KEY = re.compile(r"^(?:# )?([a-z0-9_]+):(?:\s|$)", re.MULTILINE)
SET_KEY = re.compile(r"^([a-z0-9_]+):(?:\s|$)")
REGISTERED = re.compile(r"^\s*register:\s*([a-z0-9_]+)\s*$", re.MULTILINE)
# Banners such as "# --- Server ---" head a section: they document no key.
SECTION_BANNER = "# ---"


def role_defaults():
    """Variables that roles define themselves, such as nebula_cli_binary: not installation settings."""
    names = set()
    for path in ROOT.glob("roles/*/defaults/main.yml"):
        names.update(KEY.findall(path.read_text()))
    return names


def used_variables():
    names, registered = set(), set()
    for source in SOURCES:
        for path in (ROOT / source).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                text = path.read_text(errors="ignore")
                names.update(VARIABLE.findall(text))
                registered.update(REGISTERED.findall(text))
    # Role names, such as nebula_cli, show up in paths: they are no variables. The results a task
    # registers, prefixed with the name of its role, are no settings either.
    roles = {path.name for path in (ROOT / "roles").iterdir()}
    # The package of the Forge, forge/nebula_forge, shows up in paths too.
    packages = {path.name for path in (ROOT / "forge").iterdir()} if (ROOT / "forge").is_dir() else set()
    return names - role_defaults() - roles - packages - registered


def keys(path):
    """Keys set in an inventory file, with the optional ones left commented out (# nebula_x: ...)."""
    return set(KEY.findall(path.read_text()))


def undocumented(path):
    """Keys of an inventory file not preceded by a comment line (blank lines aside)."""
    lines = path.read_text().splitlines()
    missing = []
    for index, line in enumerate(lines):
        match = SET_KEY.match(line)
        if not match:
            continue
        previous = index - 1
        while previous >= 0 and not lines[previous].strip():
            previous -= 1
        if previous < 0 or not lines[previous].startswith("#") or lines[previous].startswith(SECTION_BANNER):
            missing.append(match.group(1))
    return missing


class InventoryExampleTest(unittest.TestCase):
    def test_every_variable_used_by_the_roles_is_in_the_example(self):
        documented = keys(EXAMPLE / "main.yml") | keys(EXAMPLE / "cloudflare.yml")
        self.assertEqual(sorted(used_variables() - documented), [])

    def test_the_example_holds_no_variable_unknown_to_the_roles(self):
        example = keys(EXAMPLE / "main.yml") | keys(EXAMPLE / "cloudflare.yml")
        self.assertEqual(sorted(example - used_variables()), [])

    def test_every_setting_of_main_yml_is_commented(self):
        self.assertEqual(undocumented(EXAMPLE / "main.yml"), [])

    def test_every_secret_of_vault_yml_is_commented(self):
        self.assertEqual(undocumented(EXAMPLE / "vault.yml"), [])

    def test_main_yml_and_vault_yml_reference_the_same_secrets(self):
        referenced = set(VAULT_VARIABLE.findall((EXAMPLE / "main.yml").read_text()))
        self.assertEqual(sorted(referenced ^ keys(EXAMPLE / "vault.yml")), [])


if __name__ == "__main__":
    unittest.main()
