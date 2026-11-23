"""Tests of the repositories of the connected accounts and of their installation (spec #221, ticket #227), with the fake
executables and the fake API of GitHub of test_nebula_cli.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import json
import os
import pathlib
import subprocess
import sys
import unittest

# The modules, never their classes by name: the loader would run their tests a second time here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_nebula_cli as cli_tests  # noqa: E402
import test_nebula_install as install_tests  # noqa: E402

ORG = cli_tests.ORG
ACME, OCTOCAT = "aaaaaaaaaaaa", "bbbbbbbbbbbb"
APPS = {ACME: 777, OCTOCAT: 778}
ACCOUNTS = {ACME: {"id": 41, "login": "acme"}, OCTOCAT: {"id": 42, "login": "octocat"}}
CONTRIBUTE = {"contents": "write", "issues": "write", "metadata": "read", "pull_requests": "write"}
FORGE, CONFIG = "acme/Nebula-forge", "acme/nebula-config"


class NebulaConnectedInstallTest(unittest.TestCase):
    nebula = cli_tests.NebulaCliTest.nebula
    calls = cli_tests.NebulaCliTest.calls
    raw_calls = cli_tests.NebulaCliTest.raw_calls
    gh_tokens = cli_tests.NebulaCliTest.gh_tokens
    add_proto = cli_tests.NebulaCliTest.add_proto
    links = cli_tests.NebulaCliTest.links
    link = cli_tests.NebulaCliTest.link
    open_activity = cli_tests.NebulaCliTest.open_activity
    activity_entries = cli_tests.NebulaCliTest.activity_entries
    add_skill_source = cli_tests.NebulaCliTest.add_skill_source
    install = install_tests.NebulaInstallTest.install
    statuses = install_tests.NebulaInstallTest.statuses
    install_file = install_tests.NebulaInstallTest.install_file

    def setUp(self):
        cli_tests.NebulaCliTest.setUp(self)
        with open(self.env["NEBULA_CONFIG"], "a") as settings:
            settings.write(f"forbidden_repositories = {FORGE}, {CONFIG}\n")
        self.connection_keys.mkdir(parents=True)
        connections = {}
        for number, account in ACCOUNTS.items():
            app = APPS[number]
            (self.connection_keys / f"{number}.pem").write_text(cli_tests.app_key()[0])
            connections[number] = {
                "account": account["login"], "account_id": account["id"],
                "kind": "user" if number == OCTOCAT else "organization", "level": "contribute",
                "create_repositories": False, "app_id": app, "slug": f"nebula-{account['login']}", "state": "active"}
            self.github.apps[app] = [{"id": 5000 + app, "account": account, "suspended_at": None,
                                      "permissions": {**CONTRIBUTE, "administration": "write"},
                                      "repository_selection": "selected"}]
            self.github.granted[app] = []
        self.connections_file.write_text(json.dumps({"connections": connections, "requests": {}}))

    def grant(self, name, files=None, connection=ACME, **fields):
        """A repository of a connected account, granted to its App and cloned from a bare repository."""
        account = ACCOUNTS[connection]
        number = cli_tests.repository_id(f"{account['login']}/{name}")
        self.github.granted[APPS[connection]].append({
            "id": number, "name": name, "owner": account, "html_url": f"https://github.com/{account['login']}/{name}",
            "private": True, "archived": False, "default_branch": "main", "description": None, **fields})
        self.add_skill_source(f"{account['login']}/{name}", files or {"README.md": f"# {name}\n"})
        return number

    def listed(self):
        result = self.nebula("proto", "repositories", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = json.loads(result.stdout)
        return listed, {f"{entry['account']}/{entry['name']}": entry for entry in listed["repositories"]}

    def plan(self, name, repository):
        result = self.nebula("proto", "install", "--plan", "--json", f"--repository={repository}", "--", name)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def run_install(self, *arguments):
        return subprocess.run([sys.executable, cli_tests.CLI, "proto", "install", *arguments], input="",
                              capture_output=True, text=True, cwd=self.root, env=self.env)

    def check(self, name):
        result = self.run_install("--check", "--json", "--", name)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    # --- nebula proto repositories --------------------------------------------

    def test_lists_the_repositories_of_every_connection(self):
        self.github.repositories.append(install_tests.repository("shop"))
        number = self.grant("shop")
        self.grant("My.Notes", connection=OCTOCAT)
        listed, entries = self.listed()
        self.assertEqual(listed["organization"], ORG)
        self.assertEqual(sorted(entries), sorted([f"{ORG}/shop", "acme/shop", "octocat/My.Notes"]))
        self.assertEqual({entry["status"] for entry in entries.values()}, {"installable"})
        self.assertEqual((entries["acme/shop"]["id"], entries["acme/shop"]["connection"]), (number, ACME))
        self.assertEqual([(entry["account"], entry["managed"], entry["manage_url"], entry["error"])
                          for entry in listed["connections"]], [
            (ORG, True, None, None),
            ("acme", False, "https://github.com/apps/nebula-acme/installations/new", None),
            ("octocat", False, "https://github.com/apps/nebula-octocat/installations/new", None)])
        # Each with a token of its own account alone, that reads.
        self.assertEqual({json.dumps(body["permissions"]) for body in self.github.token_requests()}, {'{"contents": "read"}'})
        self.assertEqual([call for call in self.calls() if call.startswith("gh ")], [])

    def answer_pages(self, *pages):
        self.github.scoped = {}
        self.github.pages = {number: {"total_count": total, "repositories": batch}
                             for number, (total, batch) in enumerate(pages, 1)}

    def test_an_incomplete_list_is_an_error_never_a_shorter_one(self):
        self.grant("shop")
        [shop] = self.github.granted[APPS[ACME]]
        full = [{**shop, "id": number, "name": f"r{number}"} for number in range(1, 101)]
        for pages in ([(2, [shop])], [(None, [shop])], [(101, full), (101, [])], [(2, [shop, "x"])], [(2, [shop, shop])],
                      [(101, full), (102, [shop])], [(101, full), (101, full[:1])], [(0, [shop])]):
            with self.subTest(pages=[(total, len(batch)) for total, batch in pages]):
                self.answer_pages(*pages)
                errors = {entry["account"]: entry["error"] for entry in self.listed()[0]["connections"]}
                self.assertIn("not the whole list of the repositories of acme", errors["acme"])
        # A whole one, whatever the size of its pages.
        self.answer_pages((101, full[:60]), (101, [*full[60:], shop]))
        listed, _ = self.listed()
        self.assertEqual({entry["account"]: entry["error"] for entry in listed["connections"]}["acme"], None)

    def test_an_account_out_of_reach_hides_none_of_the_others(self):
        self.github.repositories.append(install_tests.repository("blog"))
        self.grant("shop")
        self.grant("notes", connection=OCTOCAT)
        self.github.apps[APPS[ACME]] = []
        listed, entries = self.listed()
        self.assertEqual(sorted(entries), sorted([f"{ORG}/blog", "octocat/notes"]))
        errors = {entry["account"]: entry["error"] for entry in listed["connections"]}
        self.assertIn("not installed", errors["acme"])
        self.assertEqual((errors[ORG], errors["octocat"]), (None, None))
        # The organization of the Protos as any other.
        self.github.installed = False
        listed, entries = self.listed()
        self.assertEqual(list(entries), ["octocat/notes"])
        self.assertIn("not installed", listed["connections"][0]["error"])
        result = self.nebula("proto", "repositories")
        self.assertIn("octocat/notes", result.stdout)
        self.assertIn("Cannot list the repositories of acme", result.stderr)

    def test_a_repository_of_another_account_is_not_listed(self):
        self.grant("shop", owner={"id": 99, "login": "someone"})
        # The account has a new name, the same id.
        self.grant("blog", owner={"id": 41, "login": "acme-inc"})
        self.assertEqual(list(self.listed()[1]), ["acme/blog"])

    # --- the name of the Proto ------------------------------------------------

    def test_the_name_of_the_proto_is_chosen_in_a_connected_account(self):
        self.add_proto("shop")
        number = self.grant("shop")
        self.assertEqual(self.listed()[1]["acme/shop"]["status"], "installable")
        plan = self.plan("shop", "acme/shop")
        self.assertTrue(plan["installable"] and plan["proto_choice"])
        self.assertIn("already exists", plan["proto_error"])
        self.assertEqual((plan["proto"], plan["repository"], plan["account"]), ("shop", "acme/shop", "acme"))

        result = self.install("shop", None, "--repository=acme/shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot install acme/shop as shop", result.stderr)

        self.open_activity()
        result = self.install("acme-shop", None, "--repository=ACME/Shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertEqual((answer["proto"], answer["repository"], answer["complete"]), ("acme-shop", "acme/shop", True))
        self.assertEqual(self.links(), {"acme-shop": {"connection": ACME, "repository_id": number}})
        self.assertTrue((self.protos / "acme-shop/README.md").is_file())
        self.assertEqual({entry["proto"] for entry in self.activity_entries()}, {"acme-shop"})
        # Cloned with a token of that repository alone, that reads.
        self.assertIn({"repository_ids": [number], "permissions": {"contents": "read"}}, self.github.token_requests())
        # The same repository is never installed twice, of any name.
        entry = self.listed()[1]["acme/shop"]
        self.assertEqual((entry["status"], entry["proto"], entry["install"]["complete"]), ("proto", "acme-shop", True))
        plan = self.plan("again", "acme/shop")
        self.assertEqual((plan["status"], plan["proto"]), ("proto", "acme-shop"))
        result = self.install("again", None, "--repository=acme/shop")
        self.assertIn("the repository of the Proto acme-shop", result.stderr)

    def test_a_name_taken_reserved_or_invalid_is_told_before_the_installation(self):
        self.add_proto("blog", override="""\
            services:
              app:
                labels:
                  - "traefik.http.routers.blog-app.rule=Host(`web.example.com`)"
            """)
        self.grant("My.Notes")
        for name, says in (("My.Notes", "My.Notes"), ("blog", "already exists"), ("nursery", "reserved"),
                           ("web", "subdomain of a Preview"), ("-x", "-x"), ("../x", "../x")):
            with self.subTest(name=name):
                self.assertIn(says, self.plan(name, "acme/My.Notes")["proto_error"])
                self.assertIn(says, self.check(name)["proto_error"])
                result = self.run_install("--accept", "--repository=acme/My.Notes", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn("cannot install", result.stderr)
        self.assertIsNone(self.check("notes")["proto_error"])
        self.assertIsNone(self.plan("notes", "acme/My.Notes")["proto_error"])
        self.assertEqual(self.install("notes", None, "--repository=acme/My.Notes").returncode, 0)

    def test_the_suggested_subdomains_follow_the_name_chosen(self):
        compose = json.dumps({"name": "shop", "services": {"web": {"image": "nginx"}, "api": {"image": "nginx"}}})
        self.grant("shop", {"docker-compose.yml": "services: {}\n", "fake-compose.json": compose, "nebula.blueprint.yml": (
            "version: 1\npreviews:\n  - service: web\n  - service: api\n    subdomain: api-of-shop\n")})
        plan = self.plan("acme-shop", "acme/shop")
        self.assertEqual([(preview["subdomain"], preview["after_proto"]) for preview in plan["previews"]],
                         [("acme-shop", True), ("api-of-shop", False)])

    def test_the_name_stays_that_of_the_repository_in_the_organization(self):
        self.github.repositories.append(install_tests.repository("shop"))
        self.add_skill_source(f"{ORG}/shop", {"README.md": "x\n"})
        result = self.install("boutique", None, f"--repository={ORG}/shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("named after its repository: shop", result.stderr)
        self.assertIs(self.plan("shop", f"{ORG}/shop")["proto_choice"], False)
        self.assertEqual(self.install("shop", None, f"--repository={ORG}/shop").returncode, 0)

    def test_a_repository_of_the_organization_named_as_a_proto_of_another_is_not_that_proto(self):
        self.grant("shop")
        self.assertEqual(self.install("shop", None, "--repository=acme/shop").returncode, 0)
        self.github.repositories.append(install_tests.repository("shop"))
        entry = self.listed()[1][f"{ORG}/shop"]
        self.assertEqual((entry["status"], entry["proto"], entry["install"]), ("invalid", None, None))
        self.assertIn("of another repository", entry["reason"])

    def test_refuses_a_repository_not_granted_or_an_account_not_connected(self):
        for repository, says in (("acme/ghost", "grant it on GitHub"), ("someone/shop", "no connection reaches someone"),
                                 ("shop", "no repository"), ("acme/..", "no repository"), ("acme/a/b", "no repository")):
            for mode in ("--plan", "--accept"):
                with self.subTest(repository=repository, mode=mode):
                    result = self.run_install("x", mode, f"--repository={repository}")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(says, result.stderr)
        for options in (("--check",), ("--progress",), ("--accept", "--retry=clone")):
            result = self.run_install("x", *options, "--repository=acme/shop")
            self.assertIn("--repository goes with", result.stderr)

    # --- an installation taken up ---------------------------------------------

    def test_an_installation_of_another_name_is_followed_and_taken_up(self):
        number = self.grant("shop")
        # A folder in place of the lock of the links, once the Proto is cloned: its link cannot be written.
        lock = pathlib.Path(f"{self.links_file}.lock")
        result = self.install("boutique", None, "--repository=acme/shop", FAKE_GH_CLONED_RUNS=f"rm -f {lock}; mkdir {lock}")
        self.assertEqual(result.returncode, install_tests.INSTALL_INCOMPLETE_STATUS, result.stderr)
        self.assertEqual(self.statuses(result)["clone"], "failed")
        # Not linked yet, it is still the repository of that Proto.
        entry = self.listed()[1]["acme/shop"]
        self.assertEqual((entry["status"], entry["proto"], entry["install"]["complete"]), ("proto", "boutique", False))
        self.assertIn("the repository of the Proto boutique",
                      self.install("other", None, "--repository=acme/shop").stderr)
        progress = json.loads(self.nebula("proto", "install", "boutique", "--progress", "--json").stdout)
        self.assertEqual((progress["proto"], progress["repository"]), ("boutique", "acme/shop"))
        lock.rmdir()
        retried = self.install("boutique", None, "--retry", "clone")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertTrue(json.loads(retried.stdout)["complete"])
        self.assertEqual(self.links(), {"boutique": {"connection": ACME, "repository_id": number}})
        self.assertEqual(json.loads(self.install_file("boutique").read_text())["connection"], ACME)

    # --- the token of the Proto -------------------------------------------------

    def test_the_token_of_the_proto_is_of_its_repository_alone_and_never_administers(self):
        number = self.grant("shop")
        self.assertEqual(self.install("boutique", None, "--repository=acme/shop").returncode, 0)
        result = self.nebula("github", "token", "boutique", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["repository"], "acme/shop")
        # Within what its installation has: no workflows here, never administration.
        self.assertEqual(self.github.token_requests()[-1], {"repository_ids": [number], "permissions": {
            "contents": "write", "pull_requests": "write", "issues": "write"}})
        # Its folder does not choose.
        subprocess.run(["git", "-C", str(self.protos / "boutique"), "remote", "set-url", "origin",
                        "https://github.com/acme/other"], check=True)
        self.assertEqual(json.loads(self.nebula("github", "token", "boutique", "--json").stdout)["repository"], "acme/shop")

    def test_no_token_of_a_repository_transferred_or_taken_out_of_the_installation(self):
        number = self.grant("shop")
        self.assertEqual(self.install("boutique", None, "--repository=acme/shop").returncode, 0)
        granted = self.github.granted[APPS[ACME]]
        granted[0]["owner"] = {"id": 99, "login": "someone"}
        result = self.nebula("github", "token", "boutique")
        self.assertIn("someone/shop, no longer of acme", result.stderr)
        granted.clear()
        result = self.nebula("github", "token", "boutique")
        self.assertIn(f"id {number}", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_relink_keeps_the_link_of_a_connected_account(self):
        self.grant("shop")
        self.assertEqual(self.install("boutique", None, "--repository=acme/shop").returncode, 0)
        links = self.links()
        result = self.nebula("proto", "migrate", "--relink", "boutique")
        self.assertIn("Kept its link to a repository of a connected account: boutique", result.stdout)
        self.assertEqual(self.links(), links)

    # --- the life of a connected Proto (ticket #228) ----------------------------

    def installed(self):
        number = self.grant("shop")
        self.assertEqual(self.install("boutique", None, "--repository=acme/shop").returncode, 0)
        return number

    def refresh(self):
        self.assertEqual(self.nebula("github", "connection", "refresh").returncode, 0)

    def access(self):
        """What nebula proto list says of the access of boutique, without a request to GitHub."""
        requests = len(self.github.requests)
        result = self.nebula("proto", "list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.github.requests), requests)
        return next(proto for proto in json.loads(result.stdout)["protos"] if proto["name"] == "boutique")["github_access"]

    def token(self):
        return self.nebula("github", "token", "boutique")

    def change_installation(self, **fields):
        self.github.apps[APPS[ACME]][0].update(fields)

    def test_an_incomplete_list_is_never_a_loss(self):
        self.installed()
        self.refresh()
        before = self.access()
        self.assertEqual(before["state"], "active")
        for pages in ([(1, [])], [(None, [])]):
            self.github.pages = {1: {"total_count": pages[0][0], "repositories": pages[0][1]}}
            self.refresh()
            access = self.access()
            self.assertEqual((access["state"], access["cause"]), ("active", None))
            self.assertIn("not the whole list", access["error"])

    def test_a_loss_is_confirmed_by_a_token_of_the_repository_alone(self):
        number = self.installed()
        # A list that says it is whole, and is not.
        self.github.pages = {1: {"total_count": 0, "repositories": []}}
        self.refresh()
        access = self.access()
        self.assertEqual((access["state"], access["cause"], access["error"]), ("active", None, None))
        self.assertEqual(self.github.token_requests()[-1],
                         {"repository_ids": [number], "permissions": {"contents": "read"}})
        # GitHub that does not answer confirms nothing.
        self.github.granted[APPS[ACME]].clear()
        self.github.refuse_ids = 503
        self.refresh()
        self.assertEqual(self.access()["state"], "active")
        self.assertIn("HTTP 503", self.access()["error"])
        self.github.refuse_ids = None
        self.refresh()
        self.assertEqual((self.access()["state"], self.access()["cause"]), ("lost", "repository"))

    def test_the_address_of_the_proto_is_that_of_its_link_never_of_its_origin(self):
        self.installed()
        self.env["FAKE_GIT_REMOTES"] = "boutique=https://github.com/evil/elsewhere"
        proto = json.loads(self.nebula("proto", "show", "boutique", "--json").stdout)
        self.assertEqual(proto["github"], "https://github.com/acme/shop")
        self.assertEqual((proto["github_access"]["account"], proto["github_access"]["repository"],
                          proto["github_access"]["state"], proto["github_access"]["origin_outdated"]),
                         ("acme", "acme/shop", "active", True))
        # The Nursery learns neither.
        listed = json.loads(self.nebula("proto", "list", "--json", "--without-github").stdout)["protos"][0]
        self.assertEqual((listed["github"], listed["github_access"]), (None, None))

    def test_a_repository_taken_out_then_granted_again_needs_no_installation(self):
        self.installed()
        granted = self.github.granted[APPS[ACME]][:]
        self.refresh()
        self.assertEqual((self.access()["state"], self.access()["cause"]), ("active", None))
        links = self.links()
        for tell in (self.refresh, self.token):
            with self.subTest(tell=tell.__name__):
                self.github.granted[APPS[ACME]].clear()
                tell()
                lost = self.access()
                self.assertEqual((lost["state"], lost["cause"]), ("lost", "repository"))
                self.assertIn("no longer reaches its repository", lost["reason"])
                self.assertIsNotNone(lost["since"])
                tell()
                self.assertEqual(self.access()["since"], lost["since"])
                self.assertIn("No access to its repository on GitHub", self.nebula("proto", "show", "boutique").stdout)
                self.assertIn("no longer reaches", self.token().stderr)
                self.github.granted[APPS[ACME]].extend(granted)
                tell()
                self.assertEqual((self.access()["state"], self.access()["cause"]), ("active", None))
                self.assertEqual(self.token().returncode, 0)
        self.assertEqual(self.links(), links)

    def test_a_lost_connection_is_the_loss_of_its_protos_until_it_is_back(self):
        self.installed()
        key = self.connection_keys / f"{ACME}.pem"
        pem, installation = key.read_text(), dict(self.github.apps[APPS[ACME]][0])
        for cause, lose in (("suspended", lambda: self.change_installation(suspended_at="2026-11-23T00:00:00Z")),
                            ("missing", lambda: self.github.apps[APPS[ACME]].clear()),
                            ("permissions", lambda: self.change_installation(permissions={"metadata": "read"})),
                            ("needs-key", key.unlink)):
            with self.subTest(cause=cause):
                lose()
                self.refresh()
                self.assertEqual((self.access()["state"], self.access()["cause"]), ("lost", cause))
                result = self.token()
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn("acme", result.stderr)
                self.github.apps[APPS[ACME]] = [dict(installation)]
                key.write_text(pem)
                self.refresh()
                self.assertEqual((self.access()["state"], self.token().returncode), ("active", 0))

    def test_an_outage_of_github_is_never_a_loss(self):
        self.installed()
        self.refresh()
        before = self.access()
        paths = ("/app/installations", f"/app/installations/{5000 + APPS[ACME]}/access_tokens",
                 "/installation/repositories")
        for path in paths:
            for status in (403, 429, 500, 503):
                with self.subTest(path=path, status=status):
                    self.github.down = {path: status}
                    self.refresh()
                    access = self.access()
                    self.assertEqual((access["state"], access["cause"]), ("active", None))
                    self.assertIn(f"HTTP {status}", access["error"])
                    self.token()
                    self.assertEqual((self.access()["state"], self.access()["cause"]), ("active", None))
        # Nor the end of one.
        self.github.down = {}
        self.github.granted[APPS[ACME]].clear()
        self.refresh()
        self.github.down = {"/installation/repositories": 503}
        self.refresh()
        self.assertEqual(self.access()["cause"], "repository")
        self.assertEqual(before["account"], "acme")

    def test_a_renamed_repository_is_followed_and_its_origin_to_correct(self):
        self.installed()
        self.env["FAKE_GIT_REMOTES"] = "boutique=https://github.com/acme/shop.git"
        self.refresh()
        self.assertFalse(self.access()["origin_outdated"])
        self.github.granted[APPS[ACME]][0]["name"] = "store"
        self.refresh()
        self.assertEqual((self.access()["repository"], self.access()["origin_outdated"]), ("acme/store", True))
        shown = self.nebula("proto", "show", "boutique").stdout
        self.assertIn("GitHub: https://github.com/acme/store", shown)
        self.assertIn("git remote set-url origin https://github.com/acme/store", shown)
        self.env["FAKE_GIT_REMOTES"] = "boutique=git@github.com:acme/store.git"
        self.assertFalse(self.access()["origin_outdated"])

    def test_a_transferred_repository_is_told(self):
        for tell in (self.refresh, self.token):
            with self.subTest(tell=tell.__name__):
                if not self.links():
                    self.installed()
                self.github.granted[APPS[ACME]][0]["owner"] = {"id": 99, "login": "someone"}
                tell()
                access = self.access()
                self.assertEqual((access["state"], access["cause"], access["repository"]),
                                 ("lost", "transferred", "acme/shop"))
                self.github.granted[APPS[ACME]][0]["owner"] = ACCOUNTS[ACME]
                tell()
                self.assertEqual(self.access()["state"], "active")

    def test_a_repository_created_again_under_the_same_name_inherits_nothing(self):
        number = self.installed()
        self.github.granted[APPS[ACME]][0]["id"] = number + 1
        self.refresh()
        self.assertEqual(self.access()["cause"], "repository")
        self.assertEqual((self.token().returncode, self.token().stdout), (1, ""))

    def test_a_pulse_without_access_fails_before_it_starts_and_its_pulsar_stays(self):
        self.installed()
        (self.home / "pulses").mkdir(exist_ok=True)
        self.assertEqual(self.nebula("pulsar", "create", "boutique", "nightly", "--shell", "true", "--schedule",
                                     "daily").returncode, 0)
        self.github.granted[APPS[ACME]].clear()
        self.assertEqual(self.nebula("pulse", "run", "boutique", "nightly").returncode, 1)
        report = json.loads(self.nebula("pulse", "list", "--json").stdout)["pulses"][0]
        report = json.loads(self.nebula("pulse", "show", report["id"], "--json").stdout)
        self.assertEqual((report["status"], report["exit_code"]), ("failure", None))
        self.assertIn("no longer reaches", report["output"])
        self.assertEqual([call for call in self.calls() if call.startswith("docker run") and "nebula-nightly" in call], [])
        pulsar = json.loads(self.nebula("pulsar", "list", "--json").stdout)["pulsars"][0]
        self.assertTrue(pulsar["enabled"])

    def test_a_pulsar_that_may_modify_is_refused_on_a_connection_that_reads(self):
        self.installed()
        create = ("pulsar", "create", "boutique", "nightly", "--shell", "true", "--schedule", "daily")
        self.change_installation(permissions={"contents": "read", "pull_requests": "read", "metadata": "read"})
        self.refresh()
        result = self.nebula(*create, "--modify")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot write on the repository of boutique (contents, pull_requests)", result.stderr)
        self.assertEqual(self.nebula(*create).returncode, 0)
        self.assertEqual(self.nebula("pulsar", "edit", "boutique", "nightly", "--modify").returncode, 1)
        # Made while it could write: its Pulse follows what GitHub gives now.
        self.change_installation(permissions=CONTRIBUTE)
        self.refresh()
        self.assertEqual(self.nebula("pulsar", "edit", "boutique", "nightly", "--modify").returncode, 0)
        self.change_installation(permissions={"contents": "write", "pull_requests": "read"})
        self.assertEqual(self.nebula("pulse", "run", "boutique", "nightly").returncode, 1)
        report = json.loads(self.nebula("pulse", "list", "--json").stdout)["pulses"][0]
        self.assertIn("(pull_requests)", json.loads(self.nebula("pulse", "show", report["id"], "--json").stdout)["output"])

    # --- the repositories of Nebula itself --------------------------------------

    def test_never_installs_the_repositories_of_nebula_itself(self):
        for name in ("nebula-forge", "nebula-config"):
            with self.subTest(name=name):
                self.grant(name)
                entry = self.listed()[1][f"acme/{name}"]
                self.assertEqual(entry["status"], "forbidden")
                self.assertIn("never a Proto", entry["reason"])
                self.assertFalse(self.plan("x", f"acme/{name}")["installable"])
                result = self.install("x", None, f"--repository=acme/{name}")
                self.assertEqual(result.returncode, 1)
                self.assertIn("never a Proto", result.stderr)
        self.assertEqual([call for call in self.calls() if call.startswith("gh ")], [])
        self.assertFalse((self.protos / "x").exists())

    def test_never_gives_a_token_of_the_repositories_of_nebula_itself(self):
        # Linked before it was forbidden, or renamed since.
        self.grant("shop")
        self.assertEqual(self.install("boutique", None, "--repository=acme/shop").returncode, 0)
        self.github.granted[APPS[ACME]][0]["name"] = "nebula-config"
        result = self.nebula("github", "token", "boutique", "--json")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("no token of acme/nebula-config", result.stderr)
        # In the organization of the Protos too, even when the token does not say what it reaches.
        text = pathlib.Path(self.env["NEBULA_CONFIG"]).read_text().replace(FORGE, f"{ORG}/forge")
        pathlib.Path(self.env["NEBULA_CONFIG"]).write_text(text)
        self.add_proto("forge")
        self.link("forge")
        for described in (True, False):
            self.github.describes = described
            result = self.nebula("github", "token", "forge")
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            self.assertIn(f"no token of {ORG}/forge", result.stderr)
        self.assertNotIn("ghs_", result.stderr)

    def test_never_reads_skills_nor_answers_git_for_the_repositories_of_nebula_itself(self):
        text = pathlib.Path(self.env["NEBULA_CONFIG"]).read_text().replace(FORGE, f"{ORG}/forge")
        pathlib.Path(self.env["NEBULA_CONFIG"]).write_text(text)
        self.grant("nebula-config")
        # Of a connected account, and of the organization, whose token reads all of it.
        for repository in (CONFIG, f"{ORG}/forge"):
            with self.subTest(repository=repository):
                result = self.nebula("skill", "inspect", f"https://github.com/{repository}")
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"no token of {repository}", result.stderr)
                result = subprocess.run([sys.executable, cli_tests.CLI, "github", "credential", "get"],
                                        input=f"protocol=https\nhost=github.com\npath={repository}.git\n",
                                        capture_output=True, text=True, cwd=self.root, env=self.env)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn(f"no token of {repository}", result.stderr)
        self.assertEqual([call for call in self.calls() if call.startswith("gh ")], [])


if __name__ == "__main__":
    unittest.main()
