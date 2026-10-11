"""Tests of nebula proto repositories and nebula proto install (spec #174, ticket #176), with the fake executables and
the fake API of GitHub of test_nebula_cli.

Run from the root of nebula-forge (standard library only):
    python3 -m unittest discover tests
"""

import json
import os
import subprocess
import sys
import unittest

# The module, never its classes by name: the loader would run its tests a second time here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_nebula_cli as cli_tests  # noqa: E402

ORG = cli_tests.ORG
INSTALL_INCOMPLETE_STATUS = 7
STEPS = ["clone", "folder", "trust", "mcp-servers", "session"]


def repository(name, archived=False):
    return {"name": name, "owner": {"login": ORG}, "html_url": f"https://github.com/{ORG}/{name}", "private": True,
            "archived": archived, "default_branch": "main", "description": f"The {name}"}


class NebulaInstallTest(unittest.TestCase):
    setUp = cli_tests.NebulaCliTest.setUp
    nebula = cli_tests.NebulaCliTest.nebula
    calls = cli_tests.NebulaCliTest.calls
    raw_calls = cli_tests.NebulaCliTest.raw_calls
    gh_tokens = cli_tests.NebulaCliTest.gh_tokens
    claude_config = cli_tests.NebulaCliTest.claude_config
    add_proto = cli_tests.NebulaCliTest.add_proto
    add_skill_source = cli_tests.NebulaCliTest.add_skill_source
    skill_file = staticmethod(cli_tests.NebulaCliTest.skill_file)
    open_activity = cli_tests.NebulaCliTest.open_activity
    activity_entries = cli_tests.NebulaCliTest.activity_entries

    def add_repository(self, name, files=None, archived=False):
        """A repository of the organization: known to the API of GitHub, and cloned from a bare repository."""
        self.github.repositories.append(repository(name, archived))
        return self.add_skill_source(f"{ORG}/{name}", files or {"README.md": f"# {name}\n"})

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
        self.assertEqual(plan["selection"], {"mcp_servers": []})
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

    def test_a_failed_step_leaves_the_proto_created_and_runs_again(self):
        self.open_activity()
        self.add_repository("shop")
        result = self.install("shop", {}, FAKE_SYSTEMCTL_FAILS="Unit claude-rc@shop.service failed")
        self.assertEqual(result.returncode, INSTALL_INCOMPLETE_STATUS, result.stderr)
        self.assertEqual(self.statuses(result), {**{step: "done" for step in STEPS}, "session": "failed"})
        self.assertIn("--retry session", result.stderr)
        self.assertTrue((self.protos / "shop/.git").exists())
        self.assertEqual(self.activity_entries()[-1]["result"], "failed")
        self.assertIn("could not start the Claude session", self.activity_entries()[-1]["error"])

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
        self.assertEqual(json.loads(self.install_file("shop").read_text())["selection"], {"mcp_servers": ["linear"]})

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

    def test_retry_needs_accept(self):
        result = self.nebula("proto", "install", "shop", "--plan", "--retry", "session")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--retry goes with --accept", result.stderr)


if __name__ == "__main__":
    unittest.main()
