"""Tests of the organization of the Protos connected as any GitHub connection, on a server the Forge installed (ADR 0038,
ticket #251): without it, nothing that needs it goes on, and says why; connected from the Observatory, it is the home of
the Protos, a single one, never disconnected. With the fake executables and the fake API of GitHub of test_nebula_cli.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import json
import os
import re
import stat
import sys
import unittest

# The modules, never their classes by name: the loader would run their tests a second time here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_nebula_cli as cli_tests  # noqa: E402
import test_nebula_connections as connection_tests  # noqa: E402

ORG = cli_tests.ORG
APP = connection_tests.APP
FULL_AND_CREATION = {**connection_tests.FULL, "administration": "write"}


def borrowed(*names):
    """Methods of the tests of the connections, never their class itself, which the loader would run here again."""
    return [getattr(connection_tests.NebulaConnectionsTest, name) for name in names]


class ProtosOrganizationTest(unittest.TestCase):
    nebula = cli_tests.NebulaCliTest.nebula
    calls = cli_tests.NebulaCliTest.calls
    raw_calls = cli_tests.NebulaCliTest.raw_calls
    gh_tokens = cli_tests.NebulaCliTest.gh_tokens
    start, started, converted, complete, connect = borrowed("start", "started", "converted", "complete", "connect")
    refresh, listed, keys, assert_refused = borrowed("refresh", "listed", "keys", "assert_refused")
    paste, reconnect, disconnect, new_key = borrowed("paste", "reconnect", "disconnect", "new_key")
    assert_no_secret, activity_entries = borrowed("assert_no_secret", "activity_entries")

    def setUp(self):
        connection_tests.NebulaConnectionsTest.setUp(self)
        # As the Forge writes nebula.conf (#250): the settings of the App of the organization are empty.
        config = pathlib_of(self.env["NEBULA_CONFIG"])
        text = config.read_text()
        for name in ("github_org", "github_app_id", "github_app_key"):
            text = re.sub(rf"^{name} = .*$", f"{name} = ", text, flags=re.MULTILINE)
        config.write_text(text)
        self.app_key.unlink()

    def connect_organization(self, *options):
        number = self.started(ORG, "--organization", *options)["id"]
        self.github.codes[connection_tests.CODE] = self.converted(ORG, APP)
        self.github.apps[APP] = []
        result = self.complete(number)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    # --- without the organization of the Protos ------------------------------------

    def test_lists_no_connection_until_it_is_connected(self):
        self.assertEqual(self.listed(), {})
        result = self.nebula("github", "connection", "list")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_proto_with_a_repository_is_refused_with_the_reason_and_a_local_one_is_created(self):
        result = self.nebula("proto", "create", "demo")
        self.assert_refused(result, "organization of the Protos is not connected yet", "Account, in the Observatory",
                            "--local")
        self.assertFalse((self.protos / "demo").exists())
        self.assertFalse([call for call in self.calls() if call.startswith(("gh ", "systemctl "))])
        result = self.nebula("proto", "create", "--local", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.protos / "demo" / ".git").is_dir())

    def test_the_nursery_learns_no_account_and_why_a_repository_is_refused(self):
        result = self.nebula("proto", "accounts")
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
        result = self.nebula("proto", "create", "--origin=nursery", "demo")
        self.assert_refused(result, "not connected yet", "--local")

    def test_what_needs_the_organization_says_why_it_cannot(self):
        for arguments, says in ((("github", "token"), "no token of the organization of the Protos"),
                                (("github", "token", "--admin"), "not connected yet"),
                                (("proto", "install", "--plan", "shop"), "--repository <account>/<repository>")):
            with self.subTest(arguments=arguments):
                self.assert_refused(self.nebula(*arguments), says, "Account, in the Observatory")
                self.assertNotIn("Traceback", self.nebula(*arguments).stderr)
        self.assertEqual(self.github.token_requests(), [])

    def github_served_from_the_remotes(self):
        """git of the CLI reaching https://github.com/<owner>/<name> in the bare repositories of FAKE_GH_REMOTES, as
        anyone reads a public repository: by the global settings of git of dev, which the CLI keeps."""
        remotes = pathlib_of(self.env["FAKE_GH_REMOTES"])
        (pathlib_of(self.env["HOME"]) / ".gitconfig").write_text(
            f'[url "file://{remotes}/"]\n\tinsteadOf = https://github.com/\n')

    def test_a_public_skill_is_read_anonymously_by_git_alone(self):
        self.github_served_from_the_remotes()
        commit = cli_tests.NebulaCliTest.add_skill_source(self, "octocat/public", {
            "skills/tdd/SKILL.md": cli_tests.NebulaCliTest.skill_file("tdd", "Test-driven development.")})
        result = self.nebula("skill", "inspect", "--json", "--", "octocat/public")
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual((found["source"], found["commit"]), ("octocat/public", commit))
        self.assertEqual([skill["name"] for skill in found["skills"]], ["tdd"])
        # Without a token, nor gh, which reads nothing without one.
        self.assertEqual(self.github.token_requests(), [])
        self.assertFalse([call for call in self.calls() if call.startswith("gh ")])
        result = self.nebula("skill", "add", "--global", "--skill", "tdd", "--", "octocat/public")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = self.nebula("skill", "list", "--global", "--check", "--json")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        [skill] = json.loads(listed.stdout)["skills"]
        self.assertEqual((skill["name"], skill["latest"], skill["latest_error"]), ("tdd", commit, None))

    def test_a_repository_that_is_not_public_says_why_without_the_organization(self):
        self.github_served_from_the_remotes()
        result = self.nebula("skill", "inspect", "--", "octocat/private-or-missing")
        self.assert_refused(result, "cannot read", "only the public repositories are read, anonymously",
                            "Account, in the Observatory")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.github.token_requests(), [])

    def test_lists_no_repository_and_no_organization(self):
        result = self.nebula("proto", "repositories", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"organization": None, "connections": [], "repositories": []})
        result = self.nebula("proto", "repositories")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not connected yet", result.stdout)

    def test_a_proto_of_another_connected_organization_that_allows_it_is_created(self):
        number = self.connect("acme", APP + 1, "--create-repositories")["id"]
        self.github.apps[APP + 1] = [{"id": 5778, "account": dict(self.github.accounts["acme"]), "suspended_at": None,
                                      "permissions": {**connection_tests.CONTRIBUTE, "administration": "write"},
                                      "repository_selection": "selected"}]
        self.refresh(number)
        self.assertEqual(self.nebula("proto", "accounts").stdout, "acme\n")
        result = self.nebula("proto", "create", "--account=acme", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("gh api --method POST orgs/acme/repos -f name=demo -F private=true", self.calls())

    # --- connecting it, as any connection ------------------------------------------------

    def test_connects_the_organization_of_the_protos_with_what_its_app_needs(self):
        answer = self.started(ORG, "--organization", "--level=read")
        self.assertEqual(answer["manifest"]["default_permissions"], FULL_AND_CREATION)
        connected = self.connect_organization()
        self.assertEqual({key: connected[key] for key in ("id", "account", "kind", "managed", "level",
                                                          "create_repositories")},
                         {"id": "organization", "account": ORG, "kind": "organization", "managed": True,
                          "level": "full", "create_repositories": True})
        self.assertEqual(connected["install_url"], f"https://github.com/apps/nebula-{ORG}-app/installations/new")
        self.assertEqual(self.keys(), ["organization.pem"])
        key = self.connection_keys / "organization.pem"
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
        self.assertEqual(list(self.listed()), ["organization"])
        self.assertEqual(self.refresh()["organization"]["state"], "active")
        self.assert_no_secret(self.connections_file.read_text())

    def test_is_the_home_of_the_protos_once_connected(self):
        self.connect_organization()
        result = self.nebula("proto", "create", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"gh api --method POST orgs/{ORG}/repos -f name=demo -F private=true", self.calls())
        links = json.loads(self.links_file.read_text())["links"]
        self.assertEqual(links["demo"]["connection"], "organization")
        # With a JWT of the App it was connected by, and its key.
        self.assertTrue(any(path == f"/orgs/{ORG}/installation" and authorization
                            and cli_tests.jwt_part(authorization[7:].split(".")[1])["iss"] == APP
                            for _, path, authorization, _ in self.github.requests))
        self.refresh()
        self.assertEqual(self.nebula("proto", "accounts").stdout, f"{ORG}\n")
        self.assertEqual(self.nebula("github", "token").returncode, 0)

    def test_is_a_single_one(self):
        self.connect_organization()
        self.github.accounts["other"] = {"id": 43, "login": "other", "type": "Organization"}
        self.assert_refused(self.start("other", "--organization"), "connected already", ORG, "single one")
        self.assert_refused(self.start(ORG), "is the organization of the Protos")
        self.assertEqual(list(self.listed()), ["organization"])

    def test_two_starts_of_the_organization_make_a_single_one(self):
        first = self.started(ORG, "--organization")["id"]
        self.github.accounts["other"] = {"id": 43, "login": "other", "type": "Organization"}
        second = self.started("other", "--organization")["id"]
        self.github.codes[connection_tests.CODE] = self.converted(ORG, APP)
        self.assert_refused(self.complete(first), "start again")
        self.github.codes[connection_tests.CODE] = self.converted("other", APP)
        self.assertEqual(self.complete(second).returncode, 0)
        self.assertEqual([entry["account"] for entry in self.listed().values()], ["other"])

    def test_an_account_connected_already_never_becomes_it(self):
        self.connect("acme")
        self.assert_refused(self.start("acme", "--organization"), "already connected",
                            "does not become the organization of the Protos")

    def test_is_an_organization_never_a_personal_account(self):
        self.assert_refused(self.start("octocat", "--organization"), "never a personal account")
        self.assertFalse(self.connections_file.exists())

    def test_is_never_disconnected(self):
        self.connect_organization()
        for result in (self.disconnect("organization"), self.disconnect("organization", "--forget")):
            self.assert_refused(result, "never disconnected")
        self.assertEqual(self.keys(), ["organization.pem"])
        self.assertEqual(list(self.listed()), ["organization"])

    def test_is_connected_again_by_a_new_key_of_its_app_after_a_restore(self):
        self.connect_organization()
        self.refresh()
        (self.connection_keys / "organization.pem").unlink()
        listed = self.listed()["organization"]
        self.assertEqual((listed["state"], listed["managed"]), ("needs-key", True))
        self.assertEqual(self.nebula("proto", "create", "demo").returncode, 1)
        key = self.new_key(ORG, APP)
        result = self.paste("organization", key)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["state"], "active")
        self.assertEqual(self.keys(), ["organization.pem"])
        self.assertEqual((self.connection_keys / "organization.pem").read_text(), key)

    def test_is_connected_again_by_a_new_app_without_its_key(self):
        self.connect_organization()
        (self.connection_keys / "organization.pem").unlink()
        answer = json.loads(self.reconnect("organization", "--level=read").stdout)
        self.assertEqual(answer["manifest"]["default_permissions"], FULL_AND_CREATION)
        self.github.codes[connection_tests.CODE] = self.converted(ORG, APP + 5)
        result = self.complete(answer["id"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((json.loads(result.stdout)["id"], json.loads(result.stdout)["app"]["id"]),
                         ("organization", APP + 5))

    def test_its_actions_from_a_terminal_are_in_activity(self):
        self.nebula("github", "connection", "start", "--kind=organization", "--organization", ORG)
        self.assertEqual(self.activity_entries()[-1], {"action": "connection-start", "account": ORG, "origin": "cli",
                                                       "result": "succeeded", "error": None})


def pathlib_of(path):
    import pathlib
    return pathlib.Path(path)


if __name__ == "__main__":
    unittest.main()
