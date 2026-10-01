"""Tests of the nebula CLI (roles/nebula_cli/files/nebula), called as a command in a temporary folder.

GitHub (gh) and systemd (systemctl) are replaced by fake executables put first in the PATH: they
log their arguments and act like the real ones just enough for the CLI.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

CLI = pathlib.Path(__file__).parent.parent / "roles/nebula_cli/files/nebula"
ORG = "my-protos"

# gh: "repo view" finds the repositories listed in FAKE_GH_REPOS; "repo clone" creates the folder,
# like a clone of an empty repository; "repo create" fails when FAKE_GH_CREATE_FAILS is set.
FAKE_GH = """\
#!/bin/sh
echo "gh $*" >> "$FAKE_LOG"
case "$1 $2" in
  "repo view")
    for repo in $FAKE_GH_REPOS; do
      [ "$3" = "$repo" ] && exit 0
    done
    echo "GraphQL: Could not resolve to a Repository with the name '$3'." >&2
    exit 1 ;;
  "repo create")
    if [ -n "$FAKE_GH_CREATE_FAILS" ]; then
      echo "HTTP 403: Resource not accessible by personal access token" >&2
      exit 1
    fi
    echo "https://github.com/$3" ;;
  "repo clone")
    mkdir -p "$4/.git" ;;
esac
"""

# systemctl: the sessions listed in FAKE_ACTIVE are active, the others inactive.
FAKE_SYSTEMCTL = """\
#!/bin/sh
echo "systemctl $*" >> "$FAKE_LOG"
if [ "$2" = "is-active" ]; then
  for session in $FAKE_ACTIVE; do
    [ "$3" = "claude-rc@$session.service" ] && echo active && exit 0
  done
  echo inactive
  exit 3
fi
"""


class NebulaCliTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.home = self.root / "home"
        self.protos = self.home / "protos"
        self.protos.mkdir(parents=True)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        for name, script in (("gh", FAKE_GH), ("systemctl", FAKE_SYSTEMCTL)):
            (bin_dir / name).write_text(script)
            (bin_dir / name).chmod(0o755)
        self.log = self.root / "calls.log"
        self.log.touch()
        config = self.root / "nebula.conf"
        config.write_text(f"[nebula]\nprotos_dir = {self.protos}\ngithub_org = {ORG}\n")
        self.env = {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.home),
            "NEBULA_CONFIG": str(config),
            "FAKE_LOG": str(self.log),
        }

    def nebula(self, *args, **env):
        return subprocess.run(
            [sys.executable, CLI, *args],
            capture_output=True, text=True, cwd=self.root, env={**self.env, **env},
        )

    def calls(self):
        return self.log.read_text().splitlines()

    def claude_config(self):
        return json.loads((self.home / ".claude.json").read_text())

    def add_proto(self, name, override=None):
        folder = self.protos / name
        (folder / ".git").mkdir(parents=True)
        if override is not None:
            (folder / "compose.override.yml").write_text(textwrap.dedent(override))
        return folder

    # --- proto create: names ------------------------------------------------

    def assert_refused(self, name, message):
        before = sorted(self.home.rglob("*"))
        # After "--", even "-demo" reaches the validation of names rather than the options.
        result = self.nebula("proto", "create", "--", name)
        self.assertEqual(result.returncode, 1)
        self.assertIn(message, result.stderr)
        self.assertNotIn("repo create", "\n".join(self.calls()))
        self.assertNotIn("enable", "\n".join(self.calls()))
        self.assertEqual(sorted(self.home.rglob("*")), before)

    def test_accepts_lowercase_letters_digits_and_dashes(self):
        for name in ("demo", "my-app2", "a", "3d", "x" * 63):
            with self.subTest(name=name):
                result = self.nebula("proto", "create", name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((self.protos / name).is_dir())

    def test_refuses_invalid_names(self):
        for name in ("Demo", "my_app", "my.app", "-demo", "demo-", "my app", "é", "x" * 64, "../evil"):
            with self.subTest(name=name):
                self.assert_refused(name, "lowercase letters, digits and dashes")

    def test_refuses_an_empty_name(self):
        self.assert_refused("", "lowercase letters, digits and dashes")

    def test_refuses_reserved_names(self):
        for name in ("code", "nebula", "dash", "vpn", "admin", "nursery"):
            with self.subTest(name=name):
                self.assert_refused(name, "reserved")

    def test_refuses_the_name_of_an_existing_proto(self):
        self.add_proto("demo")
        self.assert_refused("demo", "already exists")

    def test_refuses_the_name_of_an_existing_repository_of_the_organization(self):
        result = self.nebula("proto", "create", "demo", FAKE_GH_REPOS=f"{ORG}/demo")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"{ORG}/demo already exists", result.stderr)
        self.assertNotIn("repo create", "\n".join(self.calls()))
        self.assertFalse((self.protos / "demo").exists())

    def test_refuses_the_subdomain_of_an_existing_preview(self):
        self.add_proto("shop", override="""\
            # Generated by nebula
            services:
              api:
                labels:
                  - traefik.http.routers.shop-api.rule=Host(`shop-api.example.com`)
            """)
        self.assert_refused("shop-api", "Preview")

    def test_refuses_without_a_name(self):
        result = self.nebula("proto", "create")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    # --- proto create: success ----------------------------------------------

    def test_creates_the_repository_clones_it_trusts_it_and_starts_its_session(self):
        result = self.nebula("proto", "create", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)

        calls = self.calls()
        self.assertIn(f"gh repo create {ORG}/demo --private", calls)
        self.assertIn(f"gh repo clone {ORG}/demo {self.protos / 'demo'}", calls)
        self.assertIn("systemctl --user enable --now claude-rc@demo.service", calls)
        self.assertTrue((self.protos / "demo" / ".git").is_dir())

        # The key is the real path of the folder, symbolic links resolved (ADR 0012).
        real_path = os.path.realpath(self.protos / "demo")
        self.assertTrue(self.claude_config()["projects"][real_path]["hasTrustDialogAccepted"])
        self.assertIn("demo", result.stdout)

    def test_trusts_the_folder_before_starting_its_session(self):
        # Without the trust, Remote Control stops at once: "Workspace not trusted".
        self.nebula("proto", "create", "demo")
        calls = self.calls()
        self.assertLess(
            calls.index(f"gh repo clone {ORG}/demo {self.protos / 'demo'}"),
            calls.index("systemctl --user enable --now claude-rc@demo.service"),
        )

    def test_keeps_what_claude_wrote_in_its_global_configuration(self):
        config = self.home / ".claude.json"
        config.write_text(json.dumps({
            "oauthAccount": {"emailAddress": "you@example.com"},
            "remoteDialogSeen": True,
            "projects": {"/elsewhere": {"hasTrustDialogAccepted": True, "history": ["x"]}},
        }))
        config.chmod(0o600)
        self.assertEqual(self.nebula("proto", "create", "demo").returncode, 0)

        saved = self.claude_config()
        self.assertEqual(saved["oauthAccount"], {"emailAddress": "you@example.com"})
        self.assertTrue(saved["remoteDialogSeen"])
        self.assertEqual(saved["projects"]["/elsewhere"], {"hasTrustDialogAccepted": True, "history": ["x"]})
        self.assertTrue(saved["projects"][os.path.realpath(self.protos / "demo")]["hasTrustDialogAccepted"])
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)

    def test_stops_with_a_clear_message_when_github_refuses_the_repository(self):
        result = self.nebula("proto", "create", "demo", FAKE_GH_CREATE_FAILS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not create the repository {ORG}/demo", result.stderr)
        self.assertIn("Resource not accessible", result.stderr)
        self.assertFalse((self.protos / "demo").exists())
        self.assertNotIn("enable", "\n".join(self.calls()))

    # --- proto list ---------------------------------------------------------

    def test_lists_the_protos_their_previews_and_the_state_of_their_session(self):
        self.add_proto("shop", override="""\
            # Generated by nebula
            services:
              web:
                labels:
                  - traefik.http.routers.shop.rule=Host(`shop.example.com`)
              api:
                labels:
                  - "traefik.http.routers.shop-api.rule=Host(`shop-api.example.com`)"
            """)
        self.add_proto("blog")
        (self.protos / "notes.txt").write_text("not a Proto")
        (self.protos / ".cache").mkdir()

        result = self.nebula("proto", "list", FAKE_ACTIVE="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0].split(), ["PROTO", "SESSION", "PREVIEWS"])
        self.assertEqual(lines[1].split(), ["blog", "inactive", "-"])
        self.assertEqual(lines[2].split(), ["shop", "active", "shop.example.com,", "shop-api.example.com"])
        self.assertEqual(len(lines), 3)

    def test_says_so_when_there_is_no_proto(self):
        result = self.nebula("proto", "list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No Protos yet", result.stdout)

    def test_lists_a_created_proto(self):
        self.nebula("proto", "create", "demo")
        result = self.nebula("proto", "list", FAKE_ACTIVE="demo")
        self.assertEqual(result.stdout.splitlines()[1].split(), ["demo", "active", "-"])

    # --- configuration --------------------------------------------------------

    def test_fails_clearly_without_its_configuration(self):
        result = self.nebula("proto", "list", NEBULA_CONFIG=str(self.root / "missing.conf"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
