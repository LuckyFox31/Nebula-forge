"""Tests of the nebula CLI (roles/nebula_cli/files/nebula), called as a command in a temporary folder.

GitHub (gh), systemd (systemctl) and Docker (docker) are replaced by fake executables put first in
the PATH: they log their arguments and act like the real ones just enough for the CLI.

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
DOMAIN = "example.com"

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

# docker: "compose config" prints FAKE_COMPOSE_CONFIG, the configuration of the Proto in JSON, or
# fails without it like in a folder without a compose file; "image inspect" prints FAKE_IMAGE_PORTS,
# the ports the image declares; "compose ps" prints FAKE_RUNNING, the running services.
# Each call is logged with the folder it runs in.
FAKE_DOCKER = """\
#!/bin/sh
echo "docker $* @ $PWD" >> "$FAKE_LOG"
case "$1 $2" in
  "compose config")
    if [ -z "$FAKE_COMPOSE_CONFIG" ]; then
      echo "no configuration file provided: not found" >&2
      exit 1
    fi
    printf '%s\\n' "$FAKE_COMPOSE_CONFIG" ;;
  "image inspect")
    if [ -z "$FAKE_IMAGE_PORTS" ]; then
      echo "Error: No such image" >&2
      exit 1
    fi
    printf '%s\\n' "$FAKE_IMAGE_PORTS" ;;
  "compose ps")
    for service in $FAKE_RUNNING; do echo "$service"; done ;;
esac
"""


def compose_config(**services):
    """The JSON of docker compose config for these services, each given as its own settings."""
    return json.dumps({"name": "proto", "services": services})


class NebulaCliTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.home = self.root / "home"
        self.protos = self.home / "protos"
        self.protos.mkdir(parents=True)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        for name, script in (("gh", FAKE_GH), ("systemctl", FAKE_SYSTEMCTL), ("docker", FAKE_DOCKER)):
            (bin_dir / name).write_text(script)
            (bin_dir / name).chmod(0o755)
        self.log = self.root / "calls.log"
        self.log.touch()
        config = self.root / "nebula.conf"
        config.write_text(
            f"[nebula]\nprotos_dir = {self.protos}\ngithub_org = {ORG}\n"
            f"domain = {DOMAIN}\nproxy_network = proxy\n"
        )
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

    # --- proto create --local -----------------------------------------------

    def test_creates_a_local_proto_without_github(self):
        result = self.nebula("proto", "create", "--local", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)

        folder = self.protos / "demo"
        self.assertTrue((folder / ".git").is_dir())
        self.assertEqual(subprocess.run(["git", "-C", folder, "remote"], capture_output=True, text=True).stdout, "")
        self.assertFalse([call for call in self.calls() if call.startswith("gh ")])
        self.assertTrue(self.claude_config()["projects"][os.path.realpath(folder)]["hasTrustDialogAccepted"])
        self.assertEqual(self.calls(), ["systemctl --user enable --now claude-rc@demo.service"])
        self.assertIn("local", result.stdout)

    def test_creates_a_local_proto_even_if_github_has_a_repository_of_that_name(self):
        result = self.nebula("proto", "create", "--local", "demo", FAKE_GH_REPOS=f"{ORG}/demo")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_checks_the_name_of_a_local_proto_like_any_other(self):
        self.add_proto("demo")
        for name, message in (("demo", "already exists"), ("nursery", "reserved"), ("Demo", "lowercase")):
            with self.subTest(name=name):
                result = self.nebula("proto", "create", "--local", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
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

    # --- proto expose ---------------------------------------------------------

    def add_compose_proto(self, name, compose="services:\n  web:\n    image: nginx\n"):
        folder = self.add_proto(name)
        (folder / "docker-compose.yml").write_text(compose)
        (folder / ".git" / "info").mkdir()
        return folder

    def expose(self, proto, service, *options, config=None, **env):
        config = config or compose_config(web={"image": "nginx"}, api={"image": "api", "expose": ["8000"]})
        return self.nebula("proto", "expose", proto, service, *options, FAKE_COMPOSE_CONFIG=config, **env)

    def override(self, proto):
        return (self.protos / proto / "compose.override.yml").read_text()

    def labels(self, proto):
        return [line.strip()[2:].strip('"') for line in self.override(proto).splitlines()
                if line.strip().startswith('- "traefik.')]

    def test_exposes_the_first_preview_on_the_name_of_the_proto(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"https://shop.{DOMAIN}", result.stdout)

        override = self.override("shop")
        self.assertTrue(override.startswith("# Generated by nebula"))
        self.assertIn("traefik.enable=true", self.labels("shop"))
        self.assertIn(f"traefik.http.routers.shop.rule=Host(`shop.{DOMAIN}`)", self.labels("shop"))
        self.assertIn("traefik.http.services.shop.loadbalancer.server.port=80", self.labels("shop"))
        # The service joins the proxy network of Traefik, and keeps the default network of the Proto.
        self.assertIn("      - default\n      - proxy\n", override)
        self.assertIn("networks:\n  proxy:\n    external: true\n", override)

    def test_names_the_next_previews_after_the_proto_and_the_service(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        result = self.expose("shop", "api", "--port", "8000")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"https://shop-api.{DOMAIN}", result.stdout)
        self.assertIn(f"traefik.http.routers.shop.rule=Host(`shop.{DOMAIN}`)", self.labels("shop"))
        self.assertIn(f"traefik.http.routers.shop-api.rule=Host(`shop-api.{DOMAIN}`)", self.labels("shop"))

    def test_exposes_on_a_chosen_subdomain(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80", "--subdomain", "store")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"traefik.http.routers.store.rule=Host(`store.{DOMAIN}`)", self.labels("shop"))

    def test_exposes_again_a_service_to_change_its_port_and_keeps_its_subdomain(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80", "--subdomain", "store")
        result = self.expose("shop", "web", "--port", "8080")
        self.assertEqual(result.returncode, 0, result.stderr)
        labels = self.labels("shop")
        self.assertIn(f"traefik.http.routers.store.rule=Host(`store.{DOMAIN}`)", labels)
        self.assertIn("traefik.http.services.store.loadbalancer.server.port=8080", labels)
        self.assertNotIn("traefik.http.services.store.loadbalancer.server.port=80", labels)

    def test_never_changes_the_compose_file_of_the_user(self):
        folder = self.add_compose_proto("shop")
        before = (folder / "docker-compose.yml").read_text()
        self.expose("shop", "web", "--port", "80")
        self.nebula("proto", "unexpose", "shop", "web")
        self.assertEqual((folder / "docker-compose.yml").read_text(), before)

    def test_keeps_the_override_out_of_git_without_touching_the_gitignore_of_the_user(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.expose("shop", "api", "--port", "8000")
        exclude = (folder / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual(exclude.count("/compose.override.yml"), 1)
        self.assertFalse((folder / ".gitignore").exists())

    def assert_expose_refused(self, message, proto="shop", service="web", *options, **env):
        before = self.override(proto) if (self.protos / proto / "compose.override.yml").exists() else None
        result = self.expose(proto, service, "--port", "80", *options, **env)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        after = self.override(proto) if (self.protos / proto / "compose.override.yml").exists() else None
        self.assertEqual(after, before)

    def test_refuses_invalid_and_reserved_subdomains(self):
        self.add_compose_proto("shop")
        for subdomain in ("Store", "my_store", "-store", "x" * 64):
            with self.subTest(subdomain=subdomain):
                # With "=", even "-store" reaches the validation of names rather than the options.
                self.assert_expose_refused("lowercase letters, digits and dashes", "shop", "web",
                                           f"--subdomain={subdomain}")
        for subdomain in ("code", "nebula", "dash", "vpn", "admin"):
            with self.subTest(subdomain=subdomain):
                self.assert_expose_refused("reserved", "shop", "web", "--subdomain", subdomain)

    def test_refuses_a_default_subdomain_that_is_not_a_valid_name(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        config = compose_config(web={"image": "nginx"}, my_api={"image": "api"})
        result = self.expose("shop", "my_api", "--port", "8000", config=config)
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop-my_api", result.stderr)
        self.assertIn("--subdomain", result.stderr)

    def test_refuses_the_subdomain_of_a_preview_of_another_proto(self):
        self.add_proto("blog", override="""\
            # Generated by nebula
            services:
              web:
                labels:
                  - "traefik.http.routers.store.rule=Host(`store.example.com`)"
            """)
        self.add_compose_proto("shop")
        self.assert_expose_refused("store.example.com", "shop", "web", "--subdomain", "store")

    def test_refuses_the_subdomain_of_another_preview_of_the_same_proto(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.assert_expose_refused("Preview", "shop", "api", "--subdomain", "shop")

    def test_refuses_the_name_of_another_proto_as_subdomain(self):
        # The name of a Proto is the subdomain of its first Preview, even before it has one.
        self.add_proto("blog")
        self.add_compose_proto("shop")
        self.assert_expose_refused("Proto", "shop", "web", "--subdomain", "blog")

    def test_refuses_a_proto_that_does_not_exist(self):
        result = self.expose("ghost", "web", "--port", "80")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'ghost'", result.stderr)
        result = self.expose("../evil", "web", "--port", "80")
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.root / "evil").exists())

    def test_refuses_a_service_that_the_proto_does_not_have(self):
        self.add_compose_proto("shop")
        self.assert_expose_refused("no service 'db'", "shop", "db")

    def test_fails_clearly_when_compose_cannot_read_the_proto(self):
        self.add_compose_proto("shop")
        result = self.nebula("proto", "expose", "shop", "web", "--port", "80")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no configuration file provided", result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_refuses_a_service_on_the_network_of_the_host(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "network_mode": "host"})
        self.assert_expose_refused("network_mode", config=config)

    def test_refuses_an_override_that_nebula_did_not_generate(self):
        for name in ("compose.override.yml", "compose.override.yaml",
                     "docker-compose.override.yml", "docker-compose.override.yaml"):
            with self.subTest(name=name):
                folder = self.add_compose_proto(f"shop-{name.replace('.', '-')}")
                (folder / name).write_text("services:\n  web:\n    ports:\n      - 3000:3000\n")
                result = self.expose(folder.name, "web", "--port", "80")
                self.assertEqual(result.returncode, 1)
                self.assertIn(name, result.stderr)
                self.assertIn("not generated by nebula", result.stderr)
                self.assertEqual((folder / name).read_text(), "services:\n  web:\n    ports:\n      - 3000:3000\n")
                if name != "compose.override.yml":
                    self.assertFalse((folder / "compose.override.yml").exists())

    def test_keeps_a_service_off_the_default_network_when_it_is_not_on_it(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "networks": {"backend": None}})
        self.assertEqual(self.expose("shop", "web", "--port", "80", config=config).returncode, 0)
        self.assertIn("    networks:\n      - proxy\n", self.override("shop"))
        # Its networks stay as they were when another Preview is exposed or removed.
        self.expose("shop", "api", "--port", "8000")
        self.nebula("proto", "unexpose", "shop", "api")
        self.assertIn("    networks:\n      - proxy\n", self.override("shop"))

    def test_refuses_an_override_of_nebula_edited_by_hand(self):
        folder = self.add_compose_proto("shop")
        (folder / "compose.override.yml").write_text(
            '# Generated by nebula\nservices:\n  "web":\n    labels:\n      - "traefik.enable=true"\n'
        )
        self.assert_expose_refused("edited by hand", "shop", "api")

    # --- proto expose: the port ---------------------------------------------

    def test_proposes_the_port_declared_by_the_compose_file(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "ports": [{"target": 3000, "published": "3000"}]})
        result = self.expose("shop", "web", config=config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3000", result.stdout)
        self.assertIn("--port", result.stdout)
        self.assertIn("traefik.http.services.shop.loadbalancer.server.port=3000", self.labels("shop"))

    def test_proposes_the_port_declared_by_the_image(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", FAKE_IMAGE_PORTS='{"80/tcp":{}}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("traefik.http.services.shop.loadbalancer.server.port=80", self.labels("shop"))
        self.assertIn("docker image inspect --format {{json .Config.ExposedPorts}} nginx", "\n".join(self.calls()))

    def test_proposes_a_port_declared_with_its_protocol(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "expose": ["8000/tcp", "53/udp"]})
        result = self.expose("shop", "web", config=config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("traefik.http.services.shop.loadbalancer.server.port=8000", self.labels("shop"))

    def test_says_when_the_image_is_not_on_the_server_yet(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web")
        self.assertEqual(result.returncode, 1)
        self.assertIn("nginx is not on the server yet", result.stderr)

    def test_asks_for_the_port_when_none_is_declared(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--port", result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_asks_for_the_port_when_several_are_declared(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "expose": ["3000", "9229"]})
        result = self.expose("shop", "web", config=config)
        self.assertEqual(result.returncode, 1)
        self.assertIn("3000, 9229", result.stderr)
        self.assertIn("--port", result.stderr)

    def test_refuses_an_invalid_port(self):
        self.add_compose_proto("shop")
        for port in ("0", "65536", "http"):
            with self.subTest(port=port):
                result = self.expose("shop", "web", "--port", port)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    # --- proto expose: applying it ------------------------------------------

    def test_recreates_the_service_when_it_runs(self):
        folder = self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80", FAKE_RUNNING="web db")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"docker compose up --detach --no-deps web @ {folder.resolve()}", self.calls())

    def test_leaves_a_stopped_proto_stopped(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80", FAKE_RUNNING="db")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(" up ", "\n".join(self.calls()))
        self.assertIn("docker compose up", result.stdout)

    # --- proto unexpose -------------------------------------------------------

    def test_unexposes_one_preview_and_keeps_the_others(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.expose("shop", "api", "--port", "8000")
        result = self.nebula("proto", "unexpose", "shop", "api")
        self.assertEqual(result.returncode, 0, result.stderr)
        labels = self.labels("shop")
        self.assertIn(f"traefik.http.routers.shop.rule=Host(`shop.{DOMAIN}`)", labels)
        self.assertNotIn('"api"', self.override("shop"))
        self.assertFalse(any("shop-api" in label for label in labels))

    def test_removes_the_override_with_the_last_preview(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        result = self.nebula("proto", "unexpose", "shop", "web", FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((folder / "compose.override.yml").exists())
        self.assertIn(f"docker compose up --detach --no-deps web @ {folder.resolve()}", self.calls())

    def test_the_first_preview_name_is_free_again_after_unexpose(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.nebula("proto", "unexpose", "shop", "web")
        self.expose("shop", "api", "--port", "8000")
        self.assertIn(f"traefik.http.routers.shop.rule=Host(`shop.{DOMAIN}`)", self.labels("shop"))

    def test_refuses_to_unexpose_a_service_that_is_not_exposed(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        result = self.nebula("proto", "unexpose", "shop", "api")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not exposed", result.stderr)

    def test_refuses_to_unexpose_from_an_override_that_nebula_did_not_generate(self):
        folder = self.add_compose_proto("shop")
        (folder / "compose.override.yml").write_text("services:\n  web:\n    labels: [a=b]\n")
        result = self.nebula("proto", "unexpose", "shop", "web")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not generated by nebula", result.stderr)
        self.assertTrue((folder / "compose.override.yml").exists())

    def test_lists_the_exposed_previews(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.expose("shop", "api", "--port", "8000")
        result = self.nebula("proto", "list")
        self.assertEqual(result.stdout.splitlines()[1].split(),
                         ["shop", "inactive", f"shop.{DOMAIN},", f"shop-api.{DOMAIN}"])

    # --- configuration --------------------------------------------------------

    def test_fails_clearly_without_its_configuration(self):
        result = self.nebula("proto", "list", NEBULA_CONFIG=str(self.root / "missing.conf"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
