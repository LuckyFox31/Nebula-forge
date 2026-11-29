"""Tests of the Recovery Kit (#253, ADR 0038): sudo nebula export, the final screen of nebula install, and a server
rebuilt from a kit, its backups restored.

The Forge runs as a command (tests/forge_support.py). gpg is a stand-in of the tests by default (FAKE_GPG: no
cryptography, but the same calls, status lines and refusals), and the GnuPG of the machine where it has one
(RealGnuPG below, FAKE_GPG_REAL): the kit it makes opens by hand with gpg --decrypt. The proofs that matter most: an
export, then an installation from it, which asks only what a kit cannot hold; the passphrase in no file, journal, resume
state, screen shown again by the session, argument or environment of a process; the kit outside the backups; a damaged
kit or a wrong passphrase refused, nothing changed.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from forge_support import REAL_GPG, ROOT, SETTINGS, ForgeTest  # noqa: E402

from nebula_forge import interact, recovery, session  # noqa: E402
from nebula_forge.state import State  # noqa: E402

CLEAR = interact.CLEAR_SCREEN
PHRASE = re.compile(r"\b[a-z2-9]{5}(?:-[a-z2-9]{5}){5}\b")
CONNECTION_KEY = "-----BEGIN RSA PRIVATE KEY-----\nTHEKEYOFTHEAPPOFACONNECTEDACCOUNT\n-----END RSA PRIVATE KEY-----\n"
ORGANIZATION_KEY = "-----BEGIN RSA PRIVATE KEY-----\nTHEKEYOFTHEAPPOFTHEORGANIZATION\n-----END RSA PRIVATE KEY-----\n"
LEGACY_KEY = "-----BEGIN RSA PRIVATE KEY-----\nTHEKEYOFTHEAPPINETCNEBULA\n-----END RSA PRIVATE KEY-----\n"
DOWNLOADED, NOT_DOWNLOADED = "\ny\n", "\nn\n"
# The GitHub connections as the CLI keeps them (connections.json): the organization of the Protos and a connected
# account, each with its key; one more whose key was lost (needs-key), one disconnected.
CONNECTED = {
    "organization": {"account": "protos-of-the-test", "account_id": 4242, "kind": "organization", "app_id": 123456,
                     "slug": "nebula-protos-of-the-test", "level": "full", "create_repositories": True,
                     "connected_at": "2026-11-20T10:00:00Z", "state": "active"},
    "5d1e0c9a8b7f": {"account": "another-account", "account_id": 5151, "kind": "user", "app_id": 654321,
               "slug": "nebula-another-account", "level": "contribute", "create_repositories": False,
               "connected_at": "2026-11-21T10:00:00Z", "state": "active"},
}
LOST_KEY = {"0a1b2c3d4e5f": {"account": "lost-key", "account_id": 6161, "kind": "user", "app_id": 777,
                             "slug": "nebula-lost", "level": "read", "create_repositories": False,
                             "connected_at": "2026-11-22T10:00:00Z", "state": "needs-key"}}
DISCONNECTED = {"9f8e7d6c5b4a": {"account": "gone", "account_id": 7171, "kind": "user", "app_id": 888,
                                 "slug": "nebula-gone", "level": "read", "create_repositories": False,
                                 "disconnected_at": "2026-11-23T10:00:00Z", "uninstalled": True}}
# recovery.connections_fingerprint of three keys, as observatory/test/account.test.ts computes it too.
FINGERPRINT_VECTOR = "f6eb29ee8c506b549de04ba2e09adcf178caee24b704031b0a8d1b45d0d0f66c"
DEVICES = "\nphone\n1\n\ny\nn\n"
OBSERVATORY = "nebula-observatory.service"
NURSERY = "claude-rc@nursery.service"


class RecoveryTest(ForgeTest):
    def setUp(self):
        super().setUp()
        self.env["NEBULA_FORGE_SYSTEM_ROOT"] = str(self.root)
        self.ops_home = self.fake_dir / "home/ops"
        self.ops_home.mkdir(parents=True)

    def installed_server(self, **changes):
        """A server installed by the Forge, with the keys of two GitHub connections, the organization among them."""
        configuration = self.write_config(**changes)
        with self.forge_environment():
            State().done("install")
        keys = self.root / "home/dev/.config/nebula/connection-keys"
        keys.mkdir(parents=True)
        keys.chmod(0o700)
        for name, key in (("organization", ORGANIZATION_KEY), ("5d1e0c9a8b7f", CONNECTION_KEY)):
            (keys / f"{name}.pem").write_text(key)
            (keys / f"{name}.pem").chmod(0o600)
        self.connections_path().write_text(json.dumps(
            {"connections": {**CONNECTED, **LOST_KEY}, "disconnected": DISCONNECTED, "requests": {}}))
        self.connections_path().chmod(0o600)
        return configuration

    def connections_path(self):
        return self.root / "home/dev/.config/nebula/connections.json"

    def export(self, answers=DOWNLOADED, **env):
        result = self.forge("export", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def phrase(self, output):
        [phrase] = set(PHRASE.findall(output))
        return phrase

    def kits(self):
        return sorted(self.ops_home.glob("nebula-recovery-kit-*.asc"))

    def status(self):
        return json.loads(self.status_path.read_text()) if self.status_path.exists() else {}

    def open_kit(self, path, phrase):
        with self.forge_environment():
            return recovery.read_kit(path, interact.Secret(phrase))

    def assertPhraseNowhere(self, phrase, output):
        """Shown once, before the screen is erased; in no file of the server, argument, environment or resume state."""
        self.assertEqual(output.count(phrase), 1)
        self.assertLess(output.index(phrase), output.rindex(CLEAR))
        screen = bytearray()
        session.remember_screen(screen, output.encode())
        self.assertNotIn(phrase.encode(), bytes(screen))
        for path in (*self.everything_written(), *(self.root / "home").rglob("*"), *self.fake_dir.rglob("*")):
            if path.is_file() and path != self.log:
                self.assertNotIn(phrase.encode(), path.read_bytes(), path)
        for call in self.calls():
            self.assertNotIn(phrase, json.dumps(call))
        gpg = self.calls("gpg")
        self.assertTrue(gpg)
        for call in gpg:
            self.assertIn("--passphrase-fd", call["argv"])
            self.assertFalse(call.get("phrase_elsewhere"), call)


class Export(RecoveryTest):
    def test_holds_the_whole_configuration_and_the_keys_of_the_github_apps(self):
        configuration = self.installed_server()
        result = self.export(NOT_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        [kit] = self.kits()
        self.assertEqual(kit.stat().st_mode & 0o777, 0o600)
        self.assertTrue(kit.read_text().startswith("-----BEGIN PGP MESSAGE-----"))
        self.assertRegex(kit.name, r"^nebula-recovery-kit-example\.test-\d{4}-\d{2}-\d{2}\.asc$")
        document = self.open_kit(kit, self.phrase(result.stdout))
        self.assertEqual(document["settings"], configuration.settings)
        self.assertEqual(document["config_changed_at"], configuration.changed_at)
        self.assertEqual(document["connection_keys"], {"organization": ORGANIZATION_KEY, "5d1e0c9a8b7f": CONNECTION_KEY})
        # With the entry of each of its keys, that the CLI knows them without a backup: not those without a key.
        self.assertEqual(document["connections"], CONNECTED)
        # The key of the organization in the configuration: no copy of it from /etc/nebula.
        self.assertEqual(document["settings"]["nebula_github_app_private_key"], SETTINGS["nebula_github_app_private_key"])
        self.assertNotIn("github_app_key", document)
        # Encrypted: no secret of the configuration in the clear.
        for secret in (*[value for value in SETTINGS.values() if isinstance(value, str) and len(value) > 12],
                       "THEKEYOFTHEAPP"):
            self.assertNotIn(secret, kit.read_text())
        self.assertIn(f"scp ops@10.8.0.1:{kit.name} .", result.stdout)
        self.assertIn(f"gpg --decrypt {kit.name}", result.stdout)

    def test_holds_the_key_of_the_organization_kept_outside_the_configuration(self):
        """A server whose configuration no longer holds the key, which stays in /etc/nebula/github-app.pem."""
        self.installed_server(nebula_github_org=None, nebula_github_app_id=None, nebula_github_app_private_key=None)
        self.write("etc/nebula/github-app.pem", LEGACY_KEY, 0o640)
        result = self.export(NOT_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        document = self.open_kit(self.kits()[0], self.phrase(result.stdout))
        self.assertEqual(document["github_app_key"], LEGACY_KEY)

    def test_the_passphrase_is_shown_once_and_kept_nowhere(self):
        self.installed_server()
        result = self.export(NOT_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        self.assertPhraseNowhere(self.phrase(result.stdout), result.stdout)

    def test_removed_from_the_server_once_downloaded_and_noted_for_the_observatory(self):
        configuration = self.installed_server()
        result = self.export(DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual(self.kits(), [])
        status = self.status()
        self.assertEqual(status["recovery_kit"]["config_changed_at"], configuration.changed_at)
        self.assertEqual(status["config_changed_at"], configuration.changed_at)
        self.assertRegex(status["recovery_kit"]["exported_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        # The fingerprint of the connections it holds, which the Observatory compares with the server: no key.
        self.assertEqual(status["recovery_kit"]["connections_fingerprint"],
                         recovery.connections_fingerprint({"organization": "", "5d1e0c9a8b7f": ""}, CONNECTED))
        self.assertNotIn("PRIVATE KEY", self.status_path.read_text())
        self.assertNotIn("protos-of-the-test", self.status_path.read_text())
        self.assertEqual(self.status_path.stat().st_mode & 0o777, 0o644)
        self.assertNotIn(self.phrase(result.stdout), self.status_path.read_text())

    def test_a_kit_not_downloaded_stays_for_ops_and_is_not_noted(self):
        self.installed_server()
        result = self.export(NOT_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual(len(self.kits()), 1)
        self.assertNotIn("recovery_kit", self.status())
        # Made again: a new passphrase, the old kit replaced.
        again = self.export(DOWNLOADED)
        self.assertNotEqual(self.phrase(again.stdout), self.phrase(result.stdout))
        self.assertEqual(self.kits(), [])
        self.assertIn("recovery_kit", self.status())

    def test_a_change_of_the_configuration_makes_the_kit_stale(self):
        self.installed_server()
        self.export(DOWNLOADED)
        self.assertEqual(self.status()["config_changed_at"], self.status()["recovery_kit"]["config_changed_at"])
        changed = self.forge("configure", "password", "observatory", input="n\na-new-password-of-the-owner\n"
                             "a-new-password-of-the-owner\n", NEBULA_FORGE_RELEASE_DIR=str(ROOT))
        self.assertEqual(changed.returncode, 0, changed.stdout + changed.stderr)
        self.assertGreater(self.status()["config_changed_at"], self.status()["recovery_kit"]["config_changed_at"])

    def test_the_fingerprint_of_the_connections_is_the_one_of_the_observatory(self):
        entries = {"organization": {"app_id": 101}, "5d1e0c": {"app_id": "202"}}
        keys = {"organization": "", "5d1e0c": "", "nokey-entry-missing": ""}
        self.assertEqual(recovery.connections_fingerprint(keys, entries), FINGERPRINT_VECTOR)
        changed = dict(entries, **{"5d1e0c": {"app_id": 203}})
        self.assertNotEqual(recovery.connections_fingerprint(keys, changed), FINGERPRINT_VECTOR)

    def test_an_unreadable_list_of_connections_makes_no_kit(self):
        self.installed_server()
        self.connections_path().write_text("{")
        result = self.export(NOT_DOWNLOADED)
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("connections.json, cannot be read", result.stderr)
        self.assertEqual(self.kits(), [])

    def test_refused_on_a_server_not_installed_or_whose_installation_runs(self):
        result = self.export()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("Nebula is not installed on this server, or its installation is in progress", result.stderr)
        self.write_config()
        with self.forge_environment():
            State().begin("install")
        result = self.export()
        self.assertEqual(result.returncode, 1, result.output)
        self.assertEqual(self.kits(), [])
        self.assertEqual(self.calls("gpg"), [])

    def test_runs_as_root_alone(self):
        self.installed_server()
        result = self.export(NEBULA_FORGE_ROOT_UID=str(os.geteuid() + 1))
        self.assertEqual(result.returncode, 1, result.output)
        self.assertIn("nebula export changes the base of the server: it runs as root alone", result.stderr)


class NotInTheBackups(unittest.TestCase):
    """The Recovery Kit holds the password of the backups: none of its places is a path of the backups."""

    def test_no_place_of_the_kit_is_backed_up(self):
        variables = {}
        for defaults in ROOT.glob("roles/*/defaults/main.yml"):
            for line in defaults.read_text().splitlines():
                found = re.match(r"^([a-z_]+): \"?([^\"#]+?)\"?\s*$", line)
                if found:
                    variables[found.group(1)] = found.group(2)

        def resolve(text):
            for _ in range(5):
                text = re.sub(r"\{\{ ?([a-z_]+) ?\}\}", lambda match: variables.get(match.group(1), match.group(0)), text)
            return text

        text = (ROOT / "roles/backup/defaults/main.yml").read_text()
        listed = re.search(r"^backup_paths:\n((?:  - .+\n)+)", text, re.MULTILINE).group(1)
        backed_up = [pathlib.PurePosixPath(resolve(line.strip()[2:].strip('"'))) for line in listed.splitlines()]
        self.assertTrue(all(path.is_absolute() for path in backed_up), backed_up)
        from nebula_forge import paths

        places = [pathlib.PurePosixPath(place) for place in (
            "/home/ops/nebula-recovery-kit-example.test-2026-11-28.asc",  # where it waits to be downloaded
            paths.CONFIG_FILE, str(pathlib.PurePosixPath(paths.CONFIG_FILE).parent / "recovery-files.json"),
            paths.STATE_FILE,
        )]
        for place in places:
            for path in backed_up:
                with self.subTest(place=str(place), path=str(path)):
                    self.assertFalse(place == path or path in place.parents)


class RebuildTest(RecoveryTest):
    """An export, then an installation from it on a new server."""

    def setUp(self):
        super().setUp()
        configuration = self.installed_server()
        self.exported = self.export(NOT_DOWNLOADED)
        self.assertEqual(self.exported.returncode, 0, self.exported.output)
        self.kit_data = self.kits()[0].read_bytes()
        self.kit_name = self.kits()[0].name
        self.phrase_given = self.phrase(self.exported.stdout)
        self.previous = dict(configuration.settings)
        # A new server: nothing of the previous one but the kit, copied by the owner into the home of his user.
        super().setUp()
        self.make_server()
        self.env.update(NEBULA_FORGE_FOREGROUND="1")
        self.kit = self.fake_dir / "home/ubuntu" / self.kit_name
        self.kit.write_bytes(self.kit_data)

    def install(self, answers, **env):
        result = self.forge("install", input=answers, **env)
        result.output = result.stdout + result.stderr
        return result

    def settings(self):
        document = json.loads(self.config_path.read_text())
        return {name: value for name, value in document.items() if not name.startswith("forge_")}


class Rebuild(RebuildTest):
    def test_takes_the_configuration_back_but_what_belonged_to_the_previous_server(self):
        result = self.install(f"y\n\n{self.phrase_given.upper().replace('-', ' ')}\n", NEBULA_FORGE_LAST_STEP="rebuild")
        self.assertIn("the rest of the installation is not part of this release", result.stderr)
        self.assertEqual(self.state()["rebuild"]["status"], "done", result.output)
        expected = {name: value for name, value in self.previous.items()
                    if name not in recovery.OF_THE_PREVIOUS_SERVER}
        self.assertEqual(self.settings(), expected)
        for name in ("nebula_public_ip", "nebula_initial_user", "nebula_devices", "nebula_wireguard_server_private_key"):
            self.assertNotIn(name, self.settings())
        # The keys of the GitHub connections wait for the base of the server, root alone.
        staged = self.config_path.parent / "recovery-files.json"
        self.assertEqual(staged.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(staged.read_text())["connection_keys"]["organization"], ORGANIZATION_KEY)
        self.assertIn("The configuration of example.test is taken back from the Recovery Kit", result.stdout)
        self.assertNotIn(self.phrase_given, json.dumps(self.state()))
        for call in self.calls():
            self.assertNotIn(self.phrase_given, json.dumps(call))

    def test_then_asks_the_devices_again_with_new_keys(self):
        result = self.install(f"y\n\n{self.phrase_given}\n" + DEVICES, NEBULA_FORGE_LAST_STEP="devices")
        self.assertEqual(self.state()["devices"]["status"], "done", result.output)
        self.assertIn("Name each of your Devices", result.stdout)
        [device] = self.settings()["nebula_devices"]
        self.assertEqual(device["name"], "phone")
        self.assertNotEqual(device["wireguard_public_key"], self.previous["nebula_devices"][0]["wireguard_public_key"])
        self.assertNotEqual(self.settings()["nebula_wireguard_server_private_key"],
                            self.previous["nebula_wireguard_server_private_key"])
        # What the kit held stays: the tunnel, the limited tokens, the digests of the passwords, the backups.
        for name in ("nebula_cloudflare_tunnel_secret", "nebula_cloudflare_dns_token", "nebula_observatory_password_digest",
                     "nebula_backup_password", "nebula_ntfy_topic"):
            self.assertEqual(self.settings()[name], self.previous[name])

    def test_a_wrong_passphrase_changes_nothing(self):
        result = self.install("y\n\nwrong-phrase\nwrong-again\nstill-wrong\nn\n", NEBULA_FORGE_LAST_STEP="rebuild")
        self.assertEqual(result.stdout.count("the passphrase does not open this Recovery Kit"), 3, result.output)
        self.assertFalse(self.config_path.exists())
        self.assertFalse((self.config_path.parent / "recovery-files.json").exists())
        self.assertIs(self.state()["rebuild"]["answers"]["has_kit"], False)
        self.assertEqual(self.kit.read_bytes(), self.kit_data)

    def test_a_damaged_kit_or_another_file_changes_nothing(self):
        text = self.kit_data.decode()
        body = text.split("\n\n", 1)[1]
        middle = len(text) - len(body) + len(body) // 2
        damaged = text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1:]
        cut = text[:len(text) // 2]
        for name, content in (("damaged", damaged), ("cut", cut), ("another file", "not a kit at all\n")):
            with self.subTest(name):
                self.kit.write_text(content)
                result = self.install(f"y\n\n{self.phrase_given}\nn\n", NEBULA_FORGE_LAST_STEP="rebuild")
                self.assertIn("The Recovery Kit does not open: this file is not a Recovery Kit that opens", result.stdout,
                              result.output)
                self.assertFalse(self.config_path.exists())
                self.assertFalse((self.config_path.parent / "recovery-files.json").exists())
                self.state_path.unlink()

    def test_without_a_kit_everything_is_asked(self):
        result = self.install("n\n", NEBULA_FORGE_LAST_STEP="rebuild")
        self.assertIn("A new installation: every setting is asked", result.stdout)
        self.assertFalse(self.config_path.exists())
        self.assertIs(self.state()["rebuild"]["answers"]["has_kit"], False)


class RebuildToTheEnd(RebuildTest):
    """From the kit to the final screen: the steps devices, cloudflare and ssh-switch done as their own tests prove
    them, the end asks no password, alert nor bucket again, restores the backups, and puts the keys back."""

    def test_asks_nothing_the_kit_holds_restores_the_backups_and_puts_the_keys_back(self):
        taken = self.install(f"y\n\n{self.phrase_given}\n", NEBULA_FORGE_LAST_STEP="rebuild")
        self.assertEqual(self.state()["rebuild"]["status"], "done", taken.output)
        settings = self.settings()
        # What the steps devices, cloudflare and ssh-switch write on the new server.
        settings.update(nebula_public_ip="198.51.100.7", nebula_initial_user="ubuntu",
                        nebula_ops_ssh_keys=["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINewServerKey owner@laptop"],
                        nebula_devices=SETTINGS["nebula_devices"],
                        nebula_wireguard_server_private_key=SETTINGS["nebula_wireguard_server_private_key"])
        state = self.state()
        self.make_checked_server()
        self.config_path.write_text(json.dumps({"forge_schema": 1, "forge_changed_at": "2026-11-28T10:00:00Z",
                                                **settings}))
        self.config_path.chmod(0o600)
        self.state_path.write_text(json.dumps({"forge_state": 1, "steps": {
            **state, **{step: {"status": "done"} for step in ("devices", "cloudflare", "ssh-switch")}}}))
        for unit in (OBSERVATORY, NURSERY):
            self.answer(f"systemctl --user is-active --quiet {unit}", "")
        self.answer("systemctl start nebula-health-ping.service", "")
        for command in ("stop claude-rc@*", "enable --now claude-rc@shop"):
            self.answer(f"systemctl --user {command}", "")
        marker = self.root / "var/lib/nebula/first-light-created"
        (self.root / "home/dev/protos/shop").mkdir(parents=True)
        self.ops_home.mkdir(parents=True, exist_ok=True)
        result = self.install("\n\n" + DOWNLOADED, FAKE_FIRST_LIGHT_MARKER=str(marker), FAKE_RESTIC="exists",
                              FAKE_BACKUP_STATE="awaiting-restore")
        self.assertEqual(result.returncode, 0, result.output)
        self.assertEqual(self.state()["install"]["status"], "done")
        # Nothing the kit holds is asked again; Claude is logged in again.
        for question in ("Generate the password", "Set up the alerts", "Set up the backups"):
            self.assertNotIn(question, result.stdout)
        self.assertEqual([call["argv"] for call in self.calls("claude") if call["argv"][:2] == ["auth", "login"]],
                         [["auth", "login", "--claudeai"]])
        # The backups of the previous server restored, the sessions started again, the roles of Claude applied again.
        backup = [call["argv"] for call in self.calls("nebula-backup")]
        self.assertIn(["restore", "latest"], backup)
        self.assertIn("a1b2c3d4   2026-11-27 03:00:05 UTC   from old-server", result.stdout)
        units = [call["argv"] for call in self.calls("systemctl")]
        self.assertIn(["--user", "stop", "claude-rc@*"], units)
        self.assertIn(["--user", "enable", "--now", "claude-rc@shop"], units)
        tags = [call["argv"][call["argv"].index("--tags") + 1] for call in self.calls("playbook") if "--tags" in call["argv"]]
        # After the login of Claude, the two roles that waited for it; after the restoration, those it changed.
        self.assertEqual(tags, ["claude,first_light", "claude,nebula_cli"])
        self.assertEqual(self.state()["finish"]["answers"]["backups_previous_server"], "restored")
        # The keys of the GitHub Apps back, for dev alone, and no longer waiting in the configuration folder.
        keys = self.root / "home/dev/.config/nebula/connection-keys"
        self.assertEqual((keys / "organization.pem").read_text(), ORGANIZATION_KEY)
        self.assertEqual((keys / "organization.pem").stat().st_mode & 0o777, 0o600)
        self.assertEqual(keys.stat().st_mode & 0o777, 0o700)
        self.assertFalse((self.config_path.parent / "recovery-files.json").exists())
        # The final screen: no password generated, the passphrase of a new kit, the list to tick.
        self.assertNotIn("Password of the Observatory", result.stdout)
        self.assertIn("are those of the previous server: the Recovery Kit held their digests alone", result.stdout)
        self.assertIn("[ ] Turn the second factor on", result.stdout)
        self.assertIn("[ ] In the panel of your host, a firewall", result.stdout)
        phrase = self.phrase(result.stdout[result.stdout.index("Nebula is installed."):])
        self.assertNotEqual(phrase, self.phrase_given)
        self.assertLess(result.stdout.index(phrase), result.stdout.rindex(CLEAR))
        self.assertNotIn(phrase, result.stdout[result.stdout.rindex(CLEAR):])
        self.assertEqual(self.status()["recovery_kit"]["config_changed_at"], self.status()["config_changed_at"])


class ConnectionsFromTheKit(RecoveryTest):
    """A server rebuilt from a kit, without a backup restored: the organization of the Protos is known to the CLI again,
    its key and its entry back, without connecting it again; what the server already has is never replaced."""

    def kit_document(self):
        self.installed_server()
        result = self.export(NOT_DOWNLOADED)
        self.assertEqual(result.returncode, 0, result.output)
        document = self.open_kit(self.kits()[0], self.phrase(result.stdout))
        # A new server: nothing of the configuration of dev yet.
        shutil.rmtree(self.root / "home/dev/.config")
        return document

    def place(self, document):
        with self.forge_environment():
            recovery.stage_keys(document)
            output = io.StringIO()
            placed = recovery.place_staged(interact.Terminal(input=io.StringIO(""), output=output))
        return placed, output.getvalue()

    def cli_connections(self):
        path = ROOT / "roles/nebula_cli/files/nebula"
        loader = importlib.machinery.SourceFileLoader("nebula_cli_for_the_kit", str(path))
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader("nebula_cli_for_the_kit", loader))
        loader.exec_module(cli)
        config = {"connections_file": self.connections_path(),
                  "connection_keys_dir": self.root / "home/dev/.config/nebula/connection-keys",
                  "github_org": "", "github_app_id": "", "github_app_key": None}
        return cli, config

    def test_the_cli_knows_the_organization_again_without_a_backup(self):
        placed, said = self.place(self.kit_document())
        self.assertIn("/home/dev/.config/nebula/connections.json", placed)
        self.assertIn("are back in place", said)
        path = self.connections_path()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(json.loads(path.read_text()), {"connections": CONNECTED, "disconnected": {}, "requests": {}})
        cli, config = self.cli_connections()
        organization = cli.find_connection("organization", config)
        self.assertEqual((organization.account, organization.app_id, organization.managed),
                         ("protos-of-the-test", "123456", True))
        self.assertEqual(organization.key, config["connection_keys_dir"] / "organization.pem")
        self.assertEqual(organization.key.read_text(), ORGANIZATION_KEY)
        self.assertEqual(cli.find_connection("5d1e0c9a8b7f", config).account, "another-account")
        self.assertFalse((self.config_path.parent / "recovery-files.json").exists())

    def test_what_the_server_has_is_kept_as_it_is(self):
        document = self.kit_document()
        path = self.connections_path()
        path.parent.mkdir(parents=True)
        known = {"connections": {"organization": {**CONNECTED["organization"], "app_id": 999}},
                 "disconnected": {"5d1e0c9a8b7f": DISCONNECTED["9f8e7d6c5b4a"]}, "requests": {}}
        path.write_text(json.dumps(known))
        self.place(document)
        self.assertEqual(json.loads(path.read_text()), known)
        # A file that cannot be read is left alone, the keys put back all the same.
        path.write_text("{")
        (self.root / "home/dev/.config/nebula/connection-keys/organization.pem").unlink()
        placed, _ = self.place(document)
        self.assertEqual(path.read_text(), "{")
        self.assertIn("/home/dev/.config/nebula/connection-keys/organization.pem", placed)

    def test_a_kit_whose_connections_are_not_those_of_its_keys_is_refused(self):
        document = self.kit_document()
        document["connections"]["someone-else"] = {"app_id": 1}
        with self.assertRaisesRegex(recovery.KitRefused, "not those of its keys"):
            recovery.check_document(document)


class FirstLightRemovedBefore(RebuildTest):
    def test_offers_to_remove_first_light_again(self):
        from nebula_forge import interact as ui_module, restore

        folder = self.root / "home/dev/protos/first-light"
        folder.mkdir(parents=True)
        listing = {"/var/lib/nebula": ["/var/lib/nebula/first-light-created"], "/home/dev/protos": ["/home/dev/protos/shop"]}
        self.env.update(NEBULA_FORGE_SYSTEM_ROOT=str(self.root), FAKE_BACKUP_LS=json.dumps(listing))
        self.write_config()
        import io

        output = io.StringIO()
        with self.forge_environment():
            ui = ui_module.Terminal(io.StringIO("y\n"), output)
            restore.offer_first_light_removal(ui, "latest")
        self.assertIn("You had removed First Light", output.getvalue())
        self.assertEqual([call["argv"] for call in self.calls("nebula")], [["proto", "delete", "first-light"]])

    def test_keeps_first_light_when_the_snapshot_cannot_tell(self):
        from nebula_forge import interact as ui_module, restore
        import io

        (self.root / "home/dev/protos/first-light").mkdir(parents=True)
        self.env.update(NEBULA_FORGE_SYSTEM_ROOT=str(self.root))
        with self.forge_environment():
            restore.offer_first_light_removal(ui_module.Terminal(io.StringIO(""), io.StringIO()), "latest")
        self.assertEqual(self.calls("nebula"), [])


@unittest.skipUnless(REAL_GPG, "GnuPG is not installed on this machine")
class RealGnuPG(RecoveryTest):
    """The same kit, made by the real GnuPG: it opens by hand, and GnuPG itself refuses what it must."""

    def setUp(self):
        super().setUp()
        self.env["FAKE_GPG_REAL"] = REAL_GPG
        self.configuration = self.installed_server()
        self.result = self.export(NOT_DOWNLOADED)
        self.assertEqual(self.result.returncode, 0, self.result.output)
        self.kit = self.kits()[0]
        self.passphrase = self.phrase(self.result.stdout)

    def by_hand(self, data, phrase):
        """gpg --decrypt, as the owner runs it on another computer (the passphrase on a pipe instead of a prompt)."""
        home = self.root / "gnupg-of-the-owner"
        home.mkdir(mode=0o700, exist_ok=True)
        reading, writing = os.pipe()
        os.write(writing, phrase.encode() + b"\n")
        os.close(writing)
        try:
            return subprocess.run([REAL_GPG, "--homedir", str(home), "--batch", "--pinentry-mode", "loopback",
                                   "--passphrase-fd", str(reading), "--decrypt"], input=data, capture_output=True,
                                  pass_fds=(reading,))
        finally:
            os.close(reading)

    def test_opens_by_hand_with_gpg_decrypt(self):
        opened = self.by_hand(self.kit.read_bytes(), self.passphrase)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        document = json.loads(opened.stdout)
        self.assertEqual(document["settings"], self.configuration.settings)
        # Symmetric, AES-256 (cipher 9), the passphrase stretched by the iterated and salted S2K (3) of SHA-512 (10).
        packets = subprocess.run([REAL_GPG, "--homedir", str(self.root / "gnupg-of-the-owner"), "--batch",
                                  "--list-packets", "--pinentry-mode", "loopback", "--passphrase", self.passphrase],
                                 input=self.kit.read_bytes(), capture_output=True).stdout.decode()
        self.assertRegex(packets, r":symkey enc packet: version 4, cipher 9, (aead 0, )?s2k 3, hash 10")
        self.assertPhraseNowhere(self.passphrase, self.result.stdout)

    def test_refuses_a_wrong_passphrase_a_damaged_kit_and_a_message_not_encrypted(self):
        with self.assertRaisesRegex(recovery.KitRefused, "the passphrase does not open"):
            self.open_kit(self.kit, "abcde-fghjk-mnpqr-stuvw-xyz23-45678")
        text = self.kit.read_text()
        body_start = text.index("\n\n") + 2
        middle = body_start + (len(text) - body_start) // 2
        damaged = self.root / "damaged.asc"
        damaged.write_text(text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1:])
        with self.assertRaisesRegex(recovery.KitRefused, "not a Recovery Kit that opens"):
            self.open_kit(damaged, self.passphrase)
        stored = self.root / "stored.asc"
        stored.write_bytes(subprocess.run([REAL_GPG, "--homedir", str(self.root), "--batch", "--store", "--armor",
                                           "--output", "-"], input=json.dumps({"nebula_recovery_kit": 1}).encode(),
                                          capture_output=True).stdout)
        with self.assertRaisesRegex(recovery.KitRefused, "not a Recovery Kit that opens"):
            self.open_kit(stored, self.passphrase)


if __name__ == "__main__":
    unittest.main()
