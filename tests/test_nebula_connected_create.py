"""Tests of the creation of a Proto in a connected organization (spec #221, ticket #229), with the fake executables and the
fake API of GitHub of test_nebula_cli.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import json
import os
import subprocess
import sys
import unittest

# The modules, never their classes by name: the loader would run their tests a second time here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_nebula_cli as cli_tests  # noqa: E402
import test_nebula_connected_install as connected_tests  # noqa: E402

ORG = cli_tests.ORG
ACME, OCTOCAT, APPS, ACCOUNTS = (connected_tests.ACME, connected_tests.OCTOCAT, connected_tests.APPS,
                                 connected_tests.ACCOUNTS)
CREATOR = {**connected_tests.CONTRIBUTE, "administration": "write"}
PROTO_PERMISSIONS = {"contents": "write", "pull_requests": "write", "issues": "write"}
CREATION = "gh api --method POST"


class NebulaConnectedCreateTest(unittest.TestCase):
    nebula = cli_tests.NebulaCliTest.nebula
    calls = cli_tests.NebulaCliTest.calls
    raw_calls = cli_tests.NebulaCliTest.raw_calls
    gh_tokens = cli_tests.NebulaCliTest.gh_tokens
    claude_config = cli_tests.NebulaCliTest.claude_config
    add_proto = cli_tests.NebulaCliTest.add_proto
    links = cli_tests.NebulaCliTest.links

    def setUp(self):
        connected_tests.NebulaConnectedInstallTest.setUp(self)
        self.read(ACME, permissions=CREATOR)
        self.read(OCTOCAT, permissions=CREATOR)

    def read(self, connection, **fields):
        """What was last read of a connection."""
        state = json.loads(self.connections_file.read_text())
        state["connections"][connection].update(fields)
        self.connections_file.write_text(json.dumps(state))

    def installation(self, connection=ACME):
        return self.github.apps[APPS[connection]][0]

    def grant(self, name, **fields):
        """The repository GitHub is about to create, given to the App that creates it."""
        number = cli_tests.repository_id(name)
        self.github.granted[APPS[ACME]].append({"id": number, "name": name, "owner": ACCOUNTS[ACME], "private": True, **fields})
        return number

    def create(self, name, *options):
        return self.nebula("proto", "create", "--json", *options, "--", name)

    def assert_not_created(self, result, *says):
        self.assertEqual(result.returncode, 1, result.stdout)
        for text in says:
            self.assertIn(text, result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith(CREATION)])
        self.assertNotIn("enable", "\n".join(self.calls()))
        self.assertEqual(self.links(), {})

    def git(self, name, *arguments):
        return subprocess.run(["git", "-C", self.protos / name, *arguments], capture_output=True, text=True).stdout.strip()

    # --- nebula proto accounts ---------------------------------------------------

    def accounts(self):
        result = self.nebula("proto", "accounts")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_lists_the_names_alone_of_the_organizations_that_allow_it_the_default_one_first(self):
        self.assertEqual(self.accounts(), [ORG, "acme"])
        # As last read: GitHub is not asked, and no repository is.
        self.assertEqual(self.github.requests, [])

    def test_leaves_out_an_organization_that_does_not_allow_it(self):
        for fields, refusal in (({"permissions": connected_tests.CONTRIBUTE}, "permission"),
                                ({"permissions": {**CREATOR, "administration": "read"}}, "permission"),
                                ({"permissions": {"administration": "write", "metadata": "read"}}, "permission"),
                                ({"permissions": None}, "permission"),
                                ({"permissions": CREATOR, "state": "suspended"}, "unavailable"),
                                ({"permissions": CREATOR, "state": "missing"}, "unavailable")):
            with self.subTest(fields=fields):
                self.read(ACME, **{"state": "active", **fields})
                self.assertEqual(self.accounts(), [ORG])
                self.assertEqual(self.refusals(), {ORG: None, "acme": refusal, "octocat": "personal-account"})
        self.read(ACME, state="active", permissions=CREATOR)
        self.assertEqual(self.refusals()["acme"], None)
        (self.connection_keys / f"{ACME}.pem").unlink()
        self.assertEqual((self.accounts(), self.refusals()["acme"]), ([ORG], "unavailable"))

    def test_the_nursery_learns_nothing_of_an_account_it_may_not_use(self):
        self.read(ACME, permissions=connected_tests.CONTRIBUTE)
        says = set()
        for account in ("acme", "octocat", "stranger"):
            self.installation()["permissions"] = connected_tests.CONTRIBUTE
            result = self.create("shop", f"--account={account}", "--origin=nursery")
            self.assert_not_created(result)
            says.add(result.stderr.replace(account, "X"))
        # As last read, it may be used; as GitHub says now, it may not.
        self.read(ACME, permissions=CREATOR)
        result = self.create("shop", "--account=acme", "--origin=nursery")
        self.assert_not_created(result)
        says.add(result.stderr.replace("acme", "X"))
        self.assertEqual(len(says), 1, says)
        self.assertIn("nebula proto accounts", says.pop())
        # The owner is told why.
        self.assert_not_created(self.create("shop", "--account=acme"), "Administration")
        self.assert_not_created(self.create("shop", "--account=octocat"), "in an organization only")

    def refusals(self):
        result = self.nebula("github", "connection", "list", "--json")
        return {entry["account"]: entry["creation_refusal"] for entry in json.loads(result.stdout)["connections"]}

    # --- nebula proto create --account ---------------------------------------------

    def test_creates_a_proto_and_its_private_repository_in_a_connected_organization(self):
        number = self.grant("shop")
        result = self.create("shop", "--account=ACME")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout),
                         {"proto": "shop", "account": "acme", "repository": "acme/shop", "access_error": None})
        self.assertIn("gh api --method POST orgs/acme/repos -f name=shop -F private=true", self.calls())
        self.assertEqual(self.links(), {"shop": {"connection": ACME, "repository_id": number}})
        # What a clone of an empty repository is.
        self.assertEqual(self.git("shop", "remote", "get-url", "origin"), "https://github.com/acme/shop.git")
        self.assertEqual(self.git("shop", "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.git("shop", "config", "branch.main.merge"), "refs/heads/main")
        self.assertIn("systemctl --user enable --now claude-rc@shop.service", self.calls())
        self.assertTrue(self.claude_config()["projects"][os.path.realpath(self.protos / "shop")]["hasTrustDialogAccepted"])

    def test_checks_the_access_by_the_id_of_the_repository_with_a_token_of_it_alone(self):
        number = self.grant("shop")
        self.assertEqual(self.create("shop", "--account=acme").returncode, 0)
        creation, check = self.github.token_requests()
        self.assertEqual(creation, {"permissions": {"administration": "write", "contents": "read"}})
        # A fresh one, which never has Administration, nor more than the installation.
        self.assertEqual(check, {"repository_ids": [number], "permissions": PROTO_PERMISSIONS})
        # The one that creates goes to gh, in its environment, and nowhere else.
        tokens = {call.split(" ")[0] for call in self.gh_tokens()}
        self.assertEqual(tokens, {"ghs_acme_1"})
        self.assertNotIn("ghs_acme", "\n".join(self.calls()))
        for path in [*self.home.rglob("*"), *self.protos.rglob("*")]:
            if path.is_file():
                self.assertNotIn(b"ghs_acme", path.read_bytes())

    def test_prints_its_steps_apart_from_its_answer(self):
        self.grant("shop")
        result = self.create("shop", "--account=acme")
        self.assertIn("Created the private repository acme/shop", result.stderr)
        self.assertNotIn("ghs_", result.stdout + result.stderr)

    def test_keeps_the_proto_and_says_to_grant_its_repository_when_its_access_is_missing(self):
        result = self.create("shop", "--account=acme")
        self.assertEqual(result.returncode, 0, result.stderr)
        error = json.loads(result.stdout)["access_error"]
        self.assertIn("acme/shop", error)
        self.assertIn("grant it on GitHub, https://github.com/apps/nebula-acme/installations/new", error)
        self.assertEqual(self.links(), {"shop": {"connection": ACME, "repository_id": cli_tests.repository_id("shop")}})
        self.assertTrue((self.protos / "shop/.git").is_dir())
        self.assertIn("systemctl --user enable --now claude-rc@shop.service", self.calls())
        # Granted, it needs nothing else.
        self.assertEqual(self.nebula("github", "token", "shop").returncode, 1)
        self.grant("shop")
        self.assertEqual(self.nebula("github", "token", "shop").returncode, 0)

    def test_warns_in_a_terminal_where_its_installation_is(self):
        self.read(ACME, installation_id=5777)
        result = self.nebula("proto", "create", "--account=acme", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nebula: warning: ", result.stderr)
        self.assertIn("https://github.com/organizations/acme/settings/installations/5777", result.stderr)

    def test_an_access_that_could_not_be_checked_is_no_access_lost(self):
        # GitHub answers the check without saying which repository it is of.
        self.grant("shop", owner={})
        error = json.loads(self.create("shop", "--account=acme").stdout)["access_error"]
        self.assertIn("could not check its access", error)
        self.assertNotIn("grant it", error)

    def test_a_repository_that_is_of_another_account_by_then_is_no_repository_to_grant(self):
        self.grant("shop", owner={"id": 99, "login": "someone"})
        error = json.loads(self.create("shop", "--account=acme").stdout)["access_error"]
        self.assertIn("transferred", error)
        self.assertNotIn("grant it", error)

    def access(self, proto):
        listed = json.loads(self.nebula("proto", "list", "--json").stdout)["protos"]
        entry = next(entry["github_access"] for entry in listed if entry["name"] == proto)
        return entry["state"], entry["cause"], entry["repository"]

    def test_its_access_is_known_at_once(self):
        self.create("blog", "--account=acme")
        self.assertEqual(self.access("blog"), ("lost", "repository", "acme/blog"))
        self.grant("shop")
        self.create("shop", "--account=acme")
        self.assertEqual(self.access("shop"), ("active", None, "acme/shop"))

    def test_the_organization_of_the_protos_is_the_default(self):
        for name, options in (("one", ()), ("two", (f"--account={ORG}",))):
            with self.subTest(options=options):
                result = self.create(name, *options)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {"proto": name, "account": ORG, "repository": f"{ORG}/{name}",
                                                             "access_error": None})
                self.assertIn(f"gh api --method POST orgs/{ORG}/repos -f name={name} -F private=true", self.calls())
                self.assertEqual(self.links()[name]["connection"], "organization")
        self.assertFalse([call for call in self.calls() if "acme" in call])

    def test_a_local_proto_has_no_account(self):
        self.assertEqual(json.loads(self.create("shop", "--local").stdout)["account"], None)
        self.assertEqual(self.create("blog", "--local", "--account=acme").returncode, 2)

    # --- refusals -----------------------------------------------------------------

    def test_refuses_an_account_that_is_not_connected(self):
        for account in ("someone", "", "-x", "acme/shop", "../acme"):
            with self.subTest(account=account):
                self.assert_not_created(self.create("shop", f"--account={account}"), "no account connected")

    def test_refuses_a_personal_account_with_the_reason(self):
        self.assert_not_created(self.create("shop", "--account=octocat"), "in octocat", "in an organization only",
                                "create the repository on GitHub")
        self.assertEqual(self.github.requests, [])

    def test_refuses_without_administration_as_github_says_now(self):
        # Allowed as last read, withdrawn since.
        self.installation()["permissions"] = connected_tests.CONTRIBUTE
        self.assert_not_created(self.create("shop", "--account=acme"), "in acme", "Administration")
        self.assertEqual(self.github.token_requests(), [])
        # And the other way round.
        self.read(ACME, permissions=connected_tests.CONTRIBUTE)
        self.installation()["permissions"] = CREATOR
        self.grant("shop")
        self.assertEqual(self.create("shop", "--account=acme").returncode, 0)

    def test_refuses_an_installation_suspended_gone_or_without_a_key(self):
        self.installation()["suspended_at"] = "2026-11-20T00:00:00Z"
        self.assert_not_created(self.create("shop", "--account=acme"), "not active")
        self.github.apps[APPS[ACME]] = []
        self.assert_not_created(self.create("shop", "--account=acme"), "not active")
        (self.connection_keys / f"{ACME}.pem").unlink()
        self.assert_not_created(self.create("shop", "--account=acme"), "not active")

    def test_creates_nothing_while_github_does_not_answer(self):
        self.github.down["/app/installations"] = 503
        self.assert_not_created(self.create("shop", "--account=acme"), "HTTP 503")

    def test_refuses_the_repositories_nebula_is_built_from(self):
        self.assert_not_created(self.create("nebula-config", "--account=acme"), "acme/nebula-config")

    def test_refuses_a_repository_or_a_proto_that_exists(self):
        result = self.nebula("proto", "create", "--account=acme", "shop", FAKE_GH_REPOS="acme/shop")
        self.assert_not_created(result, "acme/shop already exists")
        self.add_proto("blog")
        self.assert_not_created(self.create("blog", "--account=acme"), "already exists")

    def test_creates_no_session_without_the_id_of_the_repository_or_of_another_account(self):
        for created in ("{}", json.dumps({"id": 7, "owner": {"id": 99, "login": "someone"}})):
            with self.subTest(created=created):
                result = self.nebula("proto", "create", "--account=acme", "shop", FAKE_GH_CREATED=created)
                self.assertEqual(result.returncode, 1)
                self.assertIn("does not say which repository", result.stderr)
                self.assertEqual(self.links(), {})
                self.assertFalse((self.protos / "shop").exists())

    def test_stops_when_github_refuses_the_repository(self):
        result = self.nebula("proto", "create", "--account=acme", "shop", FAKE_GH_CREATE_FAILS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not create the repository acme/shop", result.stderr)
        self.assertFalse((self.protos / "shop").exists())


if __name__ == "__main__":
    unittest.main()
