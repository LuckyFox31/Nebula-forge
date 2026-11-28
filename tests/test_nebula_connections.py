"""Tests of nebula github connection (spec #221, ticket #225), with the fake executables and the fake API of GitHub of
test_nebula_cli.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import datetime
import html
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import unittest
import unittest.mock

# The module, never its classes by name: the loader would run its tests a second time here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_nebula_cli as cli_tests  # noqa: E402

ORG = cli_tests.ORG
OBSERVATORY = f"https://nebula.{cli_tests.DOMAIN}"
READ = {"contents": "read", "issues": "read", "metadata": "read", "pull_requests": "read"}
CONTRIBUTE = {"contents": "write", "issues": "write", "metadata": "read", "pull_requests": "write"}
FULL = {**CONTRIBUTE, "workflows": "write"}
APP = 777
CODE = "a1b2c3d4e5"
CLIENT_SECRET, WEBHOOK_SECRET = "client-secret-of-the-app", "webhook-secret-of-the-app"


class NebulaConnectionsTest(unittest.TestCase):
    nebula = cli_tests.NebulaCliTest.nebula

    def setUp(self):
        cli_tests.NebulaCliTest.setUp(self)
        self.github.accounts = {
            "acme": {"id": 41, "login": "acme", "type": "Organization"},
            "octocat": {"id": 42, "login": "octocat", "type": "User"},
            ORG: {"id": 40, "login": ORG, "type": "Organization"},
        }
        # Activity, with the column of the account, as the Observatory creates it.
        db = sqlite3.connect(self.activity)
        db.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY, at INTEGER, action TEXT, proto TEXT, service TEXT, "
                   "result TEXT, error TEXT, origin TEXT, reason TEXT, account TEXT)")
        db.commit()
        db.close()

    def activity_entries(self):
        db = sqlite3.connect(self.activity)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return [dict(row) for row in db.execute("SELECT action, account, origin, result, error FROM activity ORDER BY id")]

    def start(self, account="acme", *options, kind=None):
        kind = kind or ("user" if account == "octocat" else "organization")
        return self.nebula("github", "connection", "start", "--json", "--origin=observatory", f"--kind={kind}", *options,
                           "--", account)

    def started(self, account="acme", *options):
        result = self.start(account, *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def converted(self, account="acme", app=APP, **fields):
        """What GitHub gives for the code of a manifest: the App, its key and its secrets."""
        owner = self.github.accounts[account]
        return {"id": app, "slug": f"nebula-{account}-app", "name": f"nebula-{account}-app", "owner": dict(owner),
                "pem": cli_tests.app_key()[0], "client_secret": CLIENT_SECRET, "webhook_secret": WEBHOOK_SECRET,
                "permissions": CONTRIBUTE, **fields}

    def complete(self, number, code=CODE, *options, **env):
        return subprocess.run(
            [sys.executable, cli_tests.CLI, "github", "connection", "complete", "--json", "--origin=observatory", *options,
             "--", number],
            input=code, capture_output=True, text=True, cwd=self.root, env={**self.env, **env})

    def connect(self, account="acme", app=APP, *options):
        number = self.started(account, *options)["id"]
        self.github.codes[CODE] = self.converted(account, app)
        self.github.apps[app] = []
        result = self.complete(number)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def install(self, account="acme", app=APP, **fields):
        self.github.apps[app] = [{"id": 5000 + app, "account": dict(self.github.accounts[account]), "suspended_at": None,
                                  "permissions": CONTRIBUTE, "repository_selection": "selected", **fields}]

    def refresh(self, *ids):
        result = self.nebula("github", "connection", "refresh", "--json", "--", *ids)
        self.assertEqual(result.returncode, 0, result.stderr)
        return {entry["id"]: entry for entry in json.loads(result.stdout)["connections"]}

    def listed(self):
        result = self.nebula("github", "connection", "list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return {entry["id"]: entry for entry in json.loads(result.stdout)["connections"]}

    def keys(self):
        return sorted(path.name for path in self.connection_keys.iterdir()) if self.connection_keys.exists() else []

    def assert_no_secret(self, *texts):
        key = cli_tests.app_key()[0]
        for text in texts:
            for secret in (CODE, CLIENT_SECRET, WEBHOOK_SECRET, key, key.splitlines()[1]):
                self.assertNotIn(secret, text)

    def assert_refused(self, result, *says):
        self.assertEqual(result.returncode, 1, result.stdout)
        for text in says:
            self.assertIn(text, result.stderr)

    # --- start -----------------------------------------------------------------

    def test_starts_with_the_manifest_of_a_private_app(self):
        answer = self.started()
        self.assertEqual(answer["action"], "https://github.com/organizations/acme/settings/apps/new")
        self.assertEqual((answer["account"], answer["kind"]), ("acme", "organization"))
        manifest = answer["manifest"]
        self.assertIs(manifest["public"], False)
        self.assertEqual(manifest["default_permissions"], CONTRIBUTE)
        self.assertEqual(manifest["default_events"], [])
        self.assertIs(manifest["hook_attributes"]["active"], False)
        self.assertEqual(manifest["redirect_url"], f"{OBSERVATORY}/account/github/return")
        self.assertEqual(manifest["setup_url"], f"{OBSERVATORY}/account/github/installed")
        self.assertIs(manifest["setup_on_update"], True)
        self.assertLessEqual(len(manifest["name"]), 34)
        # Nothing connected yet, and GitHub asked anonymously.
        self.assertEqual(list(self.listed()), ["organization"])
        self.assertEqual({authorization for *_, authorization, _ in self.github.requests}, {None})

    def test_the_name_of_the_app_fits_and_is_new_at_each_start(self):
        login = "a" * 39
        self.github.accounts[login] = {"id": 50, "login": login, "type": "Organization"}
        names = {self.started(login)["manifest"]["name"] for _ in range(3)}
        self.assertEqual(len(names), 3)
        self.assertTrue(all(len(name) <= 34 for name in names))

    def test_a_personal_account_starts_from_its_own_settings(self):
        self.assertEqual(self.started("octocat")["action"], "https://github.com/settings/apps/new")

    def test_each_level_asks_for_its_permissions(self):
        for level, permissions in (("read", READ), ("contribute", CONTRIBUTE), ("full", FULL)):
            with self.subTest(level=level):
                manifest = self.started("acme", f"--level={level}")["manifest"]
                self.assertEqual(manifest["default_permissions"], permissions)
                manifest = self.started("acme", f"--level={level}", "--create-repositories")["manifest"]
                self.assertEqual(manifest["default_permissions"], {**permissions, "administration": "write"})

    def test_a_personal_account_never_asks_for_the_creation_of_repositories(self):
        self.assert_refused(self.start("octocat", "--create-repositories"), "organization")
        self.assertEqual(self.github.requests, [])

    def test_refuses_an_account_that_is_not_of_the_kind_asked(self):
        self.assert_refused(self.start("octocat", kind="organization"), "octocat is a personal account")
        self.assert_refused(self.start("acme", kind="user"), "acme is an organization")

    def test_refuses_an_account_github_does_not_know_or_a_name_that_is_none(self):
        self.assert_refused(self.start("nobody"), "no account nobody")
        for name in ("", "a/b", "../x", "-x", "a?b"):
            with self.subTest(name=name):
                self.assert_refused(self.start(name), "is not the name of an account")

    def test_an_unreachable_github_starts_nothing(self):
        self.github.down["/users/acme"] = 503
        self.assert_refused(self.start(), "HTTP 503")
        self.assertFalse(self.connections_file.exists())

    def test_refuses_the_organization_of_the_protos_whatever_its_case(self):
        self.assert_refused(self.start(ORG.upper()), "is the organization of the Protos", "connected already")

    def test_refuses_an_account_already_connected(self):
        self.connect()
        self.assert_refused(self.start("ACME"), "already connected", "nebula-acme-app/installations/new")
        self.install()
        self.refresh()
        self.assert_refused(self.start(), "already connected")

    # --- complete ----------------------------------------------------------------

    def test_connects_an_account(self):
        answer = self.connect()
        self.assertEqual({key: answer[key] for key in ("account", "account_id", "kind", "managed", "state", "level",
                                                       "create_repositories", "install_url", "permissions")},
                         {"account": "acme", "account_id": 41, "kind": "organization", "managed": False,
                          "state": "pending-install", "level": "contribute", "create_repositories": False,
                          "install_url": "https://github.com/apps/nebula-acme-app/installations/new", "permissions": None})
        self.assertEqual(answer["app"], {"id": APP, "slug": "nebula-acme-app"})
        # The key, for the platform alone.
        key = self.connection_keys / f"{answer['id']}.pem"
        self.assertEqual(key.read_text(), cli_tests.app_key()[0])
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.connection_keys.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.connections_file.stat().st_mode), 0o600)
        # Read anonymously: the App is private.
        self.assertIn(("GET", "/apps/nebula-acme-app", None, None), self.github.requests)

    def test_keeps_no_secret_but_the_key_and_prints_none(self):
        number = self.started()["id"]
        self.github.codes[CODE] = self.converted()
        result = self.complete(number)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_no_secret(result.stdout, result.stderr, self.connections_file.read_text(),
                              json.dumps(self.activity_entries()), self.log.read_text())
        for path in self.home.rglob("*"):
            if path.is_file() and path.suffix != ".db":
                for secret in (CODE, CLIENT_SECRET, WEBHOOK_SECRET):
                    self.assertNotIn(secret, path.read_text(errors="replace"))

    def test_the_code_is_never_an_argument(self):
        result = self.nebula("github", "connection", "complete", "abcdef012345", CODE)
        self.assertEqual(result.returncode, 2)

    def test_refuses_a_code_that_is_none(self):
        for code in ("", "\n", "a b", "a/../../users/acme", "x" * 2000):
            with self.subTest(code=code[:20]):
                result = self.complete(self.started()["id"], code)
                self.assert_refused(result, "no code of GitHub")
        self.assertEqual([path for method, path, *_ in self.github.requests if method == "POST"], [])

    def test_refuses_a_code_github_refuses_without_repeating_it(self):
        result = self.complete(self.started()["id"])
        self.assert_refused(result, "HTTP 404", "start again", "organizations/acme/settings/apps")
        self.assert_no_secret(result.stdout, result.stderr)
        self.assertEqual(self.keys(), [])
        self.assertEqual(list(self.listed()), ["organization"])

    def test_never_repeats_the_code_when_github_does_not_answer(self):
        number = self.started()["id"]
        self.github.down[f"/app-manifests/{CODE}/conversions"] = 503
        result = self.complete(number)
        self.assert_refused(result, "HTTP 503")
        self.assert_no_secret(result.stderr)
        number = self.started()["id"]
        config = self.root / "down.conf"
        config.write_text((self.root / "nebula.conf").read_text().replace(self.github.url, "http://127.0.0.1:9"))
        result = self.complete(number, NEBULA_CONFIG=str(config))
        self.assert_refused(result, "does not answer", "organizations/acme/settings/apps")
        self.assert_no_secret(result.stderr)

    def test_a_start_is_completed_once_within_the_hour(self):
        number = self.started()["id"]
        self.assert_refused(self.complete(number))
        self.github.codes[CODE] = self.converted()
        self.assert_refused(self.complete(number), "start again")
        number = self.started()["id"]
        state = json.loads(self.connections_file.read_text())
        late = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=61)
        state["requests"][number]["at"] = late.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.connections_file.write_text(json.dumps(state))
        self.assert_refused(self.complete(number), "start again")
        self.assert_refused(self.complete("0123456789ab"), "start again")
        self.assertEqual([path for method, path, *_ in self.github.requests if path.endswith("/conversions")],
                         [f"/app-manifests/{CODE}/conversions"])
        self.assertEqual(self.keys(), [])

    def test_refuses_a_public_app_and_says_what_to_delete(self):
        number = self.started()["id"]
        self.github.codes[CODE] = self.converted()
        self.github.public_apps.add("nebula-acme-app")
        result = self.complete(number)
        self.assert_refused(result, "is public", "delete",
                            "https://github.com/organizations/acme/settings/apps/nebula-acme-app/advanced")
        self.assertEqual(self.keys(), [])
        self.assertEqual(list(self.listed()), ["organization"])

    def test_refuses_an_app_it_cannot_tell_private(self):
        for status in (403, 429, 503):
            with self.subTest(status=status):
                number = self.started()["id"]
                self.github.codes[CODE] = self.converted()
                self.github.down["/apps/nebula-acme-app"] = status
                self.assert_refused(self.complete(number), "private", "delete", "nebula-acme-app/advanced")
                self.assertEqual(self.keys(), [])

    def test_refuses_the_app_of_another_account(self):
        other = {"id": 99, "login": "mallory", "type": "User"}
        impostor = {"id": 98, "login": "acme", "type": "Organization"}
        for owner in (other, impostor, {"login": "mallory", "type": "User"}, None):
            with self.subTest(owner=owner):
                number = self.started()["id"]
                self.github.codes[CODE] = {**self.converted(), "owner": owner}
                result = self.complete(number)
                self.assert_refused(result, "acme", "delete", "nebula-acme-app")
                self.assertEqual(self.keys(), [])
        self.assertIn("mallory", self.complete_error(other))

    def complete_error(self, owner):
        number = self.started()["id"]
        self.github.codes[CODE] = {**self.converted(), "owner": owner}
        return self.complete(number).stderr

    def test_compares_the_names_when_github_gives_no_id(self):
        number = self.started()["id"]
        self.github.codes[CODE] = {**self.converted(), "owner": {"login": "Acme", "type": "Organization"}}
        self.assertEqual(self.complete(number).returncode, 0)

    def test_refuses_an_answer_without_a_usable_app(self):
        for fields in ({"pem": "not a key"}, {"pem": None}, {"id": "x"}, {"slug": "../x"}):
            with self.subTest(fields=fields):
                number = self.started()["id"]
                self.github.codes[CODE] = self.converted(**fields)
                self.assert_refused(self.complete(number), "delete")
                self.assertEqual(self.keys(), [])

    def test_says_the_app_must_be_deleted_when_its_key_cannot_be_kept(self):
        number = self.started()["id"]
        self.github.codes[CODE] = self.converted()
        self.connection_keys.mkdir(mode=0o700)
        blocked = self.connection_keys / f"{number}.pem"
        blocked.mkdir()
        (blocked / "file").touch()
        result = self.complete(number)
        self.assert_refused(result, "nebula-acme-app exists on GitHub", "delete it",
                            "https://github.com/organizations/acme/settings/apps/nebula-acme-app/advanced")
        self.assert_no_secret(result.stderr)
        self.assertEqual(list(self.listed()), ["organization"])

    def test_two_starts_for_an_account_make_a_single_connection(self):
        number = self.started()["id"]
        # The start of another account at the same time, completed for this one meanwhile.
        state = json.loads(self.connections_file.read_text())
        state["requests"]["fedcba987654"] = dict(state["requests"][number])
        self.connections_file.write_text(json.dumps(state))
        self.github.codes[CODE] = self.converted()
        self.assertEqual(self.complete(number).returncode, 0)
        self.github.codes[CODE] = self.converted(app=APP + 1, slug="second")
        self.assert_refused(self.complete("fedcba987654"), "already connected", "second")
        self.assertEqual(self.keys(), [f"{number}.pem"])

    def test_refuses_the_organization_of_the_protos_by_its_id_once_read(self):
        self.refresh()
        # Renamed on GitHub: the settings keep its former name.
        self.github.accounts["renamed"] = {"id": 40, "login": "renamed", "type": "Organization"}
        self.assert_refused(self.start("renamed"), "renamed is the organization of the Protos")
        # Never read without an id of its account, its known one stays.
        self.github.accounts[ORG] = {"login": ORG}
        self.refresh()
        self.assert_refused(self.start("renamed"), "renamed is the organization of the Protos")

    def test_a_start_made_before_the_organization_was_read_does_not_connect_it(self):
        self.github.accounts["renamed"] = {"id": 40, "login": "renamed", "type": "Organization"}
        number = self.started("renamed")["id"]
        self.refresh()
        self.github.codes[CODE] = self.converted("renamed")
        self.assert_refused(self.complete(number), "renamed is the organization of the Protos", "delete it there")
        self.assertEqual(list(self.listed()), ["organization"])

    def test_a_new_start_replaces_the_one_before(self):
        first = self.started()["id"]
        second = self.started()["id"]
        self.assert_refused(self.complete(first), "start again")
        self.github.codes[CODE] = self.converted()
        self.assertEqual(self.complete(second).returncode, 0)

    # --- by the CLI alone, over SSH ------------------------------------------------

    def test_connects_from_a_terminal(self):
        result = self.nebula("github", "connection", "start", "--kind=organization", "acme")
        self.assertEqual(result.returncode, 0, result.stderr)
        form = result.stdout
        action = html.unescape(re.search(r'action="([^"]+)"', form).group(1))
        manifest = json.loads(html.unescape(re.search(r'name="manifest" value="([^"]+)"', form).group(1)))
        self.assertNotIn("<script", form)
        # GitHub comes back to the Device, where nothing answers: the address has the code.
        self.assertTrue(manifest["redirect_url"].startswith("http://127.0.0.1:"), manifest)
        self.assertEqual(manifest["setup_url"], f"{OBSERVATORY}/account/github/installed")
        number = next(iter(json.loads(self.connections_file.read_text())["requests"]))
        self.assertEqual(action, f"https://github.com/organizations/acme/settings/apps/new?state={number}")
        self.assertIn(f"nebula github connection complete {number}", result.stderr)
        self.github.codes[CODE] = self.converted()
        self.assert_refused(self.complete(number, f"http://127.0.0.1:8717/?code={CODE}&state=fedcba987654"), "state")
        number = self.started()["id"]
        result = subprocess.run([sys.executable, cli_tests.CLI, "github", "connection", "complete", number],
                                input=f"http://127.0.0.1:8717/?code={CODE}&state={number}\n", capture_output=True, text=True,
                                cwd=self.root, env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("https://github.com/apps/nebula-acme-app/installations/new", result.stdout)
        self.assert_no_secret(result.stdout, result.stderr)

    # --- refresh -------------------------------------------------------------------

    def test_reads_the_installation_with_the_jwt_of_the_app(self):
        number = self.connect()["id"]
        self.assertEqual(self.refresh(number)[number]["state"], "pending-install")
        self.install(permissions=READ)
        entry = self.refresh(number)[number]
        self.assertEqual((entry["state"], entry["permissions"], entry["repository_selection"], entry["error"]),
                         ("active", READ, "selected", None))
        self.assertIsNotNone(entry["read_at"])
        self.assertEqual(self.listed()[number]["state"], "active")
        self.install(suspended_at="2026-01-01T00:00:00Z")
        self.assertEqual(self.refresh(number)[number]["state"], "suspended")
        self.github.apps[APP] = []
        self.assertEqual(self.refresh(number)[number]["state"], "missing")

    def test_gives_the_addresses_of_github_where_the_access_changes(self):
        number, personal = self.connect()["id"], self.connect("octocat", APP + 1)["id"]
        settings = "https://github.com/organizations/acme/settings"
        entry = self.listed()[number]
        self.assertEqual((entry["manage_url"], entry["permissions_url"]),
                         (None, f"{settings}/apps/nebula-acme-app/permissions"))
        # GitHub gives the new name of an App, and of an account.
        self.github.accounts["acme"]["login"] = "acme-inc"
        self.install(app_slug="nebula-renamed")
        self.install("octocat", APP + 1)
        entries = self.refresh()
        settings = "https://github.com/organizations/acme-inc/settings"
        self.assertEqual((entries[number]["manage_url"], entries[number]["permissions_url"]),
                         (f"{settings}/installations/{5000 + APP}", f"{settings}/apps/nebula-renamed/permissions"))
        self.assertEqual(entries[personal]["manage_url"], f"https://github.com/settings/installations/{5001 + APP}")
        self.assertEqual((entries["organization"]["manage_url"], entries["organization"]["permissions_url"]), (None, None))
        # Nothing to manage once it is uninstalled.
        self.github.apps[APP] = []
        self.assertIsNone(self.refresh()[number]["manage_url"])

    def test_lists_the_protos_that_depend_on_each_connection(self):
        number = self.connect()["id"]
        for proto in ("shop", "blog", "api"):
            (self.protos / proto).mkdir()
        self.links_file.write_text(json.dumps({"links": {
            "shop": {"connection": number, "repository_id": 1}, "api": {"connection": number, "repository_id": 2},
            "blog": {"connection": "organization", "repository_id": 3}, "gone": {"connection": number, "repository_id": 4}}}))
        for entries in (self.listed(), self.refresh()):
            self.assertEqual((entries[number]["protos"], entries["organization"]["protos"]), (["api", "shop"], ["blog"]))

    def test_tells_an_app_open_to_every_repository(self):
        number = self.connect()["id"]
        self.install(repository_selection="all")
        self.assertEqual(self.refresh()[number]["repository_selection"], "all")

    def test_follows_the_permissions_the_owner_changes(self):
        number = self.connect()["id"]
        for permissions in (CONTRIBUTE, READ, {**FULL, "administration": "write"}):
            self.install(permissions=permissions)
            self.refresh()
            self.assertEqual(self.listed()[number]["permissions"], permissions)

    def test_a_connection_never_installed_waits_for_it_even_after_a_key_refused(self):
        number = self.connect()["id"]
        installations = self.github.apps.pop(APP)
        self.assertEqual(self.refresh()[number]["state"], "needs-key")
        self.github.apps[APP] = installations
        self.assertEqual(self.refresh()[number]["state"], "pending-install")

    def test_no_failure_of_github_is_a_loss_of_access(self):
        number = self.connect()["id"]
        self.install()
        before = self.refresh()[number]
        for status in (403, 429, 500, 502, 503, 504):
            with self.subTest(status=status):
                self.github.down["/app/installations"] = status
                self.github.down[f"/orgs/{ORG}/installation"] = status
                entries = self.refresh()
                self.assertEqual({**entries[number], "error": None}, before)
                self.assertEqual(entries["organization"]["state"], "active")
                for entry in (entries[number], entries["organization"]):
                    self.assertIn(f"HTTP {status}", entry["error"])
        self.github.down.clear()
        # An answer that tells nothing, then no answer at all.
        installations = self.github.apps[APP]
        for answer in ({}, [{**installations[0], "permissions": None}]):
            self.github.apps[APP] = answer
            self.assertEqual({**self.refresh()[number], "error": None}, before)
            self.assertIsNotNone(self.listed()[number]["error"])
        self.github.apps[APP] = installations
        config = self.root / "down.conf"
        config.write_text((self.root / "nebula.conf").read_text().replace(self.github.url, "http://127.0.0.1:9"))
        result = subprocess.run([sys.executable, cli_tests.CLI, "github", "connection", "refresh"], capture_output=True,
                                text=True, cwd=self.root, env={**self.env, "NEBULA_CONFIG": str(config)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("active (as last read: GitHub does not answer", result.stdout)

    def test_a_key_refused_for_the_clock_of_the_server_is_no_loss(self):
        number = self.connect()["id"]
        self.install()
        before = self.refresh()[number]
        installations = self.github.apps.pop(APP)
        self.github.down[f"/orgs/{ORG}/installation"] = 401
        for seconds in (600, -600):
            with self.subTest(seconds=seconds):
                self.github.clock = seconds
                entries = self.refresh()
                self.assertEqual({**entries[number], "error": None}, before)
                for entry in (entries[number], entries["organization"]):
                    self.assertIn("the clock of this server", entry["error"])
                self.assertEqual(entries["organization"]["state"], "active")
        # A clock that tells the same time: the key is refused.
        for seconds in (30, 0):
            self.github.clock = seconds
            entries = self.refresh()
            self.assertEqual((entries[number]["state"], entries["organization"]["state"]), ("needs-key", "needs-key"))
        self.github.apps[APP] = installations

    def test_the_last_state_stays_marked_until_github_is_read_again(self):
        number = self.connect()["id"]
        self.install()
        self.refresh()
        self.github.down["/app/installations"] = 503
        self.refresh()
        entry = self.listed()[number]
        self.assertEqual((entry["state"], entry["permissions"]), ("active", CONTRIBUTE))
        self.assertIn("HTTP 503", entry["error"])
        self.github.down.clear()
        self.refresh()
        self.assertIsNone(self.listed()[number]["error"])

    def test_ignores_an_installation_on_another_account(self):
        number = self.connect()["id"]
        self.install("octocat")
        self.assertEqual(self.refresh(number)[number]["state"], "pending-install")

    def test_an_outage_keeps_the_last_state_and_is_told_apart(self):
        number, other = self.connect()["id"], self.connect("octocat", APP + 1)["id"]
        self.install()
        self.install("octocat", APP + 1)
        self.refresh()
        self.github.down["/app/installations"] = 503
        for entry in (self.refresh()[number], self.refresh(number)[number]):
            self.assertEqual(entry["state"], "active")
            self.assertIn("HTTP 503", entry["error"])
        del self.github.down["/app/installations"]
        self.assertEqual(self.refresh()[other]["error"], None)

    def test_a_connection_without_its_key_needs_it(self):
        number = self.connect()["id"]
        self.install()
        self.refresh()
        key = self.connection_keys / f"{number}.pem"
        text = key.read_text()
        key.unlink()
        self.assertEqual(self.listed()[number]["state"], "needs-key")
        requests = len(self.github.requests)
        self.assertEqual(self.refresh(number)[number]["state"], "needs-key")
        self.assertEqual(len(self.github.requests), requests)
        key.write_text(text)
        self.assertEqual(self.refresh(number)[number]["state"], "active")
        # A key GitHub does not accept any more.
        del self.github.apps[APP]
        self.assertEqual(self.refresh(number)[number]["state"], "needs-key")

    def test_refuses_a_connection_it_does_not_know(self):
        self.assert_refused(self.nebula("github", "connection", "refresh", "0123456789ab"), "no connection")

    def test_refuses_connections_it_cannot_read(self):
        self.connections_file.parent.mkdir(parents=True, exist_ok=True)
        for text in ("{", "[]", '{"connections": [], "requests": {}}', '{"connections": {"../x": {}}, "requests": {}}',
                     '{"connections": {"0123456789ab": {"account": "acme"}}, "requests": {}}'):
            with self.subTest(text=text):
                self.connections_file.write_text(text)
                self.assert_refused(self.nebula("github", "connection", "list"), "cannot read the GitHub connections")
                self.assert_refused(self.start(), "cannot read the GitHub connections")
                self.assertEqual(self.connections_file.read_text(), text)

    # --- the organization of the Protos --------------------------------------------

    def test_lists_the_organization_of_the_protos_as_managed(self):
        entry = self.listed()["organization"]
        self.assertEqual((entry["account"], entry["kind"], entry["managed"], entry["state"], entry["install_url"]),
                         (ORG, "organization", True, None, None))
        self.assertEqual(self.github.requests, [])
        self.assertEqual(self.refresh()["organization"]["state"], "active")
        self.assertEqual(self.listed()["organization"]["state"], "active")
        self.github.installed = False
        self.assertEqual(self.refresh("organization")["organization"]["state"], "missing")

    def test_the_connections_print_as_text(self):
        self.connect()
        result = self.nebula("github", "connection", "list")
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in (ORG, "the organization of the Protos", "acme", "pending-install"):
            self.assertIn(text, result.stdout)

    # --- Activity --------------------------------------------------------------------

    def test_writes_the_actions_of_a_terminal_in_activity_and_never_those_of_the_observatory(self):
        self.connect()
        self.assertEqual(self.activity_entries(), [])
        self.nebula("github", "connection", "start", "--kind=user", "octocat")
        self.assertEqual(self.activity_entries()[-1], {"action": "connection-start", "account": "octocat", "origin": "cli",
                                                       "result": "succeeded", "error": None})
        self.nebula("github", "connection", "start", "--kind=organization", "acme")
        entry = self.activity_entries()[-1]
        self.assertEqual((entry["action"], entry["account"], entry["result"]), ("connection-start", "acme", "failed"))
        number = next(iter(json.loads(self.connections_file.read_text())["requests"]))
        subprocess.run([sys.executable, cli_tests.CLI, "github", "connection", "complete", number], input=CODE,
                       capture_output=True, text=True, cwd=self.root, env=self.env)
        entry = self.activity_entries()[-1]
        self.assertEqual((entry["action"], entry["account"], entry["result"]),
                         ("connection-complete", "octocat", "failed"))
        self.assert_no_secret(json.dumps(self.activity_entries()))

    # --- disconnect (#231) --------------------------------------------------------------

    def linked(self, number, *protos):
        for index, proto in enumerate(protos):
            (self.protos / proto).mkdir(exist_ok=True)
            links = json.loads(self.links_file.read_text())["links"] if self.links_file.exists() else {}
            links[proto] = {"connection": number, "repository_id": 900 + index}
            self.links_file.write_text(json.dumps({"links": links}))

    def connected(self, account="acme", app=APP):
        """A connection installed, on which a Proto depends."""
        number = self.connect(account, app)["id"]
        self.install(account, app)
        self.refresh(number)
        self.linked(number, "shop")
        return number

    def disconnect(self, number, *options, **env):
        return self.nebula("github", "connection", "disconnect", "--json", "--origin=observatory", *options, "--", number,
                           **env)

    def access(self, proto="shop"):
        access = json.loads(self.nebula("proto", "show", "--json", proto).stdout)["github_access"]
        return access["state"], access["cause"], access["account"]

    def disconnected(self):
        result = self.nebula("github", "connection", "list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return {entry["id"]: entry for entry in json.loads(result.stdout)["disconnected"]}

    def assert_nothing_erased(self, number, before):
        self.assertEqual(self.keys(), [f"{number}.pem"])
        self.assertEqual(json.loads(self.connections_file.read_text())["connections"][number], before)
        self.assertEqual(self.disconnected(), {})

    def entry(self, number):
        return json.loads(self.connections_file.read_text())["connections"][number]

    def test_disconnects_an_account_by_uninstalling_its_app(self):
        number = self.connected()
        links, (proto,) = self.links_file.read_text(), list(self.protos.iterdir())
        result = self.disconnect(number)
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertEqual({key: answer[key] for key in ("id", "account", "uninstalled", "error", "protos", "delete_url")},
                         {"id": number, "account": "acme", "uninstalled": True, "error": None, "protos": ["shop"],
                          "delete_url": "https://github.com/organizations/acme/settings/apps/nebula-acme-app/advanced"})
        deleted = [(method, path) for method, path, *_ in self.github.requests if method == "DELETE"]
        self.assertEqual(deleted, [("DELETE", f"/app/installations/{5000 + APP}")])
        self.assertEqual((self.github.apps[APP], self.keys()), ([], []))
        self.assertEqual(list(self.listed()), ["organization"])
        self.assertEqual(self.disconnected()[number]["protos"], ["shop"])
        # Neither the Proto nor its link goes.
        self.assertTrue(proto.exists())
        self.assertEqual(self.links_file.read_text(), links)
        result = self.nebula("github", "token", "shop")
        self.assert_refused(result, "acme, which is disconnected")
        self.assertEqual(self.access(), ("lost", "disconnected", "acme"))
        self.assertEqual(list(self.refresh()), ["organization"])
        self.assert_refused(self.disconnect(number), "disconnected already")

    def test_an_app_already_uninstalled_is_a_success(self):
        for case in ("not installed", "gone meanwhile", "app deleted"):
            with self.subTest(case=case):
                number = self.connected()
                if case == "not installed":
                    self.github.apps[APP] = []
                elif case == "gone meanwhile":
                    self.github.down[f"/app/installations/{5000 + APP}"] = 404
                else:
                    self.github.down["/app/installations"] = 404
                result = self.disconnect(number)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(json.loads(result.stdout)["uninstalled"])
                self.assertEqual(self.keys(), [])
                self.github.down.clear()

    def test_any_other_failure_erases_nothing(self):
        number = self.connected()
        before = self.entry(number)
        for path in ("/app/installations", f"/app/installations/{5000 + APP}"):
            for status in (401, 403, 422, 429, 500, 503):
                with self.subTest(path=path, status=status):
                    self.github.down = {path: status}
                    result = self.disconnect(number)
                    self.assertEqual(result.returncode, 10, result.stdout)
                    self.assertIn(f"HTTP {status}", result.stderr)
                    self.assertIn("stays installed on GitHub", result.stderr)
                    self.assert_nothing_erased(number, before)
        self.github.down.clear()
        config = self.root / "down.conf"
        config.write_text((self.root / "nebula.conf").read_text().replace(self.github.url, "http://127.0.0.1:9"))
        self.assertEqual(self.disconnect(number, NEBULA_CONFIG=str(config)).returncode, 10)
        for answer in ({}, [{"account": {"id": 41}}]):
            self.github.apps[APP] = answer
            self.assertEqual(self.disconnect(number).returncode, 10)
        self.assert_nothing_erased(number, before)

    def test_forgets_an_app_it_cannot_uninstall_when_asked(self):
        number = self.connected()
        self.github.down["/app/installations"] = 503
        result = self.disconnect(number, "--forget")
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertFalse(answer["uninstalled"])
        self.assertIn("HTTP 503", answer["error"])
        self.assertEqual(self.keys(), [])
        self.assertIs(self.disconnected()[number]["uninstalled"], False)

    def test_forgetting_uninstalls_the_app_when_it_can(self):
        number = self.connected()
        answer = json.loads(self.disconnect(number, "--forget").stdout)
        self.assertEqual((answer["uninstalled"], answer["error"], self.github.apps[APP]), (True, None, []))

    def test_a_connection_without_its_key_is_only_forgotten(self):
        number = self.connected()
        before = self.entry(number)
        (self.connection_keys / f"{number}.pem").unlink()
        result = self.disconnect(number)
        self.assertEqual(result.returncode, 10)
        self.assertIn("no key", result.stderr)
        self.assertEqual(self.entry(number), before)
        self.assertEqual(self.disconnect(number, "--forget").returncode, 0)

    def test_the_organization_of_the_protos_is_never_disconnected_nor_its_app_of_the_settings_reconnected(self):
        for result in (self.disconnect("organization"), self.disconnect("organization", "--forget")):
            self.assert_refused(result, "never disconnected")
        for result in (self.reconnect("organization"), self.paste("organization", cli_tests.app_key()[0])):
            self.assert_refused(result, "settings of nebula")
        self.assertEqual(self.github.requests, [])
        self.assert_refused(self.disconnect("0123456789ab"), "no connection")
        self.assert_refused(self.reconnect("0123456789ab"), "no connection")

    def test_a_start_under_way_does_not_connect_again_an_account_disconnected(self):
        number = self.connected()
        (self.connection_keys / f"{number}.pem").unlink()
        request = json.loads(self.reconnect(number).stdout)["id"]
        self.assertEqual(self.disconnect(number, "--forget").returncode, 0)
        self.github.codes[CODE] = self.converted()
        self.assert_refused(self.complete(request), "start again")

    # --- reconnect (#231) ---------------------------------------------------------------

    def reconnect(self, number, *options):
        return self.nebula("github", "connection", "reconnect", "--json", "--origin=observatory", *options, "--", number)

    def paste(self, number, key, *options):
        return subprocess.run([sys.executable, cli_tests.CLI, "github", "connection", "reconnect", "--key", "--json",
                               "--origin=observatory", *options, "--", number], input=key, capture_output=True, text=True,
                              cwd=self.root, env=self.env)

    def new_key(self, account="acme", app=APP, **fields):
        """A new key the owner made on GitHub for an App."""
        key, public = cli_tests.app_key.__wrapped__()
        self.github.app_keys[app] = {public}
        self.github.described_apps[app] = {"id": app, "slug": f"nebula-{account}-app",
                                           "owner": dict(self.github.accounts[account]), **fields}
        self.addCleanup(shutil.rmtree, public.parent)
        return key

    def shop_token(self):
        result = self.nebula("github", "token", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.github.token_requests()[-1]

    def test_after_a_restore_each_connection_is_to_connect_again_and_a_key_of_its_app_does(self):
        number, other = self.connected(), self.connect("octocat", APP + 1)["id"]
        shutil.rmtree(self.connection_keys)
        self.assertEqual({entry["state"] for entry in self.listed().values() if not entry["managed"]}, {"needs-key"})
        self.assert_refused(self.start(), "already connected", f"nebula github connection reconnect {number}")
        key = self.new_key()
        # As a phone pastes it.
        result = self.paste(number, "  " + key.replace("\n", "\r\n") + "\n\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertEqual((answer["id"], answer["state"], answer["protos"]), (number, "active", ["shop"]))
        path = self.connection_keys / f"{number}.pem"
        self.assertEqual((path.read_text(), self.keys()), (key, [f"{number}.pem"]))
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.connection_keys.stat().st_mode), 0o700)
        self.assertEqual(self.shop_token()["repository_ids"], [900])
        self.assertEqual(self.listed()[other]["state"], "needs-key")
        for text in (result.stdout, result.stderr, self.connections_file.read_text(), self.log.read_text()):
            self.assertNotIn(key.splitlines()[1], text)

    def test_an_account_disconnected_finds_its_links_again_with_the_same_app(self):
        number = self.connected()
        self.assertEqual(self.disconnect(number).returncode, 0)
        result = self.paste(number, self.new_key())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["state"], "pending-install")
        self.assertEqual(self.disconnected(), {})
        self.install()
        self.assertEqual(self.refresh(number)[number]["state"], "active")
        self.assertEqual(self.shop_token()["repository_ids"], [900])
        self.assertEqual(self.access(), ("active", None, "acme"))

    def test_a_loss_noted_goes_once_reconnected(self):
        number = self.connected()
        repository = {"id": 900, "name": "shop", "owner": dict(self.github.accounts["acme"])}
        self.github.granted[APP] = []
        self.refresh(number)
        self.assertEqual(self.access(), ("lost", "repository", "acme"))
        self.assertEqual(self.disconnect(number).returncode, 0)
        self.assertEqual(self.access(), ("lost", "disconnected", "acme"))
        self.assertEqual(self.paste(number, self.new_key()).returncode, 0)
        self.assertEqual(self.access(), ("lost", "missing", "acme"))
        self.install()
        self.github.granted[APP] = [repository]
        self.refresh(number)
        self.assertEqual(self.access(), ("active", None, "acme"))

    def test_an_account_disconnected_finds_its_links_again_with_a_new_app(self):
        for again in ("start", "reconnect"):
            with self.subTest(again=again):
                number = self.connected()
                self.assertEqual(self.disconnect(number).returncode, 0)
                result = self.start() if again == "start" else self.reconnect(number)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.github.codes[CODE] = self.converted(app=APP + 5, slug="nebula-acme-new")
                result = self.complete(json.loads(result.stdout)["id"])
                self.assertEqual(result.returncode, 0, result.stderr)
                answer = json.loads(result.stdout)
                self.assertEqual((answer["id"], answer["app"]["slug"], answer["protos"]),
                                 (number, "nebula-acme-new", ["shop"]))
                self.assertEqual((self.keys(), self.disconnected()), ([f"{number}.pem"], {}))
                self.install(app=APP + 5)
                self.assertEqual(self.refresh(number)[number]["state"], "active")
                self.assertEqual(self.shop_token()["repository_ids"], [900])
                self.assertEqual(self.disconnect(number).returncode, 0)
                # Another round, from a connection of the first App.
                self.connections_file.unlink()
                self.links_file.unlink()

    def test_a_lost_key_is_replaced_by_a_new_app_of_the_same_level(self):
        number = self.connect("acme", APP, "--level=read", "--create-repositories")["id"]
        self.install()
        self.linked(number, "shop")
        self.assert_refused(self.reconnect(number), "nothing to connect again")
        (self.connection_keys / f"{number}.pem").write_text("broken")
        start = json.loads(self.reconnect(number).stdout)
        self.assertEqual(start["manifest"]["default_permissions"], {**READ, "administration": "write"})
        start = json.loads(self.reconnect(number, "--level=contribute").stdout)
        self.assertEqual(start["manifest"]["default_permissions"], CONTRIBUTE)
        self.github.codes[CODE] = self.converted(app=APP + 1)
        result = self.complete(start["id"])
        self.assertEqual(result.returncode, 0, result.stderr)
        entries = self.listed()
        self.assertEqual(sorted(entries), sorted([number, "organization"]))
        self.assertEqual((entries[number]["state"], entries[number]["app"]["id"], entries[number]["level"]),
                         ("pending-install", APP + 1, "contribute"))
        self.install(app=APP + 1)
        self.assertEqual(self.shop_token()["repository_ids"], [900])

    def test_a_key_github_refuses_needs_a_new_one(self):
        number = self.connected()
        installations = self.github.apps.pop(APP)
        result = self.reconnect(number)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.github.apps[APP] = installations
        self.github.down["/app/installations"] = 503
        self.assert_refused(self.reconnect(number), "HTTP 503")

    def test_another_account_under_the_same_name_inherits_nothing(self):
        number = self.connected()
        self.assertEqual(self.disconnect(number).returncode, 0)
        former = self.github.accounts["acme"]
        self.github.accounts["acme"] = {"id": 666, "login": "acme", "type": "Organization"}
        self.assert_refused(self.reconnect(number), "another one", "inherits nothing")
        self.assert_refused(self.paste(number, self.new_key(owner=self.github.accounts["acme"])), "belongs to acme")
        self.assertEqual(self.keys(), [])
        answer = self.connect("acme", APP + 1)
        self.install("acme", APP + 1)
        self.assertNotEqual(answer["id"], number)
        self.assertEqual(answer["protos"], [])
        self.assert_refused(self.nebula("github", "token", "shop"), "disconnected")
        # The account itself, under its new name.
        self.github.accounts["acme-inc"] = {**former, "login": "acme-inc"}
        self.assertEqual(self.connect("acme-inc", APP + 2)["id"], number)

    def test_an_app_given_to_another_account_gives_it_no_link(self):
        number = self.connected()
        (self.connection_keys / f"{number}.pem").unlink()
        start = json.loads(self.reconnect(number).stdout)
        self.github.codes[CODE] = self.converted("octocat")
        self.assert_refused(self.complete(start["id"]), "belongs to octocat")
        before = self.entry(number)
        for fields in ({"owner": dict(self.github.accounts["octocat"])}, {"owner": {"login": "acme"}}, {"owner": None},
                       {"id": APP + 9}, {"slug": "../x"}):
            with self.subTest(fields=fields):
                result = self.paste(number, self.new_key(**fields))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual((self.keys(), self.entry(number)), ([], before))

    def test_refuses_a_key_that_is_not_of_the_app(self):
        number = self.connected()
        kept = (self.connection_keys / f"{number}.pem").read_text()
        self.new_key()
        other = cli_tests.app_key.__wrapped__()[0]
        asked = len(self.github.requests)
        encrypted = other.replace("-----\n", "-----\nProc-Type: 4,ENCRYPTED\n", 1)
        garbage = "-----BEGIN RSA PRIVATE KEY-----\nAAAA\n-----END RSA PRIVATE KEY-----\n"
        for key in ("", "ghp_token", encrypted, other[:200], other + other, garbage, "x" * 20000):
            with self.subTest(key=key[:20]):
                self.assert_refused(self.paste(number, key), "no private key")
        self.assertEqual(len(self.github.requests), asked)
        result = self.paste(number, other)
        self.assert_refused(result, "does not accept this key", "nothing was kept")
        self.assertNotIn(other.splitlines()[1], result.stdout + result.stderr)
        right = self.new_key()
        self.github.public_apps.add("nebula-acme-app")
        self.assert_refused(self.paste(number, right), "is public")
        self.github.public_apps.clear()
        for path in ("/app", "/apps/nebula-acme-app", "/app/installations"):
            self.github.down = {path: 503}
            self.assert_refused(self.paste(number, right), "HTTP 503")
        self.github.down = {}
        self.assertEqual((self.connection_keys / f"{number}.pem").read_text(), kept)
        self.assertEqual(self.keys(), [f"{number}.pem"])

    def test_a_key_is_never_an_argument(self):
        self.assertEqual(self.nebula("github", "connection", "reconnect", "--key=x", "0123456789ab").returncode, 2)
        self.assertEqual(self.nebula("github", "connection", "reconnect", "0123456789ab", "x").returncode, 2)
        self.assert_refused(self.paste("0123456789ab", "x", "--level=read"), "go with a new App")

    def test_disconnecting_and_reconnecting_from_a_terminal_is_in_activity(self):
        number = self.connected()
        self.github.down["/app/installations"] = 503
        self.assertEqual(self.nebula("github", "connection", "disconnect", number).returncode, 10)
        del self.github.down["/app/installations"]
        result = self.nebula("github", "connection", "disconnect", number)
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("Disconnected acme", "shop", "nebula-acme-app/advanced"):
            self.assertIn(text, result.stdout)
        self.assertIn("disconnected, on which depend shop", self.nebula("github", "connection", "list").stdout)
        self.assertEqual(self.nebula("github", "connection", "reconnect", number).returncode, 0)
        key = self.new_key()
        self.assertEqual(self.paste(number, key, "--origin=cli").returncode, 0)
        (self.connection_keys / f"{number}.pem").unlink()
        self.assertEqual(self.nebula("github", "connection", "disconnect", "--forget", number).returncode, 0)
        self.assertEqual(self.nebula("github", "connection", "disconnect", "organization").returncode, 1)
        entries = self.activity_entries()
        self.assertEqual([(entry["action"], entry["account"], entry["result"]) for entry in entries], [
            ("connection-disconnect", "acme", "failed"), ("connection-disconnect", "acme", "succeeded"),
            ("connection-reconnect", "acme", "succeeded"), ("connection-reconnect", "acme", "succeeded"),
            ("connection-forget", "acme", "succeeded"), ("connection-disconnect", ORG, "failed")])
        self.assertNotIn(key.splitlines()[1], json.dumps(entries))

    # --- the seam of the platform: a token of a connection -----------------------------

    def module(self):
        loader = importlib.machinery.SourceFileLoader("nebula_cli", str(cli_tests.CLI))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader("nebula_cli", loader))
        with unittest.mock.patch.object(sys, "dont_write_bytecode", True):
            loader.exec_module(module)
        with unittest.mock.patch.dict(os.environ, self.env):
            return module, module.load_config()

    def test_mints_a_token_within_the_permissions_of_the_installation(self):
        number = self.connect()["id"]
        self.install(permissions={**CONTRIBUTE, "issues": "read", "administration": "write"})
        nebula, config = self.module()
        token = nebula.connection_token(nebula.find_connection(number, config), config, nebula.PROTO_PERMISSIONS,
                                        repository_id=9)
        self.assertEqual(token["token"], "ghs_acme")
        self.assertEqual(self.github.token_requests()[-1], {"repository_ids": [9], "permissions": {
            "contents": "write", "pull_requests": "write", "issues": "read"}})

    def test_mints_no_token_without_an_active_installation(self):
        number = self.connect()["id"]
        nebula, config = self.module()
        connection = nebula.find_connection(number, config)
        for installations, says in (([], "not installed"),
                                    ([{"id": 1, "account": {"id": 41, "login": "acme"}, "permissions": CONTRIBUTE,
                                       "suspended_at": "2026-01-01T00:00:00Z"}], "suspended"),
                                    ([{"id": 1, "account": {"id": 41, "login": "acme"}, "permissions": {"metadata": "read"},
                                       "suspended_at": None}], "permission")):
            with self.subTest(says=says):
                self.github.apps[APP] = installations
                with self.assertRaisesRegex(nebula.NebulaError, says):
                    nebula.connection_token(connection, config, nebula.PROTO_PERMISSIONS, repository_id=9)
        self.assertEqual(self.github.token_requests(), [])

    def test_finds_the_organization_as_any_connection(self):
        nebula, config = self.module()
        connection = nebula.find_connection("organization", config)
        self.assertEqual((connection.account, connection.managed), (ORG, True))
        self.assertTrue(nebula.connection_token(connection, config, nebula.READ_PERMISSIONS)["token"].startswith("ghs_org"))
        with self.assertRaises(nebula.NebulaError):
            nebula.find_connection("0123456789ab", config)

    # --- the private Skills and plugins of a connected account (#230) -------------

    def remote(self, repository):
        """A repository of GitHub that holds a Skill, tdd."""
        bare = self.root / "remotes" / repository
        bare.mkdir(parents=True)
        self.commit_remote(repository, "Test first", "init", "--quiet", "--bare", "--initial-branch=main")
        return bare

    def commit_remote(self, repository, text, *init):
        bare, work = self.root / "remotes" / repository, self.root / "work"
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        if init:
            subprocess.run(["git", *init, str(bare)], check=True)
        subprocess.run([*git, "clone", "--quiet", str(bare), str(work)], check=True, capture_output=True)
        try:
            (work / "tdd").mkdir(exist_ok=True)
            (work / "tdd/SKILL.md").write_text(f"---\nname: tdd\ndescription: {text}\n---\n")
            subprocess.run([*git, "-C", str(work), "add", "."], check=True)
            subprocess.run([*git, "-C", str(work), "commit", "--quiet", "-m", text], check=True)
            subprocess.run([*git, "-C", str(work), "push", "--quiet", "origin", "HEAD:main"], check=True)
        finally:
            shutil.rmtree(work)

    def connect_with(self, *granted, account="acme", app=APP, **fields):
        self.connect(account, app)
        self.install(account, app, granted=list(granted), **fields)

    def gh_tokens(self):
        """The token of each call of gh, after its first two words."""
        path = pathlib.Path(f"{self.log}.tokens")
        return [(line.split(" ")[0], " ".join(line.split(" ")[2:4])) for line in path.read_text().splitlines()]

    def test_a_skill_of_a_granted_repository_is_read_with_a_token_of_it_alone(self):
        self.connect_with("private")
        self.remote("acme/private")
        (self.protos / "shop").mkdir(parents=True)
        for level in ("--proto", "shop"), ("--global",):
            with self.subTest(level=level):
                result = self.nebula("skill", "add", *level, "--skill=tdd", "--", "acme/private")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.commit_remote("acme/private", f"Better {level[0]}")
                listed = json.loads(self.nebula("skill", "list", "--json", "--check", *level).stdout)
                self.assertIsNone(listed["skills"][0]["latest_error"])
                result = self.nebula("skill", "update", *level, "--", "tdd")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Updated the Skill tdd", result.stdout)
                self.assertEqual(self.nebula("skill", "remove", *level, "--", "tdd").returncode, 0)
        self.assertEqual({token for token, _ in self.gh_tokens()}, {"ghs_acme_private"})
        self.assertEqual({json.dumps(body) for body in self.github.token_requests()},
                         {json.dumps({"repositories": ["private"], "permissions": {"contents": "read"}})})

    def test_the_name_of_the_account_is_read_whatever_its_case(self):
        self.connect_with("private")
        self.remote("ACME/private")
        self.assertEqual(self.nebula("skill", "inspect", "ACME/private").returncode, 0)
        self.assertEqual(self.gh_tokens()[0][0], "ghs_acme_private")

    def test_a_repository_not_granted_is_refused_with_its_reason(self):
        self.connect_with("private")
        result = self.nebula("skill", "inspect", "acme/secret")
        self.assert_refused(result, "cannot read acme/secret", "does not reach acme/secret",
                            "choose its repositories on GitHub: https://github.com/apps/nebula-acme-app/installations/new")
        result = self.nebula("skill", "inspect", "octocat/secret")
        self.assert_refused(result, "octocat is no account connected to Nebula")

    def test_a_connection_that_gives_no_token_says_why(self):
        self.connect_with("private", suspended_at="2026-01-01T00:00:00Z")
        self.assert_refused(self.nebula("skill", "inspect", "acme/private"), "suspended on GitHub")
        self.install(granted=["private"], permissions={"metadata": "read"})
        self.assert_refused(self.nebula("skill", "inspect", "acme/private"), "no permission to contents")
        (self.connection_keys / self.keys()[0]).unlink()
        self.assert_refused(self.nebula("skill", "inspect", "acme/private"), "must be reconnected")

    def test_a_check_notes_the_reason_on_the_skill(self):
        self.connect_with("private")
        self.remote("acme/private")
        self.assertEqual(self.nebula("skill", "add", "--global", "--skill=tdd", "--", "acme/private").returncode, 0)
        self.install(granted=[])
        shutil.rmtree(self.root / "remotes/acme/private")
        listed = json.loads(self.nebula("skill", "list", "--json", "--check", "--global").stdout)
        self.assertIn("does not reach acme/private", listed["skills"][0]["latest_error"])

    def test_a_skill_of_the_organization_is_read_with_a_token_of_its_repository_alone(self):
        self.github.repositories = [{"name": "skills"}]
        self.remote(f"{ORG}/skills")
        self.assertEqual(self.nebula("skill", "add", "--global", "--skill=tdd", "--", f"{ORG}/skills").returncode, 0)
        listed = json.loads(self.nebula("skill", "list", "--json", "--check", "--global").stdout)
        self.assertIsNone(listed["skills"][0]["latest_error"])
        self.assertTrue(all(token.startswith("ghs_skills_") for token, _ in self.gh_tokens()), self.gh_tokens())
        self.assertEqual({json.dumps(body) for body in self.github.token_requests()},
                         {json.dumps({"repositories": ["skills"], "permissions": {"contents": "read"}})})

    def test_public_repositories_are_read_as_before(self):
        self.connect_with()
        for repository in ("octocat/public", "acme/public", f"{ORG}/public"):
            with self.subTest(repository=repository):
                self.remote(repository)
                self.assertEqual(self.nebula("skill", "inspect", repository).returncode, 0)
                self.assertTrue(self.gh_tokens()[-1][0].startswith("ghs_org_"))
                self.assertEqual(self.github.token_requests()[-1], {"permissions": {"contents": "read"}})
        # Connections that cannot be read change nothing of them.
        (self.home / ".config/nebula/connections.json").write_text("{")
        self.assertEqual(self.nebula("skill", "inspect", "octocat/public").returncode, 0)

    CATALOG = {"acme/market": {"name": "market", "plugins": {"lint": {"description": "Lints", "version": "1"}}},
               "octocat/market": {"name": "octomarket", "plugins": {"lint": {"description": "Lints", "version": "1"}}},
               f"{ORG}/market": {"name": "orgmarket", "plugins": {}}, "acme/tools": {"name": "acme", "plugins": {}}}

    def plugin(self, *arguments, **env):
        return self.nebula("config", "plugin", *arguments, FAKE_CLAUDE_MARKETPLACES=json.dumps(self.CATALOG), **env)

    def plugin_git(self, *arguments, marketplace="acme/tools"):
        """The environment of git in claude plugin, by default that of the addition of a marketplace."""
        plugin = self.plugin(*(arguments or ("marketplace", "add", "--global", "--", marketplace)))
        self.assertEqual(plugin.returncode, 0, plugin.stderr)
        call = json.loads(self.claude_calls.read_text().splitlines()[-1])
        self.assertIsNone(call["gh_token"])
        environment = {**self.env, **call["nebula_env"], "GIT_CONFIG_COUNT": str(len(call["git_config"])),
                       "GIT_TERMINAL_PROMPT": "0"}
        for index, (key, value) in enumerate(call["git_config"]):
            environment |= {f"GIT_CONFIG_KEY_{index}": key, f"GIT_CONFIG_VALUE_{index}": value}
        return environment

    def fill(self, environment, path, host="github.com", protocol="https"):
        """What git itself gets for a repository: git credential fill."""
        return subprocess.run(["git", "credential", "fill"], capture_output=True, text=True, env=environment,
                              cwd=self.root, input=f"protocol={protocol}\nhost={host}\npath={path}\n\n")

    def assert_no_credential(self, environment, *paths, says):
        before = len(self.github.token_requests())
        for path in paths:
            with self.subTest(path=path):
                result = self.fill(environment, path)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("password=ghs", result.stdout)
                self.assertIn(says, result.stderr)
        self.assertEqual(len(self.github.token_requests()), before)

    def test_one_claude_plugin_gets_a_token_of_each_repository_of_the_account_of_its_marketplace(self):
        self.connect_with("market", "plugin")
        self.connect_with("market", "plugin", account="octocat", app=APP + 1)
        self.github.repositories = [{"name": "market"}, {"name": "tools"}]
        for marketplace, path, token, name in (("acme/market", "acme/market.git", "ghs_acme_market", "market"),
                                               ("acme/market", "ACME/plugin", "ghs_acme_plugin", "plugin"),
                                               ("octocat/market", "octocat/plugin", "ghs_octocat_plugin", "plugin"),
                                               (f"{ORG}/market", f"{ORG}/tools.git/info/lfs", "ghs_tools_1", "tools")):
            before = len(self.github.token_requests())
            environment = self.plugin_git(marketplace=marketplace)
            # No token without git asking for one.
            self.assertEqual(len(self.github.token_requests()), before)
            with self.subTest(path=path):
                result = self.fill(environment, path)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"password={token}\n", result.stdout)
                self.assertEqual(self.github.token_requests()[-1],
                                 {"repositories": [name], "permissions": {"contents": "read"}})

    def test_a_marketplace_gets_no_token_of_another_account(self):
        # Its plugins, or a submodule: the catalog is written by whoever pushes to it.
        self.connect_with("market")
        self.connect_with("secret", account="octocat", app=APP + 1)
        self.github.repositories = [{"name": "tools"}]
        self.assert_no_credential(self.plugin_git(marketplace="acme/market"), "octocat/secret", f"{ORG}/tools", "stranger/x",
                                  says="is not of acme, the account of the marketplace")
        self.assert_no_credential(self.plugin_git(marketplace=f"{ORG}/market"), "acme/market",
                                  says=f"is not of {ORG}, the account of the marketplace")
        # A public marketplace: of its own account, which is not connected.
        self.CATALOG = {**self.CATALOG, "stranger/market": {"name": "stranger", "plugins": {}}}
        self.assert_no_credential(self.plugin_git(marketplace="stranger/market"), "acme/market", f"{ORG}/tools",
                                  says="is not of stranger")

    def test_a_plugin_of_a_marketplace_the_owner_added_is_read_in_its_account(self):
        self.connect_with("market", "plugin")
        for level in (("--global",), ("--proto", "shop")):
            with self.subTest(level=level):
                (self.protos / "shop").mkdir(parents=True, exist_ok=True)
                self.assertEqual(self.plugin("marketplace", "add", *level, "--", "acme/market").returncode, 0)
                for action in ("install", "update"):
                    environment = self.plugin_git(action, *level, "--", "lint@market")
                    self.assertIn("password=ghs_acme_plugin", self.fill(environment, "acme/plugin").stdout)
                    self.assert_no_credential(environment, f"{ORG}/tools", says="is not of acme")
                # Nothing to read on GitHub for the others.
                environment = self.plugin_git("disable", *level, "--", "lint@market")
                self.assert_no_credential(environment, "acme/plugin", says="only while its owner adds a marketplace")
                self.assertEqual(self.plugin("marketplace", "remove", *level, "--", "market").returncode, 0)
                self.assertNotIn("acme/market", self.skills_state.read_text() if self.skills_state.exists() else "")

    def test_a_listing_gets_no_token(self):
        self.connect_with("market")
        self.assertEqual(self.plugin("marketplace", "add", "--global", "--", "acme/market").returncode, 0)
        self.assert_no_credential(self.plugin_git("show", "--global"), "acme/market",
                                  says="only while its owner adds a marketplace")

    def test_a_marketplace_a_session_declared_gets_no_token(self):
        self.connect_with("market", "secret")
        shop = self.protos / "shop"
        (shop / ".claude").mkdir(parents=True)
        # As Claude Code knows it once its session declared it, and the owner never did.
        declared = {"market": {"source": {"source": "github", "repo": "acme/market"}}}
        (shop / ".claude/settings.json").write_text(json.dumps({"extraKnownMarketplaces": declared}))
        state = self.home / ".claude/plugins/fake-state.json"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps({"installed": [], "marketplaces": {
            "market": {"repo": "acme/market", "installLocation": str(self.root / "market")}}}))
        environment = self.plugin_git("install", "--proto", "shop", "--", "lint@market")
        self.assert_no_credential(environment, "acme/secret", "acme/market", says="the marketplace market was not added by nebula")
        self.assertEqual(self.plugin("uninstall", "--proto", "shop", "--", "lint@market").returncode, 0)
        # Added by the owner, then declared elsewhere by the session.
        self.assertEqual(self.plugin("marketplace", "add", "--proto", "shop", "--", "acme/market").returncode, 0)
        declared["market"]["source"]["repo"] = "acme/secret"
        (shop / ".claude/settings.json").write_text(json.dumps({"extraKnownMarketplaces": declared}))
        environment = self.plugin_git("install", "--proto", "shop", "--", "lint@market")
        self.assert_no_credential(environment, "acme/secret", says="is not the one nebula added")

    def test_the_marketplaces_of_a_proto_are_forgotten_with_it(self):
        self.connect_with("market")
        for _ in range(2):
            self.assertEqual(self.nebula("proto", "create", "--local", "shop").returncode, 0)
            self.assertEqual(self.plugin("marketplace", "add", "--proto", "shop", "--", "acme/market").returncode, 0)
            self.assertIn("acme/market", self.skills_state.read_text())
            self.assertEqual(self.nebula("proto", "delete", "shop").returncode, 0)
            self.assertNotIn("acme/market", self.skills_state.read_text())

    def test_the_helper_of_claude_plugin_gives_no_token_out_of_a_granted_repository(self):
        self.connect_with("market")
        environment = self.plugin_git()
        for path, says in (("acme/secret.git", "does not reach acme/secret"), ("acme", "names no repository"),
                           ("", "names no repository"), ("acme/..", "names no repository")):
            with self.subTest(path=path):
                result = self.fill(environment, path)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("password=ghs", result.stdout)
                self.assertIn(says, result.stderr)
        for asked in ({"host": "github.com.example"}, {"protocol": "http"}):
            with self.subTest(asked=asked):
                self.assertNotIn("ghs_", self.fill(environment, "acme/market", **asked).stdout)

    def test_the_helper_refuses_other_hosts_and_stores_nothing(self):
        self.connect_with("market")
        for host, operation, status in (("example.com", "get", 1), ("github.com", "store", 0), ("github.com", "erase", 0)):
            with self.subTest(host=host, operation=operation):
                result = subprocess.run([sys.executable, cli_tests.CLI, "github", "credential", operation], text=True,
                                        input=f"protocol=https\nhost={host}\npath=acme/market\n", capture_output=True,
                                        env=self.env)
                self.assertEqual((result.returncode, result.stdout), (status, ""))
        self.assertEqual(self.github.token_requests(), [])

    def test_claude_plugin_says_why_a_token_was_refused(self):
        self.connect_with("market")
        result = self.nebula(
            "config", "plugin", "marketplace", "add", "--global", "--", "acme/secret",
            FAKE_CLAUDE_PLUGIN_RUN="printf 'protocol=https\\nhost=github.com\\npath=acme/secret.git\\n\\n' | "
                                   "git credential fill 2> /dev/null")
        self.assert_refused(result, "Failed to clone", "the GitHub App of acme does not reach acme/secret")
        self.assertNotIn("ghs_", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
