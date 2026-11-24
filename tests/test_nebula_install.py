"""Tests of nebula proto repositories and nebula proto install (spec #174, ticket #176), with the fake executables and
the fake API of GitHub of test_nebula_cli.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import json
import os
import pathlib
import subprocess
import sys
import unittest

# The module, never its classes by name: the loader would run its tests a second time here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_nebula_cli as cli_tests  # noqa: E402

ORG = cli_tests.ORG
INSTALL_INCOMPLETE_STATUS = 7
STEPS = ["clone", "folder", "trust", "env", "mcp-tokens", "mcp-servers", "session", "memory-limit", "compose", "previews",
         "pulsars", "privileged"]


def repository(name, archived=False):
    return {"id": cli_tests.repository_id(name), "name": name, "owner": {"login": ORG}, "html_url": f"https://github.com/{ORG}/{name}", "private": True,
            "archived": archived, "default_branch": "main", "description": f"The {name}"}


class NebulaInstallTest(unittest.TestCase):
    setUp = cli_tests.NebulaCliTest.setUp
    nebula = cli_tests.NebulaCliTest.nebula
    calls = cli_tests.NebulaCliTest.calls
    raw_calls = cli_tests.NebulaCliTest.raw_calls
    gh_tokens = cli_tests.NebulaCliTest.gh_tokens
    claude_config = cli_tests.NebulaCliTest.claude_config
    add_proto = cli_tests.NebulaCliTest.add_proto
    links = cli_tests.NebulaCliTest.links
    link = cli_tests.NebulaCliTest.link
    add_skill_source = cli_tests.NebulaCliTest.add_skill_source
    skill_file = staticmethod(cli_tests.NebulaCliTest.skill_file)
    open_activity = cli_tests.NebulaCliTest.open_activity
    activity_entries = cli_tests.NebulaCliTest.activity_entries

    def add_repository(self, name, files=None, archived=False):
        """A repository of the organization: known to the API of GitHub, and cloned from a bare repository."""
        self.github.repositories.append(repository(name, archived))
        return self.add_skill_source(f"{ORG}/{name}", files or {"README.md": f"# {name}\n"})

    def add_warden_socket(self, name):
        """The socket of Docker the warden opens for the Proto once its folder exists: its compose file starts through it."""
        socket = self.runtime / "nebula-warden" / name / "docker.sock"
        socket.parent.mkdir(parents=True, exist_ok=True)
        socket.touch()

    def install(self, name, selection=None, *options, **env):
        text = "" if selection is None else json.dumps(selection)
        return subprocess.run([sys.executable, cli_tests.CLI, "proto", "install", name, "--accept", "--json", *options],
                              input=text, capture_output=True, text=True, cwd=self.root, env={**self.env, **env})

    def plan(self, name):
        result = self.nebula("proto", "install", name, "--plan", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def statuses(self, result):
        return {step["name"]: step["status"] for step in json.loads(result.stdout)["steps"]}

    def install_file(self, name):
        return self.home / ".config/nebula/installs" / f"{name}.json"

    def no_temporary_left(self):
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    # --- nebula proto repositories --------------------------------------------

    def test_lists_the_repositories_with_their_status_without_reading_them(self):
        for name in ("shop", "Bad_Name", "nursery", "admin", "blog", "web", "dusty"):
            self.github.repositories.append(repository(name, archived=name == "dusty"))
        self.add_proto("blog", override="""\
            services:
              app:
                labels:
                  - "traefik.http.routers.blog-app.rule=Host(`web.example.com`)"
            """)

        result = self.nebula("proto", "repositories", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = json.loads(result.stdout)
        self.assertEqual(listed["organization"], ORG)
        entries = {entry["name"]: entry for entry in listed["repositories"]}
        self.assertEqual([entry["name"] for entry in listed["repositories"]], sorted(entries))
        self.assertEqual({name: entry["status"] for name, entry in entries.items()}, {
            "shop": "installable", "Bad_Name": "invalid", "nursery": "invalid", "admin": "invalid", "blog": "proto",
            "web": "invalid", "dusty": "archived",
        })
        self.assertIsNone(entries["shop"]["reason"])
        self.assertIn("rename the repository on GitHub", entries["Bad_Name"]["reason"])
        self.assertIn("reserved", entries["nursery"]["reason"])
        self.assertIn("rename the repository on GitHub", entries["nursery"]["reason"])
        self.assertIn("subdomain of a Preview of blog", entries["web"]["reason"])
        self.assertIn("already a Proto", entries["blog"]["reason"])
        self.assertIn("unarchive it on GitHub", entries["dusty"]["reason"])
        self.assertEqual(entries["shop"]["url"], f"https://github.com/{ORG}/shop")
        self.assertIsNone(entries["blog"]["install"])

        # Read on the API alone, with a token that reads: nothing cloned.
        self.assertEqual([call for call in self.calls() if call.startswith("gh ")], [])
        self.assertEqual(self.github.token_requests(), [{"permissions": {"contents": "read"}}])

    def test_reads_every_page_of_the_repositories(self):
        self.github.repositories += [repository(f"proto-{index:03}") for index in range(150)]
        result = self.nebula("proto", "repositories", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["repositories"]), 150)
        pages = [path for method, path, _, _ in self.github.requests if path.startswith("/installation/repositories")]
        self.assertEqual(pages, ["/installation/repositories?per_page=100&page=1",
                                 "/installation/repositories?per_page=100&page=2"])

    def test_lists_them_for_a_terminal(self):
        self.github.repositories += [repository("shop"), repository("Bad_Name")]
        result = self.nebula("proto", "repositories")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("installable", result.stdout)
        self.assertIn("rename the repository on GitHub", result.stdout)

    # --- nebula proto install --plan ------------------------------------------

    def test_plan_tells_what_the_repository_brings(self):
        settings = {
            "hooks": {"PostToolUse": [{"matcher": "Edit|Write", "hooks": [{"type": "command", "command": "npm run lint"}]}],
                      "SessionStart": [{"hooks": [{"type": "command", "command": "./setup.sh"}]}]},
            "enabledPlugins": {"tdd@skills": True, "old@skills": False},
            "extraKnownMarketplaces": {"skills": {"source": {"source": "github", "repo": "mattpocock/skills"}}},
        }
        mcp = {"mcpServers": {
            "linear": {"type": "http", "url": "https://mcp.linear.app/mcp",
                       "headers": {"Authorization": "Bearer ${NEBULA_MCP_LINEAR}"}},
            "local": {"command": "npx", "args": ["some-server"]},
        }}
        commit = self.add_repository("shop", {
            "CLAUDE.md": "# Shop\n",
            ".claude/settings.json": json.dumps(settings),
            ".mcp.json": json.dumps(mcp),
            ".claude/skills/tdd/SKILL.md": self.skill_file("tdd", "Test first."),
            ".claude/skills/notes.md": "Not a Skill.\n",
        })

        plan = self.plan("shop")
        self.assertTrue(plan["installable"])
        self.assertEqual(plan["status"], "installable")
        self.assertEqual(plan["repository"], f"{ORG}/shop")
        self.assertEqual(plan["commit"], commit)
        self.assertEqual(plan["steps"], STEPS)
        self.assertEqual(plan["selection"], {"mcp_servers": [], "blueprint": True, "env": {}, "mcp_tokens": {},
                                             "memory_max": True, "previews": True, "pulsars": []})
        self.assertEqual(plan["claude_md"], {"path": "CLAUDE.md", "url": f"https://github.com/{ORG}/shop/blob/{commit}/CLAUDE.md"})
        self.assertEqual(plan["hooks"], [
            {"file": ".claude/settings.json", "event": "PostToolUse", "matcher": "Edit|Write", "type": "command",
             "command": "npm run lint"},
            {"file": ".claude/settings.json", "event": "SessionStart", "matcher": None, "type": "command",
             "command": "./setup.sh"},
        ])
        self.assertEqual([(plugin["plugin"], plugin["enabled"]) for plugin in plan["plugins"]],
                         [("old@skills", False), ("tdd@skills", True)])
        self.assertEqual([(entry["name"], entry["repository"]) for entry in plan["marketplaces"]],
                         [("skills", "mattpocock/skills")])
        self.assertEqual([(server["name"], server["variables"], server["error"]) for server in plan["mcp_servers"]],
                         [("linear", ["NEBULA_MCP_LINEAR"], None), ("local", [], None)])
        self.assertEqual([(skill["name"], skill["path"]) for skill in plan["skills"]], [("tdd", ".claude/skills/tdd")])
        self.assertEqual(plan["errors"], [])

        # Read in a throwaway clone, with a token that reads: nothing installed, nothing left.
        self.assertFalse((self.protos / "shop").exists())
        self.no_temporary_left()
        self.assertEqual(self.github.token_requests(), [{"permissions": {"contents": "read"}}])
        self.assertFalse(any("POST" in call for call in self.calls()))

    def test_plan_of_a_bare_repository_brings_nothing(self):
        self.add_repository("shop")
        plan = self.plan("shop")
        self.assertTrue(plan["installable"])
        self.assertEqual((plan["claude_md"], plan["hooks"], plan["plugins"], plan["mcp_servers"], plan["skills"]),
                         (None, [], [], [], []))

    def test_plan_tells_what_it_cannot_read_and_never_follows_a_link(self):
        self.add_repository("shop", {".mcp.json": "{not json", "README.md": "x\n"})
        work = self.root / "sources" / ORG / "shop"
        os.makedirs(work / ".claude")
        os.symlink("/etc/passwd", work / "CLAUDE.md")
        os.symlink("/etc/hosts", work / ".claude/settings.json")
        self.add_skill_source(f"{ORG}/shop", {})

        plan = self.plan("shop")
        self.assertIsNone(plan["claude_md"])
        self.assertTrue(any(".mcp.json is no JSON" in error for error in plan["errors"]))
        self.assertTrue(any("CLAUDE.md is a symbolic link" in error for error in plan["errors"]))
        self.assertTrue(any(".claude/settings.json is a symbolic link" in error for error in plan["errors"]))
        self.assertNotIn("root:", json.dumps(plan))

    def test_plan_of_a_repository_that_cannot_be_installed_reads_nothing(self):
        self.add_repository("blog")
        self.add_proto("blog")
        plan = self.plan("blog")
        self.assertFalse(plan["installable"])
        self.assertEqual(plan["status"], "proto")
        self.assertIsNone(plan["commit"])
        self.assertEqual([call for call in self.calls() if call.startswith("gh ")], [])

    def test_plan_refuses_a_repository_out_of_the_organization(self):
        result = self.nebula("proto", "install", "ghost", "--plan", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"no repository {ORG}/ghost", result.stderr)
        self.assertIn("never creates nor forks", result.stderr)

    # --- nebula proto install --accept ----------------------------------------

    def test_installs_the_existing_repository_as_a_proto(self):
        self.open_activity()
        self.add_repository("shop", {".mcp.json": json.dumps({"mcpServers": {
            "linear": {"type": "http", "url": "https://mcp.linear.app/mcp"},
            "unknown": {"command": "npx", "args": ["unknown-server"]},
        }}), ".claude/settings.json": json.dumps({"enableAllProjectMcpServers": True})})

        result = self.install("shop", {"mcp_servers": ["linear"]})
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertTrue(answer["complete"])
        self.assertEqual(answer["repository"], f"{ORG}/shop")
        self.assertEqual([(step["name"], step["status"]) for step in answer["steps"]], [(step, "done") for step in STEPS])
        self.assertTrue(all(step["message"] for step in answer["steps"]))

        folder = self.protos / "shop"
        calls = self.calls()
        # The existing repository, cloned with a token that reads: none created nor renamed.
        self.assertIn(f"gh repo clone {ORG}/shop {folder}", calls)
        self.assertFalse(any("POST" in call or "repos" in call.split(" ")[1:2] for call in calls if call.startswith("gh ")))
        self.assertNotIn({"permissions": {"administration": "write", "contents": "read"}}, self.github.token_requests())
        self.assertTrue((folder / ".mcp.json").is_file())
        self.assertTrue(self.claude_config()["projects"][os.path.realpath(folder)]["hasTrustDialogAccepted"])
        self.assertLess(calls.index(f"gh repo clone {ORG}/shop {folder}"),
                        calls.index("systemctl --user enable --now claude-rc@shop.service"))

        # Only the ticked server is approved, whatever the repository says; never committed.
        approval = json.loads((folder / ".claude/settings.local.json").read_text())
        self.assertEqual(approval["enabledMcpjsonServers"], ["linear"])
        self.assertEqual(approval["disabledMcpjsonServers"], ["unknown"])
        self.assertFalse(approval["enableAllProjectMcpServers"])
        self.assertIn("/.claude/settings.local.json", (folder / ".git/info/exclude").read_text())

        self.assertEqual([(entry["action"], entry["proto"], entry["origin"], entry["result"])
                          for entry in self.activity_entries()],
                         [(f"install-{step}", "shop", "blueprint", "succeeded") for step in STEPS])
        self.assertTrue(json.loads(self.install_file("shop").read_text())["steps"])

        # Listed as a Proto, with its installation.
        self.github.repositories[0]["name"] = "shop"
        listed = json.loads(self.nebula("proto", "repositories", "--json").stdout)["repositories"][0]
        self.assertEqual(listed["status"], "proto")
        self.assertTrue(listed["install"]["complete"])

    def test_links_the_proto_installed_to_its_repository(self):
        self.add_repository("shop")
        self.assertEqual(self.install("shop").returncode, 0)
        self.assertEqual(self.links(), {"shop": {"connection": "organization",
                                                 "repository_id": cli_tests.repository_id("shop")}})

    def test_links_the_proto_when_the_clone_step_runs_again(self):
        self.add_repository("shop")
        # A folder in place of the lock of the links, once the Proto is cloned: its link cannot be written.
        lock = pathlib.Path(f"{self.links_file}.lock")
        result = self.install("shop", FAKE_GH_CLONED_RUNS=f"rm -f {lock}; mkdir {lock}")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS, result.stderr)
        self.assertEqual(self.statuses(result)["clone"], "failed")
        self.assertEqual(self.links(), {})
        lock.rmdir()
        retried = self.install("shop", None, "--retry", "clone")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(list(self.links()), ["shop"])

    def test_never_installs_a_repository_linked_to_a_proto_under_another_name(self):
        # Renamed on GitHub since: the same repository.
        self.add_proto("old")
        self.link("old", "shop")
        self.add_repository("shop")
        listed = json.loads(self.nebula("proto", "repositories", "--json").stdout)["repositories"][0]
        self.assertEqual(listed["status"], "proto")
        self.assertIn("the repository of the Proto old", listed["reason"])
        self.assertFalse(self.plan("shop")["installable"])
        result = self.install("shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the repository of the Proto old", result.stderr)
        self.assertFalse((self.protos / "shop").exists())
        self.assertEqual(list(self.links()), ["old"])

    def test_installs_again_the_repository_of_a_proto_removed_by_hand(self):
        self.add_repository("shop")
        self.link("old", "shop")
        self.assertEqual(self.install("shop").returncode, 0)
        self.assertEqual(list(self.links()), ["shop"])

    def test_approves_no_server_unless_ticked(self):
        self.add_repository("shop", {".mcp.json": json.dumps({"mcpServers": {"local": {"command": "npx"}}})})
        result = self.install("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        approval = json.loads((self.protos / "shop/.claude/settings.local.json").read_text())
        self.assertEqual((approval["enabledMcpjsonServers"], approval["disabledMcpjsonServers"]), ([], ["local"]))

        # Approved later from the Observatory, a server is no longer disabled.
        show = json.loads(self.nebula("config", "mcp", "show", "--proto", "shop").stdout)
        result = subprocess.run([sys.executable, cli_tests.CLI, "config", "mcp", "set", "local", "--proto", "shop",
                                 "--expect", show["sha256"]],
                                input=json.dumps({"server": {"command": "npx"}}), capture_output=True, text=True,
                                cwd=self.root, env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        approval = json.loads((self.protos / "shop/.claude/settings.local.json").read_text())
        self.assertEqual((approval["enabledMcpjsonServers"], approval["disabledMcpjsonServers"]), (["local"], []))

    def test_never_writes_the_approval_through_a_link_of_the_repository(self):
        outside = self.root / "outside"
        outside.mkdir()
        self.add_repository("shop", {".mcp.json": json.dumps({"mcpServers": {"linear": {"command": "npx"}}})})
        os.symlink(outside, self.root / "sources" / ORG / "shop" / ".claude")
        self.add_skill_source(f"{ORG}/shop", {})

        result = self.install("shop", {"mcp_servers": ["linear"]})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS, result.stderr)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual(steps["mcp-servers"]["status"], "failed")
        self.assertIn("is not a plain folder", steps["mcp-servers"]["error"])
        self.assertEqual(steps["session"]["status"], "skipped")
        self.assertEqual(list(outside.iterdir()), [])
        # Written through the throwaway container, never by nebula itself.
        self.assertTrue(any(call.startswith("docker run") and "--network none" in call for call in self.calls()))

    def test_never_writes_the_exclusions_of_git_through_a_link(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "exclude").write_text("kept\n")
        self.add_repository("shop", {".mcp.json": json.dumps({"mcpServers": {"linear": {"command": "npx"}}})})
        result = self.install("shop", {"mcp_servers": ["linaer"]})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS, result.stderr)
        info = self.protos / "shop/.git/info"
        for path in sorted(info.iterdir(), reverse=True):
            path.unlink()
        info.rmdir()
        os.symlink(outside, info)

        retried = self.install("shop", {"mcp_servers": ["linear"]}, "--retry", "mcp-servers")
        self.assertEqual(retried.returncode, INSTALL_INCOMPLETE_STATUS, retried.stderr)
        steps = {step["name"]: step for step in json.loads(retried.stdout)["steps"]}
        self.assertIn(".git/info is a symbolic link", steps["mcp-servers"]["error"])
        self.assertEqual((outside / "exclude").read_text(), "kept\n")
        self.assertFalse((self.protos / "shop/.claude/settings.local.json").exists())

    def test_a_failed_step_leaves_the_proto_created_and_runs_again(self):
        self.open_activity()
        self.add_repository("shop")
        result = self.install("shop", {}, FAKE_SYSTEMCTL_FAILS="Unit claude-rc@shop.service failed")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS, result.stderr)
        self.assertEqual(self.statuses(result), {**{step: "done" for step in STEPS}, "session": "failed"})
        self.assertIn("--retry session", result.stderr)
        self.assertTrue((self.protos / "shop/.git").exists())
        session = [entry for entry in self.activity_entries() if entry["action"] == "install-session"][-1]
        self.assertEqual(session["result"], "failed")
        self.assertIn("could not start the Claude session", session["error"])

        # Installed again, it is a Proto already.
        again = self.install("shop", {})
        self.assertEqual(again.returncode, 1)
        self.assertIn("already a Proto", again.stderr)

        retried = self.install("shop", None, "--retry", "session")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(self.statuses(retried), {step: "done" for step in STEPS})
        self.assertEqual(self.calls().count(f"gh repo clone {ORG}/shop {self.protos / 'shop'}"), 1)
        self.assertEqual([entry["action"] for entry in self.activity_entries()][-1], "install-session")
        self.assertEqual(self.activity_entries()[-1]["result"], "succeeded")

        done = self.install("shop", None, "--retry", "session")
        self.assertEqual(done.returncode, 1)
        self.assertIn("is done", done.stderr)

    def test_a_step_that_waits_for_a_failed_one_runs_once_it_is_done(self):
        self.add_repository("shop", {".mcp.json": json.dumps({"mcpServers": {"linear": {"command": "npx"}}})})
        result = self.install("shop", {"mcp_servers": ["linaer"]})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual(steps["mcp-servers"]["status"], "failed")
        self.assertIn("no MCP server linaer", steps["mcp-servers"]["error"])
        self.assertEqual((steps["session"]["status"], steps["session"]["error"]), ("skipped", "waits for the step mcp-servers"))
        self.assertNotIn("systemctl --user enable --now claude-rc@shop.service", self.calls())

        # The selection given again, the step runs, and the session after it.
        retried = self.install("shop", {"mcp_servers": ["linear"]}, "--retry", "mcp-servers")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(self.statuses(retried), {step: "done" for step in STEPS})
        self.assertIn("systemctl --user enable --now claude-rc@shop.service", self.calls())
        self.assertEqual(json.loads(self.install_file("shop").read_text())["selection"],
                         {"mcp_servers": ["linear"], "blueprint": True, "memory_max": True, "previews": True,
                          "pulsars": []})

    def test_a_failed_clone_installs_nothing(self):
        self.github.repositories.append(repository("shop"))
        result = self.install("shop", FAKE_GH_CLONE_FAILS="fatal: unable to access GitHub")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        self.assertEqual(self.statuses(result), {"clone": "failed", **{step: "skipped" for step in STEPS[1:]}})
        self.assertIn("nothing of shop was installed", result.stderr)
        self.assertFalse((self.protos / "shop").exists())
        self.assertFalse(self.install_file("shop").exists())
        retried = self.install("shop", None, "--retry", "clone")
        self.assertIn("no installation of shop to take up", retried.stderr)

    def test_refuses_what_cannot_be_installed(self):
        for name in ("Bad_Name", "nursery", "dusty"):
            self.add_repository(name, archived=name == "dusty")
            result = self.install(name)
            self.assertEqual(result.returncode, 1)
            self.assertIn("cannot install", result.stderr)
        self.assertFalse(any(self.protos.iterdir()))

    def test_refuses_a_selection_it_does_not_know(self):
        self.add_repository("shop")
        for selection, message in (({"guests": ["a@example.com"]}, "unknown key guests"),
                                   ({"mcp_servers": "linear"}, "JSON array")):
            result = self.install("shop", selection)
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)
        self.assertFalse((self.protos / "shop").exists())

    def test_deleting_the_proto_forgets_its_installation(self):
        self.add_repository("shop")
        self.assertEqual(self.install("shop").returncode, 0)
        self.assertTrue(self.install_file("shop").exists())
        result = self.nebula("proto", "delete", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.install_file("shop").exists())
        # Its repository stays: installed again.
        self.assertEqual(self.install("shop").returncode, 0)

    def test_progress_tells_the_installation_as_saved_after_each_step(self):
        # None before an installation, nor for a name that is no Proto: and GitHub is never asked.
        result = self.nebula("proto", "install", "shop", "--progress", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(json.loads(result.stdout))
        self.assertIn("No installation of shop", self.nebula("proto", "install", "shop", "--progress").stdout)

        self.add_repository("shop")
        failed = self.install("shop", {}, FAKE_SYSTEMCTL_FAILS="Unit claude-rc@shop.service failed")
        self.assertEqual(failed.returncode, INSTALL_INCOMPLETE_STATUS, failed.stderr)
        calls = len(self.calls())
        progress = self.nebula("proto", "install", "shop", "--progress", "--json")
        self.assertEqual(progress.returncode, 0, progress.stderr)
        self.assertEqual(json.loads(progress.stdout), json.loads(failed.stdout))
        self.assertEqual(len(self.calls()), calls)
        table = self.nebula("proto", "install", "shop", "--progress")
        self.assertIn("session", table.stdout)
        self.assertIn("failed", table.stdout)

    def test_retry_needs_accept(self):
        for mode in ("--plan", "--progress"):
            result = self.nebula("proto", "install", "shop", mode, "--retry", "session")
            self.assertEqual(result.returncode, 1)
            self.assertIn("--retry goes with --accept", result.stderr)


    # --- nebula proto install with a Blueprint (ticket #179) ------------------

    BLUEPRINT = """\
version: 1
env:
  - name: DATABASE_URL
    description: Where the database is
  - name: SECRET_KEY
    generate: true
  - name: PORT
    default: "3000"
mcp_tokens:
  - name: NEBULA_MCP_LINEAR
    description: A key of Linear
previews:
  - service: web
    port: 3000
"""
    MCP = json.dumps({"mcpServers": {
        "linear": {"type": "http", "url": "https://mcp.linear.app/mcp",
                   "headers": {"Authorization": "Bearer ${NEBULA_MCP_LINEAR}"}},
    }})
    SECRET = "s3cr3t-database-url-value"
    TOKEN = "lin_api_secret_token_value"

    def add_blueprint_repository(self, name="shop", blueprint=None, **files):
        self.add_warden_socket(name)
        return self.add_repository(name, {"nebula.blueprint.yml": self.BLUEPRINT if blueprint is None else blueprint,
                                          ".mcp.json": self.MCP, "docker-compose.yml": "services:\n  web: {}\n",
                                          **files})

    def assertNoSecret(self, *texts):
        for text in texts:
            for secret in (self.SECRET, self.TOKEN):
                self.assertNotIn(secret, text)

    def test_plan_reads_and_checks_the_blueprint(self):
        commit = self.add_blueprint_repository()
        self.mcp_tokens.parent.mkdir(parents=True, exist_ok=True)
        self.mcp_tokens.write_text('NEBULA_MCP_OTHER="global"\n')
        plan = self.plan("shop")
        blueprint = plan["blueprint"]
        self.assertEqual(blueprint["path"], "nebula.blueprint.yml")
        self.assertEqual(blueprint["url"], f"https://github.com/{ORG}/shop/blob/{commit}/nebula.blueprint.yml")
        check = blueprint["check"]
        self.assertTrue(check["valid"], check["errors"])
        self.assertEqual([(variable["name"], variable["mode"], variable["default"]) for variable in check["blueprint"]["env"]],
                         [("DATABASE_URL", "provide", None), ("SECRET_KEY", "generate", None), ("PORT", "default", "3000")])
        self.assertEqual(plan["mcp_tokens"], [{"name": "NEBULA_MCP_LINEAR", "description": "A key of Linear",
                                               "servers": ["linear"], "global": False}])
        self.assertEqual(plan["selection"], {"mcp_servers": [], "blueprint": True, "env": {}, "mcp_tokens": {},
                                             "memory_max": True, "previews": True, "pulsars": []})
        # The services of the compose file read in the throwaway clone, never interpolated: it has no .env.
        self.assertTrue(any(call.startswith("docker compose config --no-interpolate") for call in self.calls()))
        self.no_temporary_left()

        text = self.nebula("proto", "install", "shop", "--plan")
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("Blueprint:", text.stdout)
        self.assertIn("Variable DATABASE_URL: to give on stdin", text.stdout)
        self.assertIn("MCP token NEBULA_MCP_LINEAR: for linear", text.stdout)

    def test_plan_explains_an_invalid_blueprint(self):
        self.add_blueprint_repository(blueprint="version: 1\npreviews:\n  - service: api\n")
        check = self.plan("shop")["blueprint"]["check"]
        self.assertFalse(check["valid"])
        self.assertIsNone(check["blueprint"])
        self.assertEqual(check["errors"][0]["key"], "previews[0].service")
        self.assertIn("api", check["errors"][0]["message"])

        self.add_skill_source(f"{ORG}/shop", {"nebula.blueprint.yml": "version: 1\nenv: [oops\n"})
        check = self.plan("shop")["blueprint"]["check"]
        self.assertFalse(check["valid"])
        self.assertIsNotNone(check["errors"][0]["line"])

    def test_plan_signals_an_unknown_key_and_a_newer_version(self):
        self.add_blueprint_repository(blueprint="version: 2\nguests:\n  - a@example.com\nenv:\n  - name: SECRET_KEY\n"
                                                "    generate: true\n")
        check = self.plan("shop")["blueprint"]["check"]
        self.assertTrue(check["valid"], check["errors"])
        self.assertTrue(check["newer"])
        self.assertEqual([ignored["key"] for ignored in check["ignored"]], ["guests"])

    def test_plan_without_a_blueprint_and_with_a_link_for_one(self):
        self.add_repository("shop")
        self.assertIsNone(self.plan("shop")["blueprint"])
        self.assertEqual(self.plan("shop")["mcp_tokens"], [])

        work = self.root / "sources" / ORG / "shop"
        os.symlink("/etc/passwd", work / "nebula.blueprint.yml")
        self.add_skill_source(f"{ORG}/shop", {})
        check = self.plan("shop")["blueprint"]["check"]
        self.assertFalse(check["valid"])
        self.assertIn("symbolic link", check["errors"][0]["message"])

    def test_installs_the_variables_and_the_tokens_of_its_blueprint_never_showing_a_value(self):
        self.open_activity()
        self.add_blueprint_repository(**{".env": "# Kept\nEXTRA=1\n"})
        result = self.install("shop", {"mcp_servers": ["linear"], "env": {"DATABASE_URL": self.SECRET},
                                       "mcp_tokens": {"NEBULA_MCP_LINEAR": self.TOKEN}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.statuses(result), {step: "done" for step in STEPS})

        folder = self.protos / "shop"
        env = (folder / ".env").read_text()
        self.assertIn("# Kept\nEXTRA=1\n", env)
        self.assertIn(f"DATABASE_URL={self.SECRET}\n", env)
        self.assertIn("PORT=3000\n", env)
        secret_key = [line for line in env.splitlines() if line.startswith("SECRET_KEY=")]
        self.assertEqual(len(secret_key), 1)
        self.assertRegex(secret_key[0], r"^SECRET_KEY=[A-Za-z0-9]{32}$")
        self.assertIn("/.env", (folder / ".git/info/exclude").read_text())

        # The token is the Proto's alone, never global.
        self.assertIn(f'NEBULA_MCP_LINEAR="{self.TOKEN}"', (self.mcp_proto_tokens / "shop.env").read_text())
        self.assertFalse(self.mcp_tokens.exists() and self.TOKEN in self.mcp_tokens.read_text())

        # Written before the session starts.
        calls = self.calls()
        steps = [step["name"] for step in json.loads(result.stdout)["steps"]]
        self.assertLess(steps.index("env"), steps.index("session"))
        self.assertIn("systemctl --user enable --now claude-rc@shop.service", calls)

        # No value in the arguments of a process, the output, Activity or the saved installation.
        self.assertNoSecret("\n".join(self.raw_calls()), result.stdout, result.stderr, json.dumps(self.activity_entries()),
                            self.install_file("shop").read_text())
        self.assertNotIn(secret_key[0].split("=", 1)[1], result.stdout + "\n".join(self.raw_calls()))
        saved = json.loads(self.install_file("shop").read_text())["selection"]
        self.assertEqual(saved, {"mcp_servers": ["linear"], "blueprint": True, "memory_max": True, "previews": True,
                                 "pulsars": []})
        self.assertEqual([entry["action"] for entry in self.activity_entries()], [f"install-{step}" for step in STEPS])

    def test_an_invalid_blueprint_is_installed_bare_once_asked(self):
        self.add_blueprint_repository(blueprint="version: 1\nenv:\n  - description: no name\n")
        result = self.install("shop")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual(steps["env"]["status"], "failed")
        self.assertIn("is invalid", steps["env"]["error"])
        self.assertIn('{"blueprint": false}', steps["env"]["error"])
        self.assertEqual(steps["session"]["status"], "skipped")

        retried = self.install("shop", {"blueprint": False}, "--retry", "env")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(self.statuses(retried), {step: "done" for step in STEPS})
        self.assertFalse((self.protos / "shop/.env").exists())

    def test_a_bare_installation_reads_no_blueprint(self):
        self.add_blueprint_repository()
        result = self.install("shop", {"blueprint": False})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.protos / "shop/.env").exists())

    def test_a_blueprint_with_an_unknown_key_installs_the_rest(self):
        self.add_blueprint_repository(blueprint="version: 2\nguests:\n  - a@example.com\nenv:\n  - name: SECRET_KEY\n"
                                                "    generate: true\n")
        result = self.install("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex((self.protos / "shop/.env").read_text(), r"SECRET_KEY=[A-Za-z0-9]{32}\n")

    def test_a_variable_to_provide_is_asked_again_never_saved(self):
        self.add_blueprint_repository()
        result = self.install("shop", {"mcp_tokens": {"NEBULA_MCP_LINEAR": self.TOKEN}})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual(steps["env"]["status"], "failed")
        self.assertIn("DATABASE_URL", steps["env"]["error"])
        self.assertEqual(steps["mcp-tokens"]["status"], "done")
        self.assertEqual(steps["session"]["status"], "skipped")
        self.assertFalse((self.protos / "shop/.env").exists())

        # Run again without the values: they were never saved, and the step says so.
        again = self.install("shop", None, "--retry", "env")
        self.assertEqual(again.returncode, INSTALL_INCOMPLETE_STATUS)
        self.assertIn("never saved", {step["name"]: step for step in json.loads(again.stdout)["steps"]}["env"]["error"])

        retried = self.install("shop", {"env": {"DATABASE_URL": self.SECRET}}, "--retry", "env")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(self.statuses(retried), {step: "done" for step in STEPS})
        self.assertIn(f"DATABASE_URL={self.SECRET}\n", (self.protos / "shop/.env").read_text())
        self.assertNoSecret(self.install_file("shop").read_text(), "\n".join(self.raw_calls()))

    def test_the_env_of_the_repository_never_stands_for_a_value_of_the_blueprint(self):
        committed = "DATABASE_URL=committed-url\nSECRET_KEY=committed-secret-key\nPORT=9999\n# Kept\nEXTRA=1\n"
        self.add_blueprint_repository(**{".env": committed})
        # A variable to provide is given in the selection, whatever the committed .env holds.
        result = self.install("shop", {})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        env_step = {step["name"]: step for step in json.loads(result.stdout)["steps"]}["env"]
        self.assertEqual(env_step["status"], "failed")
        self.assertIn("asks for the value of DATABASE_URL", env_step["error"])
        self.assertEqual((self.protos / "shop/.env").read_text(), committed)

        retried = self.install("shop", {"env": {"DATABASE_URL": self.SECRET}}, "--retry", "env")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        env = (self.protos / "shop/.env").read_text()
        self.assertIn(f"DATABASE_URL={self.SECRET}\n", env)
        # A generated variable is generated, a default one gets its default: never the committed value.
        self.assertNotIn("committed", env)
        self.assertRegex(env, r"SECRET_KEY=[A-Za-z0-9]{32}\n")
        self.assertIn("PORT=3000\n", env)
        # What the Blueprint does not declare stays as committed.
        self.assertIn("# Kept\nEXTRA=1\n", env)
        message = {step["name"]: step for step in json.loads(retried.stdout)["steps"]}["env"]["message"]
        self.assertIn("DATABASE_URL (given), SECRET_KEY (generated), PORT (default)", message)

    def test_a_given_value_for_a_generated_or_default_variable_is_written(self):
        self.add_blueprint_repository()
        result = self.install("shop", {"env": {"DATABASE_URL": "x", "SECRET_KEY": "chosen-key", "PORT": "8080"}})
        self.assertEqual(result.returncode, 0, result.stderr)
        env = (self.protos / "shop/.env").read_text()
        self.assertIn("SECRET_KEY=chosen-key\n", env)
        self.assertIn("PORT=8080\n", env)

    def test_masks_every_value_in_the_failure_of_a_step(self):
        self.open_activity()
        self.add_running_repository(blueprint=self.BLUEPRINT)
        failure = f"failed to start web: DATABASE_URL={self.SECRET} token={self.TOKEN}"
        result = self.install("shop", {"env": {"DATABASE_URL": self.SECRET}, "mcp_tokens": {"NEBULA_MCP_LINEAR": self.TOKEN}},
                              FAKE_COMPOSE_FAILS=failure)
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS, result.stderr)
        compose = {step["name"]: step for step in json.loads(result.stdout)["steps"]}["compose"]
        self.assertEqual(compose["status"], "failed")
        self.assertIn("DATABASE_URL=*** token=***", compose["error"])
        entries = self.activity_entries()
        self.assertTrue(any(entry["action"] == "install-compose" and "***" in entry["error"] for entry in entries))
        self.assertNoSecret(result.stdout, result.stderr, json.dumps(entries), self.install_file("shop").read_text())

        # A generated value too, and in a later run, which reads them from the .env of the Proto.
        generated = (self.protos / "shop/.env").read_text().split("SECRET_KEY=", 1)[1].split("\n", 1)[0]
        for run in range(2):
            with self.subTest(run=run):
                again = self.install("shop", None, "--retry", "compose",
                                     FAKE_COMPOSE_FAILS=f"failed: SECRET_KEY={generated} DATABASE_URL={self.SECRET}")
                self.assertEqual(again.returncode, INSTALL_INCOMPLETE_STATUS)
                self.assertIn("failed: SECRET_KEY=*** DATABASE_URL=***", again.stdout)
                for text in (again.stdout, again.stderr, json.dumps(self.activity_entries()),
                             self.install_file("shop").read_text()):
                    self.assertNotIn(generated, text)
                    self.assertNotIn(self.SECRET, text)

    def test_refuses_a_variable_or_a_token_nothing_declares(self):
        self.add_blueprint_repository()
        result = self.install("shop", {"env": {"DATABASE_URL": "x", "GHOST": "y"},
                                       "mcp_tokens": {"NEBULA_MCP_GHOST": self.TOKEN}})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertIn("declares no variable GHOST", steps["env"]["error"])
        self.assertIn("references the token NEBULA_MCP_GHOST", steps["mcp-tokens"]["error"])
        self.assertFalse((self.mcp_proto_tokens / "shop.env").exists())
        self.assertNoSecret(result.stdout, result.stderr)

    def test_refuses_a_value_that_cannot_be_kept_before_anything(self):
        self.add_blueprint_repository()
        for selection, message in (({"env": {"DATABASE_URL": f"{self.SECRET}\nX=1"}}, "line break"),
                                   ({"env": {"DATABASE_URL": 3}}, "must be a string"),
                                   ({"mcp_tokens": {"NEBULA_MCP_LINEAR": ""}}, "not empty"),
                                   ({"mcp_tokens": {"LINEAR": self.TOKEN}}, "invalid token name"),
                                   ({"blueprint": "yes"}, "true")):
            result = self.install("shop", selection)
            self.assertEqual(result.returncode, 1, selection)
            self.assertIn(message, result.stderr)
            self.assertNoSecret(result.stderr, result.stdout)
        self.assertFalse((self.protos / "shop").exists())

    def test_tokens_left_by_a_proto_of_the_same_name_are_forgotten(self):
        self.mcp_proto_tokens.mkdir(mode=0o700, parents=True)
        (self.mcp_proto_tokens / "shop.env").write_text('NEBULA_MCP_LINEAR="old"\n')
        self.add_blueprint_repository()
        result = self.install("shop", {"env": {"DATABASE_URL": "x"}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.mcp_proto_tokens / "shop.env").exists())
        message = {step["name"]: step for step in json.loads(result.stdout)["steps"]}["mcp-tokens"]["message"]
        self.assertIn("missing: NEBULA_MCP_LINEAR", message)

    # --- nebula proto install: ceiling, compose and Previews (ticket #180) ----

    RUNNING_BLUEPRINT = """\
version: 1
previews:
  - service: web
    port: 3000
  - service: api
    port: 8000
memory_max: 2G
"""

    def add_running_repository(self, name="shop", blueprint=None):
        """A repository whose Blueprint exposes two services of its compose file and suggests a ceiling of memory."""
        compose = json.dumps({"name": name, "services": {"web": {"image": "nginx"}, "api": {"image": "api"}}})
        return self.add_blueprint_repository(name, self.RUNNING_BLUEPRINT if blueprint is None else blueprint,
                                             **{"fake-compose.json": compose})

    def limits(self):
        path = self.home / ".config/nebula/limits.json"
        return json.loads(path.read_text())["memory"] if path.exists() else {}

    def override(self, name="shop"):
        path = self.protos / name / "compose.override.yml"
        return path.read_text() if path.exists() else ""

    def check(self, name, selection):
        result = subprocess.run([sys.executable, cli_tests.CLI, "proto", "install", name, "--check", "--json"],
                                input=json.dumps(selection), capture_output=True, text=True, cwd=self.root, env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_plan_suggests_the_previews_and_the_ceiling_and_signals_a_subdomain_taken(self):
        self.add_running_repository(blueprint=self.RUNNING_BLUEPRINT.replace(
            "    port: 8000\n", "    port: 8000\n    subdomain: blog\n"))
        self.add_proto("blog")
        plan = self.plan("shop")
        self.assertEqual(plan["steps"], STEPS)
        self.assertEqual(plan["previews"], [
            {"service": "web", "port": 3000, "subdomain": "shop", "after_proto": True, "subdomain_error": None},
            {"service": "api", "port": 8000, "subdomain": "blog", "after_proto": False,
             "subdomain_error": "'blog' is the name of the Proto blog, kept for its first Preview"},
        ])
        self.assertEqual((plan["memory_max"], plan["memory_max_error"], plan["domain"]), ("2G", None, "example.com"))
        text = self.nebula("proto", "install", "shop", "--plan").stdout
        self.assertIn("Preview of web, port 3000, on the subdomain shop\n", text)
        self.assertIn("the name of the Proto blog", text)
        self.assertIn("Ceiling of memory suggested: 2G", text)

        # A ceiling the server cannot give, and a reserved subdomain, the second Preview on <proto>-<service>.
        self.add_running_repository(blueprint="version: 1\npreviews:\n  - service: web\n    subdomain: admin\n"
                                              "  - service: api\nmemory_max: 64G\n")
        plan = self.plan("shop")
        self.assertIn("reserved", plan["previews"][0]["subdomain_error"])
        self.assertEqual((plan["previews"][1]["subdomain"], plan["previews"][1]["subdomain_error"]), ("shop-api", None))
        self.assertIn("more than the memory of the server", plan["memory_max_error"])

    def test_plan_of_a_repository_without_a_valid_blueprint_suggests_nothing(self):
        self.add_running_repository(blueprint="version: 1\npreviews:\n  - service: nope\n")
        plan = self.plan("shop")
        self.assertEqual((plan["previews"], plan["memory_max"], plan["memory_max_error"]), ([], None, None))

    def test_installs_its_ceiling_starts_its_compose_through_the_warden_and_exposes_its_previews(self):
        self.open_activity()
        self.add_running_repository()
        result = self.install("shop", {})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.statuses(result), {step: "done" for step in STEPS})
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertIn("2G", steps["memory-limit"]["message"])
        self.assertIn("https://shop.example.com", steps["previews"]["message"])
        self.assertIn("https://shop-api.example.com", steps["previews"]["message"])

        self.assertEqual(self.limits(), {"shop": 2 * 2**30})
        folder = self.protos / "shop"
        socket = self.runtime / "nebula-warden" / "shop" / "docker.sock"
        ups = [call for call in self.raw_calls() if call.startswith("docker compose up --detach @")]
        self.assertEqual(ups, [f"docker compose up --detach @ {os.path.realpath(folder)} via unix://{socket}"])
        override = self.override()
        self.assertIn("Host(`shop.example.com`)", override)
        self.assertIn("Host(`shop-api.example.com`)", override)
        self.assertIn("traefik.http.services.shop.loadbalancer.server.port=3000", override)
        self.assertIn("traefik.http.services.shop-api.loadbalancer.server.port=8000", override)
        self.assertIn("systemctl --user start --no-block nebula-guests-sync.service", self.calls())

        # The ceiling, then the compose file, then the Previews; each in Activity, with the origin blueprint.
        actions = [(entry["action"], entry["origin"]) for entry in self.activity_entries()]
        self.assertIn(("memory-limit", "blueprint"), actions)
        self.assertLess(actions.index(("memory-limit", "blueprint")), actions.index(("install-memory-limit", "blueprint")))
        self.assertEqual([action for action, _ in actions if action.startswith("install-")],
                         [f"install-{step}" for step in STEPS])

    def test_the_selection_changes_or_refuses_the_ceiling(self):
        self.add_running_repository()
        self.add_running_repository("blog")
        changed = self.install("shop", {"memory_max": "1G"})
        self.assertEqual(changed.returncode, 0, changed.stderr)
        refused = self.install("blog", {"memory_max": False})
        self.assertEqual(refused.returncode, 0, refused.stderr)
        self.assertEqual(self.limits(), {"shop": 2**30})
        self.assertIn("default ceiling", {step["name"]: step for step in json.loads(refused.stdout)["steps"]}
                      ["memory-limit"]["message"])

    def test_exposes_only_the_previews_ticked_on_the_subdomain_given(self):
        self.add_running_repository()
        result = self.install("shop", {
                                       "previews": [{"service": "api", "subdomain": "backend"}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        override = self.override()
        self.assertIn("Host(`backend.example.com`)", override)
        self.assertNotIn("Host(`shop.example.com`)", override)

        self.add_running_repository("blog")
        none = self.install("blog", {"previews": []})
        self.assertEqual(none.returncode, 0, none.stderr)
        self.assertEqual(self.override("blog"), "")
        self.assertIn("No Preview ticked", {step["name"]: step for step in json.loads(none.stdout)["steps"]}
                      ["previews"]["message"])

        self.add_running_repository("crm")
        ghost = self.install("crm", {"previews": [{"service": "db"}]})
        self.assertEqual(ghost.returncode, INSTALL_INCOMPLETE_STATUS)
        self.assertIn("declares no Preview of db", {step["name"]: step for step in json.loads(ghost.stdout)["steps"]}
                      ["previews"]["error"])

    def test_refuses_a_subdomain_or_a_ceiling_nebula_would_refuse_before_anything(self):
        self.add_running_repository()
        self.add_proto("blog")
        for selection, message in (
                ({"previews": [{"service": "web", "subdomain": "admin"}]}, "reserved"),
                ({"previews": [{"service": "web", "subdomain": "blog"}]}, "the Proto blog"),
                ({"previews": [{"service": "web", "subdomain": "Shop!"}]}, "invalid subdomain"),
                ({"previews": [{"service": "web", "subdomain": "x"}, {"service": "api", "subdomain": "x"}]},
                 "also the subdomain of the Preview of"),
                ({"previews": [{"service": "web"}, {"service": "web"}]}, "twice"),
                ({"previews": "web"}, "previews of the selection must be"),
                ({"memory_max": "64G"}, "more than the memory of the server"),
                ({"memory_max": "100M"}, "too little"),
                ({"memory_max": 4}, "memory_max of the selection must be")):
            result = self.install("shop", selection)
            self.assertEqual(result.returncode, 1, selection)
            self.assertIn(message, result.stderr)
        self.assertFalse((self.protos / "shop").exists())

    def test_check_tells_which_subdomain_and_ceiling_would_be_refused(self):
        self.add_proto("blog")
        checked = self.check("shop", {"previews": [{"service": "web", "subdomain": "blog"}, {"service": "api"},
                                                   {"service": "worker", "subdomain": "shop-worker"}],
                                      "memory_max": "64G", "env": {"SECRET": "never-printed"}})
        self.assertEqual(checked["proto"], "shop")
        self.assertEqual([(preview["service"], preview["subdomain"]) for preview in checked["previews"]],
                         [("web", "blog"), ("worker", "shop-worker")])
        self.assertIn("the Proto blog", checked["previews"][0]["subdomain_error"])
        self.assertIsNone(checked["previews"][1]["subdomain_error"])
        self.assertIn("more than the memory", checked["memory_max_error"])
        self.assertNotIn("never-printed", json.dumps(checked))
        self.assertEqual(self.check("shop", {})["previews"], [])
        self.assertIsNone(self.check("shop", {"memory_max": "1G"})["memory_max_error"])
        # Nothing read on GitHub, nothing written.
        self.assertEqual(self.github.requests, [])
        self.assertFalse((self.protos / "shop").exists())

    def test_a_failed_compose_leaves_the_proto_created_and_runs_again(self):
        self.open_activity()
        self.add_running_repository()
        result = self.install("shop", {}, FAKE_COMPOSE_FAILS="failed to build web")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual((steps["session"]["status"], steps["compose"]["status"], steps["previews"]["status"]),
                         ("done", "failed", "skipped"))
        self.assertIn("failed to build web", steps["compose"]["error"])
        self.assertEqual(steps["previews"]["error"], "waits for the step compose")
        self.assertIn("--retry compose", result.stderr)
        self.assertTrue((self.protos / "shop/.git").exists())
        self.assertEqual(self.override(), "")

        retried = self.install("shop", None, "--retry", "compose")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(self.statuses(retried), {step: "done" for step in STEPS})
        self.assertIn("Host(`shop.example.com`)", self.override())
        installs = [entry["action"] for entry in self.activity_entries() if entry["action"].startswith("install-")]
        self.assertEqual(installs[-2:], ["install-compose", "install-previews"])

    def test_a_failed_exposure_runs_again_on_another_subdomain(self):
        self.add_running_repository()
        self.add_proto("blog", override="""\
            services:
              app:
                labels:
                  - "traefik.http.routers.shop-api.rule=Host(`shop-api.example.com`)"
            """)
        result = self.install("shop", {})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual((steps["compose"]["status"], steps["previews"]["status"]), ("done", "failed"))
        self.assertIn("a Preview of blog", steps["previews"]["error"])
        self.assertIn("exposed: web on https://shop.example.com", steps["previews"]["error"])

        retried = self.install("shop", {"previews": [{"service": "web"}, {"service": "api", "subdomain": "shop-backend"}]},
                               "--retry", "previews")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        override = self.override()
        self.assertIn("Host(`shop.example.com`)", override)
        self.assertIn("Host(`shop-backend.example.com`)", override)
        self.assertEqual(json.loads(self.install_file("shop").read_text())["selection"]["previews"],
                         [{"service": "web", "subdomain": None}, {"service": "api", "subdomain": "shop-backend"}])

    def test_a_bare_installation_leaves_its_compose_stopped_and_exposes_nothing(self):
        self.add_running_repository()
        result = self.install("shop", {"blueprint": False})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(call.startswith("docker compose up") for call in self.calls()))
        self.assertEqual((self.override(), self.limits()), ("", {}))
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertIn("left stopped", steps["compose"]["message"])

    # --- nebula proto install: Pulsars and request of a Privileged Proto (ticket #181) --------------------------

    PULSARS_BLUEPRINT = """\
version: 1
pulsars:
  - name: nightly
    kind: shell
    schedule: "*-*-* 03:00:00"
    command: "npm test"
  - name: review
    kind: claude
    schedule: "Mon *-*-* 09:00:00"
    prompt: |
      Review the open issues.
      Say what to do first.
privileged:
  reason: "It runs a Docker in Docker for its tests"
"""

    def test_plan_checks_the_schedule_of_each_pulsar_with_systemd(self):
        self.add_blueprint_repository(blueprint=self.PULSARS_BLUEPRINT)
        check = self.plan("shop")["blueprint"]["check"]
        self.assertTrue(check["valid"], check["errors"])
        self.assertEqual([(pulsar["name"], pulsar["kind"], pulsar["schedule"]) for pulsar in check["blueprint"]["pulsars"]],
                         [("nightly", "shell", "*-*-* 03:00:00"), ("review", "claude", "Mon *-*-* 09:00:00")])
        self.assertEqual(check["blueprint"]["pulsars"][1]["prompt"], "Review the open issues.\nSay what to do first.\n")
        self.assertEqual(check["blueprint"]["privileged"], {"reason": "It runs a Docker in Docker for its tests"})
        self.assertIn("systemd-analyze calendar -- *-*-* 03:00:00", self.calls())

        result = self.nebula("proto", "install", "shop", "--plan", "--json", FAKE_CALENDAR_INVALID="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        check = json.loads(result.stdout)["blueprint"]["check"]
        self.assertFalse(check["valid"])
        self.assertEqual(check["errors"][0]["key"], "pulsars[0].schedule")

    def test_creates_the_pulsars_paused_unless_ticked_and_asks_for_a_privileged_proto(self):
        self.open_activity()
        self.add_blueprint_repository(blueprint=self.PULSARS_BLUEPRINT)
        result = self.install("shop", {"pulsars": ["nightly"]})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.statuses(result), {step: "done" for step in STEPS})
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertIn("nightly (enabled), review (paused)", steps["pulsars"]["message"])
        self.assertIn("waits for the owner", steps["privileged"]["message"])

        pulsars = {pulsar["name"]: pulsar for pulsar in cli_tests.NebulaCliTest.saved_pulsars(self)}
        self.assertEqual((pulsars["nightly"]["kind"], pulsars["nightly"]["command"], pulsars["nightly"]["schedule"],
                          pulsars["nightly"]["enabled"], pulsars["nightly"]["modify"]),
                         ("shell", "npm test", "*-*-* 03:00:00", True, False))
        self.assertEqual((pulsars["review"]["kind"], pulsars["review"]["prompt"], pulsars["review"]["enabled"]),
                         ("claude", "Review the open issues.\nSay what to do first.\n", False))
        # Both schedules written; only the ticked timer started.
        for instance in ("shop.nightly", "shop.review"):
            self.assertTrue(cli_tests.NebulaCliTest.timer_dropin(self, instance).is_file())
        calls = self.calls()
        self.assertIn("systemctl --user enable --now nebula-pulse@shop.nightly.timer", calls)
        self.assertFalse(any("nebula-pulse@shop.review.timer" in call and "enable" in call for call in calls))

        # A request that waits, with its reason and the origin blueprint: never granted.
        state = json.loads(self.privileged_file.read_text())
        self.assertEqual(state["privileged"], {})
        self.assertEqual((state["requests"]["shop"]["reason"], state["requests"]["shop"]["origin"]),
                         ("It runs a Docker in Docker for its tests", "blueprint"))
        entries = [(entry["action"], entry["origin"], entry["result"]) for entry in self.activity_entries()]
        self.assertIn(("privileged-request", "blueprint", "succeeded"), entries)
        self.assertNotIn("privileged-grant", [entry[0] for entry in entries])
        self.assertNotIn("privileged-approve", [entry[0] for entry in entries])
        self.assertEqual(json.loads(self.install_file("shop").read_text())["selection"]["pulsars"], ["nightly"])
        # The output is the result alone: nothing the creation of a Pulsar or the request print.
        self.assertTrue(result.stdout.lstrip().startswith("{"))

    def test_a_pulsar_ticked_that_the_blueprint_does_not_declare_fails_its_step_alone(self):
        self.add_blueprint_repository(blueprint=self.PULSARS_BLUEPRINT)
        result = self.install("shop", {"pulsars": ["ghost"]})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertEqual(steps["pulsars"]["status"], "failed")
        self.assertIn("declares no Pulsar ghost", steps["pulsars"]["error"])
        self.assertEqual(steps["privileged"]["status"], "done")
        self.assertFalse((self.pulsars / "shop.json").exists())

        retried = self.install("shop", {"pulsars": ["review"]}, "--retry", "pulsars")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        enabled = {pulsar["name"]: pulsar["enabled"] for pulsar in cli_tests.NebulaCliTest.saved_pulsars(self)}
        self.assertEqual(enabled, {"nightly": False, "review": True})

    def test_a_pulsar_that_cannot_be_created_is_retried_without_creating_the_others_again(self):
        self.open_activity()
        self.add_blueprint_repository(blueprint=self.PULSARS_BLUEPRINT)
        self.pulsars.mkdir(mode=0o700, parents=True)
        # Taken by hand meanwhile: the Pulsar of that name is kept as it is.
        (self.pulsars / "shop.json").write_text(json.dumps({"pulsars": [{
            "name": "review", "kind": "shell", "command": "true", "schedule": "daily", "modify": False,
            "timeout": 30, "enabled": False}]}))
        result = self.install("shop", {"pulsars": ["nightly", "review"]})
        self.assertEqual(result.returncode, 0, result.stderr)
        steps = {step["name"]: step for step in json.loads(result.stdout)["steps"]}
        self.assertIn("review (kept)", steps["pulsars"]["message"])
        pulsars = {pulsar["name"]: pulsar for pulsar in cli_tests.NebulaCliTest.saved_pulsars(self)}
        self.assertEqual(pulsars["review"]["command"], "true")
        self.assertTrue(pulsars["nightly"]["enabled"])

    def test_a_request_already_waiting_is_not_asked_again_nor_granted(self):
        self.open_activity()
        self.add_blueprint_repository(blueprint=self.PULSARS_BLUEPRINT + "env:\n  - name: TOKEN\n")
        result = self.install("shop")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        steps = self.statuses(result)
        self.assertEqual((steps["env"], steps["pulsars"], steps["privileged"]), ("failed", "skipped", "skipped"))
        self.assertFalse(self.privileged_file.exists())

        retried = self.install("shop", {"env": {"TOKEN": "x"}}, "--retry", "env")
        self.assertEqual(retried.returncode, 0, retried.stderr)
        requests = json.loads(self.privileged_file.read_text())["requests"]
        self.assertEqual(list(requests), ["shop"])
        self.assertEqual([entry["action"] for entry in self.activity_entries()].count("privileged-request"), 1)

    def test_a_bare_installation_creates_no_pulsar_and_asks_for_nothing(self):
        self.add_blueprint_repository(blueprint=self.PULSARS_BLUEPRINT)
        result = self.install("shop", {"blueprint": False, "pulsars": ["nightly"]})
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS)
        self.assertIn("declares no Pulsar nightly",
                      {step["name"]: step for step in json.loads(result.stdout)["steps"]}["pulsars"]["error"])
        bare = self.install("shop", {"pulsars": []}, "--retry", "pulsars")
        self.assertEqual(bare.returncode, 0, bare.stderr)
        self.assertFalse((self.pulsars / "shop.json").exists())
        self.assertFalse(self.privileged_file.exists())


if __name__ == "__main__":
    unittest.main()
