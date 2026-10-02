"""Tests of the nebula CLI (roles/nebula_cli/files/nebula), called as a command in a temporary folder.

GitHub (gh), systemd (systemctl), Docker (docker) and the remotes of git are replaced by fake
executables put first in the PATH: they log their arguments and act like the real ones just enough
for the CLI.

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

# systemctl: the sessions listed in FAKE_ACTIVE are active, the others inactive; "start", "stop",
# "restart" and "disable" fail with the message of FAKE_SYSTEMCTL_FAILS when it is set.
FAKE_SYSTEMCTL = """\
#!/bin/sh
echo "systemctl $*" >> "$FAKE_LOG"
case "$2" in
  start|stop|restart|disable)
    if [ -n "$FAKE_SYSTEMCTL_FAILS" ]; then
      echo "$FAKE_SYSTEMCTL_FAILS" >&2
      exit 1
    fi ;;
esac
if [ "$2" = "is-active" ]; then
  for session in $FAKE_ACTIVE; do
    [ "$3" = "claude-rc@$session.service" ] && echo active && exit 0
  done
  echo inactive
  exit 3
fi
"""

# docker: "compose config" prints the configuration of the Proto in JSON, from its fake-compose.json
# or from FAKE_COMPOSE_CONFIG, or fails without them like in a folder without a compose file;
# "image inspect" prints FAKE_IMAGE_PORTS, the ports the image declares; "compose ps --all" prints
# the containers of the Proto from its fake-ps.json, and "compose ps" alone FAKE_RUNNING, the
# running services; "compose logs" prints FAKE_LOGS, the lines of the service; "compose up",
# "compose stop", "compose down" and "compose logs" fail with the message of FAKE_COMPOSE_FAILS when
# it is set; "run" with "--volume <folder>:/proto" empties the folder, as a container running as root
# would; "volume ls" prints FAKE_VOLUMES, the volumes of the project it filters on, and "compose
# config" prints the name of the project in JSON. For the disk of Docker: "volume ls --format" prints
# FAKE_VOLUME_LIST, a volume and its compose project per line; "container ls" prints FAKE_CONTAINERS,
# a container, its state and its mounts per line; "system df" prints FAKE_DF, and "system df -v"
# FAKE_DF_VERBOSE, or fail with FAKE_DF_FAILS; "volume rm" and the prunes fail with
# FAKE_DOCKER_RM_FAILS. Each call is logged with the folder it runs in.
FAKE_DOCKER = """\
#!/bin/sh
echo "docker $* @ $PWD" >> "$FAKE_LOG"
if [ "$1 $2 $3" = "volume ls --format" ]; then
  [ -n "$FAKE_VOLUME_LIST" ] && printf '%s\\n' "$FAKE_VOLUME_LIST"
  exit 0
fi
if [ "$1 $2" = "volume ls" ]; then
  for volume in $FAKE_VOLUMES; do echo "$volume"; done
  exit 0
fi
if [ "$1 $2" = "container ls" ]; then
  [ -n "$FAKE_CONTAINERS" ] && printf '%s\\n' "$FAKE_CONTAINERS"
  exit 0
fi
if [ "$1 $2" = "system df" ]; then
  if [ -n "$FAKE_DF_FAILS" ]; then
    echo "$FAKE_DF_FAILS" >&2
    exit 1
  fi
  if [ "$3" = "-v" ]; then
    printf '%s\\n' "$FAKE_DF_VERBOSE"
  else
    printf '%s\\n' "$FAKE_DF"
  fi
  exit 0
fi
case "$1 $2" in
  "volume rm"|"image prune"|"container prune"|"builder prune"|"container rm")
    if [ -n "$FAKE_DOCKER_RM_FAILS" ]; then
      echo "$FAKE_DOCKER_RM_FAILS" >&2
      exit 1
    fi
    case "$2" in
      prune) echo "Total reclaimed space: 1.5GB" ;;
    esac
    exit 0 ;;
esac
if [ "$1" = "run" ]; then
  for argument in "$@"; do
    case "$argument" in
      *:/proto) folder="${argument%:/proto}" ;;
    esac
  done
  chmod -R u+w "$folder" && find "$folder" -mindepth 1 -delete
  exit $?
fi
case "$1 $2" in
  "compose up"|"compose stop"|"compose down"|"compose logs")
    if [ -n "$FAKE_COMPOSE_FAILS" ]; then
      echo "$FAKE_COMPOSE_FAILS" >&2
      exit 1
    fi
    if [ "$2" = "logs" ]; then
      printf '%s\\n' "$FAKE_LOGS"
    fi ;;
  "compose config")
    if [ -f fake-compose.json ]; then
      cat fake-compose.json
      exit 0
    fi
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
    if [ "$3" = "--all" ]; then
      if [ -n "$FAKE_DOCKER_DOWN" ]; then
        echo "Cannot connect to the Docker daemon at unix:///var/run/docker.sock" >&2
        exit 1
      fi
      [ -f fake-ps.json ] && cat fake-ps.json
      exit 0
    fi
    for service in $FAKE_RUNNING; do echo "$service"; done ;;
esac
"""

# git: "-C <folder> remote get-url origin" prints the remote FAKE_GIT_REMOTES gives the folder, as
# "<folder name>=<url>" words, and is logged; anything else runs the real git.
FAKE_GIT = """\
#!/bin/sh
if [ "$1" = "-C" ] && [ "$3 $4 $5" = "remote get-url origin" ]; then
  echo "git $*" >> "$FAKE_LOG"
  for entry in $FAKE_GIT_REMOTES; do
    [ "${entry%%=*}" = "$(basename "$2")" ] && echo "${entry#*=}" && exit 0
  done
  echo "error: No such remote 'origin'" >&2
  exit 2
fi
exec REAL_GIT "$@"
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
        fake_git = FAKE_GIT.replace("REAL_GIT", shutil.which("git"))
        for name, script in (("gh", FAKE_GH), ("systemctl", FAKE_SYSTEMCTL), ("docker", FAKE_DOCKER),
                             ("git", fake_git)):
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

    # --- proto expose --no-input ---------------------------------------------

    def expose_from_a_terminal(self, *options):
        """Runs proto expose with a terminal as its input, as a person would, who presses Enter."""
        primary, secondary = os.openpty()
        self.addCleanup(os.close, primary)
        os.write(primary, b"\n")
        try:
            config = compose_config(web={"image": "nginx", "expose": ["3000", "9229"]})
            return subprocess.run(
                [sys.executable, CLI, "proto", "expose", *options, "shop", "web"],
                stdin=secondary, capture_output=True, text=True, cwd=self.root, timeout=10,
                env={**self.env, "FAKE_COMPOSE_CONFIG": config},
            )
        finally:
            os.close(secondary)

    def test_asks_for_the_port_from_a_terminal(self):
        self.add_compose_proto("shop")
        result = self.expose_from_a_terminal()
        self.assertEqual(result.returncode, 0, result.stderr)
        # Enter takes the proposed port.
        self.assertIn("Port web listens on inside its container [3000]", result.stdout)
        self.assertIn("traefik.http.services.shop.loadbalancer.server.port=3000", self.labels("shop"))

    def test_never_asks_with_no_input_even_from_a_terminal(self):
        self.add_compose_proto("shop")
        result = self.expose_from_a_terminal("--no-input")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Port web listens on", result.stdout)
        self.assertIn("3000, 9229", result.stderr)
        self.assertIn("--port", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_exposes_with_no_input_like_without_a_terminal(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--no-input", "--port", "80", "--subdomain", "store")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"traefik.http.routers.store.rule=Host(`store.{DOMAIN}`)", self.labels("shop"))

    # --- proto expose --propose ----------------------------------------------

    def propose(self, proto, service, config=None, **env):
        result = self.expose(proto, service, "--propose", config=config, **env)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def proposal(self, proto, service, config=None, **env):
        result = self.propose(proto, service, config=config, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_proposes_in_json_the_subdomain_and_port_of_a_first_preview(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "expose": ["3000"]})
        self.assertEqual(self.proposal("shop", "web", config=config), {
            "proto": "shop",
            "service": "web",
            "exposed": False,
            "subdomain": "shop",
            "subdomain_error": None,
            "domain": DOMAIN,
            "port": 3000,
            "ports": [3000],
        })

    def test_proposes_what_proto_expose_would_choose_and_writes_nothing(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        before = self.override("shop")
        proposal = self.proposal("shop", "api")
        self.assertEqual((proposal["subdomain"], proposal["port"], proposal["ports"]), ("shop-api", 8000, [8000]))
        self.assertEqual(self.override("shop"), before)
        self.assertEqual(sorted(path.name for path in folder.iterdir()),
                         [".git", "compose.override.yml", "docker-compose.yml"])
        self.assertNotIn(" up ", "\n".join(self.calls()))

    def test_proposes_the_first_of_several_declared_ports_as_the_terminal_does(self):
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "expose": ["3000", "9229"]})
        proposal = self.proposal("shop", "web", config=config, FAKE_IMAGE_PORTS='{"80/tcp":{}}')
        self.assertEqual((proposal["port"], proposal["ports"]), (3000, [3000, 9229, 80]))

    def test_proposes_no_port_when_none_is_declared(self):
        self.add_compose_proto("shop")
        proposal = self.proposal("shop", "web")
        self.assertEqual((proposal["port"], proposal["ports"]), (None, []))

    def test_proposes_the_current_subdomain_and_port_of_an_exposed_service(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "8080", "--subdomain", "store")
        proposal = self.proposal("shop", "web", FAKE_IMAGE_PORTS='{"80/tcp":{}}')
        self.assertEqual((proposal["exposed"], proposal["subdomain"], proposal["port"]), (True, "store", 8080))
        self.assertEqual(proposal["ports"], [80])

    def test_proposes_a_taken_subdomain_with_the_reason_it_is_refused(self):
        self.add_proto("blog", override="""\
            # Generated by nebula
            services:
              web:
                labels:
                  - "traefik.http.routers.shop.rule=Host(`shop.example.com`)"
            """)
        self.add_compose_proto("shop")
        proposal = self.proposal("shop", "web")
        self.assertEqual(proposal["subdomain"], "shop")
        self.assertIn("subdomain of a Preview of blog", proposal["subdomain_error"])

    def test_refuses_to_propose_for_an_override_that_nebula_did_not_generate(self):
        folder = self.add_compose_proto("shop")
        (folder / "docker-compose.override.yml").write_text("services: {}\n")
        result = self.propose("shop", "web")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("not generated by nebula", result.stderr)

    def test_refuses_to_propose_for_a_service_that_cannot_be_a_preview(self):
        self.add_compose_proto("shop")
        result = self.propose("shop", "db")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no service 'db'", result.stderr)
        result = self.propose("shop", "web", config=compose_config(web={"image": "nginx", "network_mode": "host"}))
        self.assertEqual(result.returncode, 1)
        self.assertIn("network_mode", result.stderr)
        result = self.propose("ghost", "web")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'ghost'", result.stderr)

    def test_refuses_to_propose_with_a_chosen_subdomain_or_port(self):
        self.add_compose_proto("shop")
        for options in (("--subdomain", "store"), ("--port", "80")):
            with self.subTest(options=options):
                result = self.expose("shop", "web", "--propose", *options)
                self.assertEqual(result.returncode, 2)
                self.assertIn("--propose", result.stderr)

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

    # --- proto list --json ----------------------------------------------------

    def list_json(self, **env):
        result = self.nebula("proto", "list", "--json", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["protos"]

    def add_stack(self, name, services, containers=(), as_array=False):
        """A Proto with a compose file: its services as docker compose config gives them, and its
        containers as docker compose ps --all --format json gives them, one JSON object per line."""
        folder = self.add_compose_proto(name)
        (folder / "fake-compose.json").write_text(compose_config(**services))
        if as_array:
            (folder / "fake-ps.json").write_text(json.dumps(list(containers)))
        else:
            (folder / "fake-ps.json").write_text("".join(json.dumps(item) + "\n" for item in containers))
        return folder

    def container(self, service, state, health=""):
        return {"Name": f"proto-{service}-1", "Service": service, "State": state, "Health": health}

    def test_lists_a_proto_in_json_with_its_services_previews_session_and_repository(self):
        folder = self.add_stack(
            "shop",
            {"web": {"image": "nginx"}, "db": {"image": "postgres"}},
            [self.container("web", "running", "healthy"), self.container("db", "exited")],
        )
        self.assertEqual(self.nebula("proto", "expose", "shop", "web", "--port", "80").returncode, 0)

        protos = self.list_json(FAKE_ACTIVE="shop", FAKE_GIT_REMOTES=f"shop=https://github.com/{ORG}/shop.git")
        self.assertEqual(protos, [{
            "name": "shop",
            "path": str(folder),
            "status": "partial",
            "services": [
                {"name": "db", "state": "exited", "health": None},
                {"name": "web", "state": "running", "health": "healthy"},
            ],
            "error": None,
            "previews": [{"service": "web", "url": f"https://shop.{DOMAIN}", "port": 80}],
            "session": "active",
            "github": f"https://github.com/{ORG}/shop",
        }])

    def test_lists_the_protos_in_json_in_order_of_their_names(self):
        self.add_proto("shop")
        self.add_proto("blog")
        (self.protos / "notes.txt").write_text("not a Proto")
        (self.protos / ".cache").mkdir()
        self.assertEqual([proto["name"] for proto in self.list_json()], ["blog", "shop"])

    def test_lists_no_proto_in_json_as_an_empty_list(self):
        result = self.nebula("proto", "list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"protos": [], "nursery": {"session": "inactive"}})

    def test_gives_the_state_of_the_session_of_the_nursery(self):
        self.add_proto("blog")
        result = self.nebula("proto", "list", "--json", FAKE_ACTIVE="nursery")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["nursery"], {"session": "active"})
        self.assertIn("systemctl --user is-active claude-rc@nursery.service", self.calls())

    def test_a_proto_is_running_when_all_its_services_run(self):
        self.add_stack("shop", {"web": {"image": "nginx"}, "db": {"image": "postgres"}},
                       [self.container("web", "running"), self.container("db", "running")])
        self.assertEqual(self.list_json()[0]["status"], "running")

    def test_a_proto_is_stopped_when_none_of_its_services_runs(self):
        self.add_stack("shop", {"web": {"image": "nginx"}, "db": {"image": "postgres"}},
                       [self.container("web", "exited")])
        proto = self.list_json()[0]
        self.assertEqual(proto["status"], "stopped")
        # A service without a container, never started or removed, is absent.
        self.assertEqual(proto["services"], [
            {"name": "db", "state": "absent", "health": None},
            {"name": "web", "state": "exited", "health": None},
        ])

    def test_reads_the_containers_of_an_older_docker_compose_as_a_json_array(self):
        self.add_stack("shop", {"web": {"image": "nginx"}}, [self.container("web", "running")], as_array=True)
        self.assertEqual(self.list_json()[0]["services"], [{"name": "web", "state": "running", "health": None}])

    def test_a_service_runs_when_one_of_its_replicas_runs(self):
        self.add_stack("shop", {"worker": {"image": "worker"}},
                       [self.container("worker", "exited"), self.container("worker", "running")])
        self.assertEqual(self.list_json()[0]["services"][0]["state"], "running")

    def test_a_proto_without_a_compose_file_is_stopped_without_services_nor_docker(self):
        self.add_proto("blog")
        proto = self.list_json()[0]
        self.assertEqual((proto["status"], proto["services"], proto["error"], proto["previews"]),
                         ("stopped", [], None, []))
        self.assertFalse([call for call in self.calls() if call.startswith("docker ")])

    def test_says_why_docker_compose_cannot_read_a_proto(self):
        self.add_compose_proto("shop")
        proto = self.list_json()[0]
        self.assertEqual((proto["status"], proto["services"]), ("stopped", []))
        self.assertIn("no configuration file provided", proto["error"])

    def test_says_why_docker_cannot_tell_the_state_of_the_containers(self):
        self.add_stack("shop", {"web": {"image": "nginx"}}, [self.container("web", "running")])
        proto = self.list_json(FAKE_DOCKER_DOWN="1")[0]
        self.assertIn("Cannot connect to the Docker daemon", proto["error"])
        self.assertEqual(proto["services"], [{"name": "web", "state": "unknown", "health": None}])

    def test_gives_the_state_of_the_claude_session(self):
        self.add_proto("blog")
        self.assertEqual(self.list_json()[0]["session"], "inactive")
        self.assertEqual(self.list_json(FAKE_ACTIVE="blog")[0]["session"], "active")

    def test_gives_the_github_repository_of_a_https_or_ssh_remote(self):
        for remote in (f"https://github.com/{ORG}/shop.git", f"https://github.com/{ORG}/shop",
                       f"git@github.com:{ORG}/shop.git", f"ssh://git@github.com/{ORG}/shop.git"):
            with self.subTest(remote=remote):
                self.add_proto("shop")
                proto = self.list_json(FAKE_GIT_REMOTES=f"shop={remote}")[0]
                self.assertEqual(proto["github"], f"https://github.com/{ORG}/shop")
                shutil.rmtree(self.protos / "shop")

    def test_gives_no_github_repository_without_a_remote_or_with_another_host(self):
        self.add_proto("blog")
        self.add_proto("shop")
        protos = self.list_json(FAKE_GIT_REMOTES="shop=https://gitlab.com/someone/shop.git")
        self.assertEqual([proto["github"] for proto in protos], [None, None])
        self.assertIn(f"git -C {self.protos / 'blog'} remote get-url origin", self.calls())

    def test_lists_every_preview_with_its_service_and_port(self):
        self.add_stack("shop", {"web": {"image": "nginx"}, "api": {"image": "api"}})
        self.nebula("proto", "expose", "shop", "web", "--port", "80")
        self.nebula("proto", "expose", "shop", "api", "--port", "8000")
        self.assertEqual(self.list_json()[0]["previews"], [
            {"service": "web", "url": f"https://shop.{DOMAIN}", "port": 80},
            {"service": "api", "url": f"https://shop-api.{DOMAIN}", "port": 8000},
        ])

    def test_lists_the_routes_of_an_override_nebula_did_not_generate_without_their_service(self):
        self.add_proto("shop", override="""\
            services:
              web:
                labels:
                  - traefik.http.routers.shop.rule=Host(`shop.example.com`)
            """)
        self.assertEqual(self.list_json()[0]["previews"],
                         [{"service": None, "url": "https://shop.example.com", "port": None}])

    # --- proto start, stop and restart ----------------------------------------

    def compose_calls(self):
        """The calls that act on the containers: reading the configuration acts on nothing."""
        return [call for call in self.calls() if call.startswith("docker compose ") and " config " not in call]

    def test_starts_a_proto_with_the_override_of_nebula(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        result = self.nebula("proto", "start", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        # In the folder of the Proto, without -f: Docker Compose merges the override of nebula.
        self.assertEqual(self.compose_calls(), [f"docker compose up --detach @ {folder.resolve()}"])
        self.assertTrue((folder / "compose.override.yml").exists())
        self.assertIn("Started shop", result.stdout)

    def test_stops_a_proto_without_removing_its_containers(self):
        folder = self.add_compose_proto("shop")
        result = self.nebula("proto", "stop", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.compose_calls(), [f"docker compose stop @ {folder.resolve()}"])
        self.assertIn("Stopped shop", result.stdout)

    def test_restarts_a_proto(self):
        folder = self.add_compose_proto("shop")
        result = self.nebula("proto", "restart", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        # Stopped then up again: it creates what is missing, and applies the override of nebula.
        self.assertEqual(self.compose_calls(), [f"docker compose stop @ {folder.resolve()}",
                                                f"docker compose up --detach @ {folder.resolve()}"])
        self.assertIn("Restarted shop", result.stdout)

    def test_restarts_one_service_without_touching_the_others(self):
        folder = self.add_compose_proto("shop")
        result = self.nebula("proto", "restart", "shop", "web",
                             FAKE_COMPOSE_CONFIG=compose_config(web={"image": "nginx"}, db={"image": "postgres"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.compose_calls(), [f"docker compose stop web @ {folder.resolve()}",
                                                f"docker compose up --detach --no-deps web @ {folder.resolve()}"])
        self.assertIn("Restarted web of shop", result.stdout)

    def test_refuses_to_restart_a_service_that_the_proto_does_not_have(self):
        self.add_compose_proto("shop")
        result = self.nebula("proto", "restart", "shop", "api",
                             FAKE_COMPOSE_CONFIG=compose_config(web={"image": "nginx"}))
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has no service 'api': its services are web", result.stderr)
        self.assertEqual(self.compose_calls(), [])

    def test_refuses_to_act_on_a_proto_that_does_not_exist(self):
        for action in ("start", "stop", "restart"):
            with self.subTest(action=action):
                result = self.nebula("proto", action, "ghost")
                self.assertEqual(result.returncode, 1)
                self.assertIn("no Proto named 'ghost'", result.stderr)
        # After "--", even "-x" is a name, refused like any unknown one.
        for name in ("..", "-x"):
            with self.subTest(name=name):
                result = self.nebula("proto", "start", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"no Proto named '{name}'", result.stderr)
        self.assertEqual(self.compose_calls(), [])

    def test_refuses_to_act_on_a_proto_without_a_compose_file(self):
        self.add_proto("shop")
        for action in ("start", "stop", "restart"):
            with self.subTest(action=action):
                result = self.nebula("proto", action, "shop")
                self.assertEqual(result.returncode, 1)
                self.assertIn("shop has no compose file yet", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_gives_the_message_of_docker_compose_when_it_fails(self):
        self.add_compose_proto("shop")
        failure = "Error response from daemon: driver failed programming external connectivity"
        for action in ("start", "stop", "restart"):
            with self.subTest(action=action):
                result = self.nebula("proto", action, "shop", FAKE_COMPOSE_FAILS=failure)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"nebula: error: could not {action} shop: {failure}", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    # --- proto logs -------------------------------------------------------------

    def logs(self, *args, **env):
        config = compose_config(web={"image": "nginx"}, db={"image": "postgres"})
        return self.nebula("proto", "logs", *args, FAKE_COMPOSE_CONFIG=config, **env)

    def test_prints_the_last_lines_of_a_service(self):
        folder = self.add_compose_proto("shop")
        result = self.logs("shop", "web", "--tail", "50", FAKE_LOGS="listening on :80\nGET / 200")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "listening on :80\nGET / 200\n")
        # Without colors nor the name of the container before each line: easier to read on a phone.
        self.assertEqual(self.compose_calls(),
                         [f"docker compose logs --no-color --no-log-prefix --tail 50 web @ {folder.resolve()}"])

    def test_prints_the_last_100_lines_by_default(self):
        folder = self.add_compose_proto("shop")
        self.assertEqual(self.logs("shop", "web").returncode, 0)
        self.assertEqual(self.compose_calls(),
                         [f"docker compose logs --no-color --no-log-prefix --tail 100 web @ {folder.resolve()}"])

    def test_follows_the_new_lines_of_a_service(self):
        folder = self.add_compose_proto("shop")
        # After "--", the Observatory passes any name as a name, never as an option.
        result = self.logs("--tail", "500", "--follow", "--", "shop", "web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.compose_calls(), [
            f"docker compose logs --no-color --no-log-prefix --tail 500 --follow web @ {folder.resolve()}"])

    def test_refuses_an_invalid_number_of_lines(self):
        self.add_compose_proto("shop")
        for tail in ("-1", "ten", "1.5", ""):
            with self.subTest(tail=tail):
                result = self.logs("shop", "web", f"--tail={tail}")
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"invalid number of lines '{tail}'", result.stderr)
        self.assertEqual(self.compose_calls(), [])

    def test_refuses_the_logs_of_a_service_that_the_proto_does_not_have(self):
        self.add_compose_proto("shop")
        result = self.logs("shop", "api")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has no service 'api': its services are web, db", result.stderr)
        self.assertEqual(self.compose_calls(), [])

    def test_refuses_the_logs_of_a_proto_that_does_not_exist_or_has_no_compose_file(self):
        self.add_proto("blog")
        for proto, message in (("ghost", "no Proto named 'ghost'"), ("blog", "blog has no compose file yet")):
            with self.subTest(proto=proto):
                result = self.logs(proto, "web")
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
        self.assertEqual(self.compose_calls(), [])

    def test_gives_the_message_of_docker_compose_when_it_cannot_read_the_logs(self):
        self.add_compose_proto("shop")
        result = self.logs("shop", "web", FAKE_COMPOSE_FAILS="Cannot connect to the Docker daemon")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Cannot connect to the Docker daemon", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    # --- session ----------------------------------------------------------------

    def session_calls(self):
        """The calls that act on a Claude session: reading its state acts on nothing."""
        return [call for call in self.calls() if call.startswith("systemctl ") and " is-active " not in call]

    def test_starts_stops_and_restarts_the_claude_session_of_a_proto(self):
        self.add_proto("shop")
        for action, done in (("start", "Started"), ("stop", "Stopped"), ("restart", "Restarted")):
            with self.subTest(action=action):
                self.log.write_text("")
                result = self.nebula("session", action, "shop")
                self.assertEqual(result.returncode, 0, result.stderr)
                # Only started or stopped: whether it starts at boot stays as it was.
                self.assertEqual(self.session_calls(), [f"systemctl --user {action} claude-rc@shop.service"])
                self.assertIn(f"{done} the Claude session of shop", result.stdout)

    def test_starts_and_restarts_the_nursery(self):
        for action, done in (("start", "Started"), ("restart", "Restarted")):
            with self.subTest(action=action):
                self.log.write_text("")
                result = self.nebula("session", action, "nursery")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.session_calls(), [f"systemctl --user {action} claude-rc@nursery.service"])
                self.assertIn(f"{done} the Nursery", result.stdout)

    def test_never_stops_the_nursery(self):
        result = self.nebula("session", "stop", "nursery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the Nursery cannot be stopped", result.stderr)
        self.assertEqual(self.session_calls(), [])

    def test_refuses_the_session_of_a_proto_that_does_not_exist(self):
        self.add_proto("shop")
        (self.protos / "notes.txt").write_text("not a Proto")
        for action in ("start", "stop", "restart"):
            # After "--", even "-x" is a name, refused like any unknown one.
            for name in ("ghost", "notes.txt", "..", "-x", "Shop"):
                with self.subTest(action=action, name=name):
                    result = self.nebula("session", action, "--", name)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"no Proto named '{name}'", result.stderr)
        self.assertEqual(self.session_calls(), [])

    def test_gives_the_message_of_systemctl_when_it_fails(self):
        self.add_proto("shop")
        failure = "Failed to start claude-rc@shop.service: Unit claude-rc@.service not found."
        for action in ("start", "stop", "restart"):
            with self.subTest(action=action):
                result = self.nebula("session", action, "shop", FAKE_SYSTEMCTL_FAILS=failure)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"nebula: error: could not {action} the Claude session of shop: {failure}",
                              result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_refuses_an_unknown_session_action(self):
        result = self.nebula("session", "delete", "shop")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.session_calls(), [])

    # --- proto delete -----------------------------------------------------------

    def delete(self, *args, **env):
        return self.nebula("proto", "delete", *args, **env)

    def acting_calls(self):
        """The calls that act: reading the remote of git, to name the repository that stays, acts on nothing."""
        return [call for call in self.calls() if not call.startswith("git ")]

    def test_deletes_a_proto_its_session_its_containers_and_its_folder(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The session first, which may write in the folder; then the containers, Previews included;
        # the volumes stay.
        self.assertEqual(self.acting_calls(), [
            "systemctl --user disable --now claude-rc@shop.service",
            f"docker compose down --remove-orphans @ {folder.resolve()}",
        ])
        self.assertFalse(folder.exists())
        self.assertIn("Deleted shop", result.stdout)
        self.assertIn("volumes", result.stdout)

    def test_deletes_the_volumes_of_a_proto_only_when_asked(self):
        folder = self.add_compose_proto("shop")
        result = self.delete("--volumes", "shop", FAKE_VOLUMES="shop_data shop_old")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.compose_calls(), [f"docker compose down --remove-orphans --volumes @ {folder.resolve()}"])
        # Every volume of its compose project, even one its compose file no longer declares.
        volume_calls = [call.split(" @ ")[0] for call in self.calls() if call.startswith("docker volume ")]
        self.assertEqual(volume_calls, [
            "docker volume ls --quiet --filter label=com.docker.compose.project=shop",
            "docker volume rm shop_data shop_old",
        ])
        self.assertFalse(folder.exists())
        self.assertIn("and its volumes", result.stdout)

    def test_keeps_the_volumes_without_the_option(self):
        self.add_compose_proto("shop")
        self.assertEqual(self.delete("shop", FAKE_VOLUMES="shop_data").returncode, 0)
        self.assertFalse([call for call in self.calls() if call.startswith("docker volume ")])

    def test_deletes_the_volumes_of_a_proto_that_no_longer_has_a_compose_file(self):
        folder = self.add_proto("blog")
        result = self.delete("--volumes", "blog", FAKE_VOLUMES="blog_data")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("docker volume rm blog_data", [call.split(" @ ")[0] for call in self.calls()])
        self.assertFalse(folder.exists())

    def test_removes_no_volume_when_the_project_has_none(self):
        self.add_compose_proto("shop")
        self.assertEqual(self.delete("--volumes", "shop").returncode, 0)
        self.assertNotIn("docker volume rm", "\n".join(self.calls()))

    def test_never_deletes_the_repository_on_github(self):
        self.nebula("proto", "create", "shop")
        self.log.write_text("")
        result = self.delete("shop", FAKE_GIT_REMOTES=f"shop=https://github.com/{ORG}/shop.git")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("gh ")])
        self.assertIn(f"https://github.com/{ORG}/shop stays on GitHub", result.stdout)
        self.assertIn("backup", result.stdout)

    def test_deletes_a_proto_without_a_compose_file_without_docker(self):
        folder = self.add_proto("blog")
        result = self.delete("blog")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.acting_calls(), ["systemctl --user disable --now claude-rc@blog.service"])
        self.assertFalse(folder.exists())

    def test_the_name_and_the_subdomains_of_a_deleted_proto_are_free_again(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80", "--subdomain", "store")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(self.nebula("proto", "list", "--json").stdout.count('"name"'), 0)
        self.assertEqual(self.nebula("proto", "create", "--local", "shop").returncode, 0)
        self.assertEqual(self.nebula("proto", "create", "--local", "store").returncode, 0)

    def test_erases_the_files_a_container_left_that_dev_cannot_remove(self):
        folder = self.add_compose_proto("shop")
        locked = folder / "node_modules"
        (locked / "left-pad").mkdir(parents=True)
        (locked / "left-pad" / "index.js").write_text("module.exports = 1\n")
        locked.chmod(0o555)
        self.addCleanup(lambda: locked.exists() and locked.chmod(0o755))
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(folder.exists())
        # A throwaway container, without network, empties the folder; dev then removes it.
        runs = [call for call in self.calls() if call.startswith("docker run ")]
        self.assertEqual(len(runs), 1)
        self.assertIn("--rm --network none", runs[0])
        self.assertIn(f"--volume {folder}:/proto", runs[0])

    def test_refuses_to_delete_a_proto_that_does_not_exist(self):
        self.add_proto("shop")
        (self.protos / "notes.txt").write_text("not a Proto")
        # After "--", even "-x" is a name, refused like any unknown one.
        for name in ("ghost", "notes.txt", "..", ".", "-x", "Shop", "nursery", ""):
            with self.subTest(name=name):
                result = self.delete("--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"no Proto named '{name}'", result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertTrue((self.protos / "shop").is_dir())
        self.assertTrue((self.protos / "notes.txt").is_file())

    def test_refuses_to_delete_a_proto_that_is_a_symbolic_link(self):
        elsewhere = self.root / "elsewhere"
        (elsewhere / "keep").mkdir(parents=True)
        (self.protos / "shop").symlink_to(elsewhere)
        result = self.delete("shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("symbolic link", result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertTrue((elsewhere / "keep").is_dir())

    def test_keeps_the_folder_when_the_session_cannot_be_stopped(self):
        folder = self.add_compose_proto("shop")
        failure = "Failed to disable unit: Access denied"
        result = self.delete("shop", FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not stop the Claude session of shop: {failure}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.compose_calls(), [])
        self.assertTrue(folder.is_dir())

    def test_keeps_the_folder_when_docker_compose_cannot_remove_the_containers(self):
        folder = self.add_compose_proto("shop")
        failure = "Cannot connect to the Docker daemon"
        result = self.delete("shop", FAKE_COMPOSE_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not remove the containers of shop: {failure}", result.stderr)
        self.assertIn("try again", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(folder.is_dir())

    def test_deletes_a_half_deleted_proto_again(self):
        # Its session already disabled, its containers already removed: deleting it again ends the job.
        folder = self.add_compose_proto("shop")
        self.assertEqual(self.delete("shop").returncode, 0)
        folder.mkdir()
        (folder / "left.txt").write_text("left over")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertFalse(folder.exists())

    # --- docker clean -----------------------------------------------------------

    def df(self, images=("5", "2", "1.234GB (40%)"), containers=("4", "1", "12.5kB (2%)"),
           build_cache=("30", "0", "512MB")):
        """The summary of docker system df in JSON lines: (total count, active, reclaimable) of each kind."""
        rows = [
            {"Type": kind, "TotalCount": total, "Active": active, "Size": "9GB", "Reclaimable": reclaimable}
            for kind, (total, active, reclaimable) in (
                ("Images", images), ("Containers", containers),
                ("Local Volumes", ("3", "1", "2GB (66%)")), ("Build Cache", build_cache),
            )
        ]
        return "\n".join(json.dumps(row) for row in rows)

    def docker_calls(self):
        return [call.split(" @ ")[0] for call in self.calls() if call.startswith("docker ")]

    def test_estimates_in_json_the_space_a_clean_frees(self):
        result = self.nebula("docker", "clean", "--dry-run", FAKE_DF=self.df())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "images": {"count": 3, "bytes": 1_234_000_000},
            "containers": {"count": 3, "bytes": 12_500},
            "build_cache": {"count": 30, "bytes": 512_000_000},
            "total": 1_746_012_500,
        })
        # It only reads: nothing is removed, and the volumes are not even counted.
        self.assertEqual(self.docker_calls(), ["docker system df --format {{json .}}"])

    def test_estimates_nothing_to_free_on_a_clean_docker(self):
        df = self.df(images=("2", "2", "0B (0%)"), containers=("1", "1", "0B (0%)"), build_cache=("0", "0", "0B"))
        result = self.nebula("docker", "clean", "--dry-run", FAKE_DF=df)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["total"], 0)

    def test_cleans_unused_images_stopped_containers_and_the_build_cache_never_volumes(self):
        result = self.nebula("docker", "clean")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The images first, as docker system df counts them: those of a stopped container stay.
        self.assertEqual(self.docker_calls(), [
            "docker image prune --all --force",
            "docker container prune --force",
            "docker builder prune --all --force",
        ])
        self.assertIn("1.5GB", result.stdout)
        self.assertIn("No volume was touched", result.stdout)

    def test_gives_the_message_of_docker_when_a_clean_fails(self):
        failure = "Cannot connect to the Docker daemon"
        for args, env in ((("docker", "clean"), {"FAKE_DOCKER_RM_FAILS": failure}),
                          (("docker", "clean", "--dry-run"), {"FAKE_DF_FAILS": failure})):
            with self.subTest(args=args):
                result = self.nebula(*args, **env)
                self.assertEqual(result.returncode, 1)
                self.assertIn(failure, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("docker volume", "\n".join(self.calls()))

    # --- volumes ----------------------------------------------------------------

    def volume_env(self, volumes, containers=(), sizes=None):
        """The volumes as (name, compose project), the containers as (name, state, mounts), and the
        sizes docker system df -v gives them."""
        sizes = sizes or {}
        return {
            "FAKE_VOLUME_LIST": "\n".join(f"{name}\t{project}" for name, project in volumes),
            "FAKE_CONTAINERS": "\n".join(f"{name}\t{state}\t{','.join(mounts)}" for name, state, mounts in containers),
            "FAKE_DF_VERBOSE": json.dumps({
                "Images": [], "Containers": [], "BuildCache": [],
                "Volumes": [{"Name": name, "Links": "0", "Size": sizes.get(name, "N/A")} for name, _ in volumes],
            }),
        }

    def shop_volumes(self):
        """shop runs with its database; blog is stopped; old was deleted; scratch has no Proto."""
        for name in ("shop", "blog"):
            (self.protos / name).mkdir(exist_ok=True)
        return self.volume_env(
            [("shop_db", "shop"), ("blog_db", "blog"), ("blog_cache", "blog"), ("old_db", "old"), ("scratch", "")],
            [("shop-db-1", "running", ["shop_db", "/home/dev/protos/shop/site"]),
             ("blog-db-1", "exited", ["blog_db"])],
            {"shop_db": "1.5GB", "blog_db": "12.3kB", "old_db": "250MB", "scratch": "0B"},
        )

    def volume_list(self, **env):
        result = self.nebula("volume", "list", "--json", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return {volume["name"]: volume for volume in json.loads(result.stdout)["volumes"]}

    def test_lists_the_volumes_in_json_with_their_proto_size_and_status(self):
        volumes = self.volume_list(**self.shop_volumes())
        self.assertEqual(list(volumes), ["blog_cache", "blog_db", "old_db", "scratch", "shop_db"])
        self.assertEqual(volumes["shop_db"], {
            "name": "shop_db", "proto": "shop", "size": 1_500_000_000, "status": "used",
            "containers": [{"name": "shop-db-1", "state": "running"}],
        })
        # A stopped container still uses its volume.
        self.assertEqual(volumes["blog_db"]["status"], "used")
        self.assertEqual(volumes["blog_db"]["size"], 12_300)
        # A volume of an existing Proto stays used without a container: a clean removed them, and
        # the next start creates them again.
        self.assertEqual(volumes["blog_cache"]["status"], "used")
        self.assertIsNone(volumes["blog_cache"]["size"])
        # Orphans: no container, and a Proto that no longer exists, or none at all.
        self.assertEqual((volumes["old_db"]["proto"], volumes["old_db"]["status"]), ("old", "orphan"))
        self.assertEqual((volumes["scratch"]["proto"], volumes["scratch"]["status"]), (None, "orphan"))
        self.assertEqual(self.docker_calls(), [
            'docker volume ls --format {{.Name}}\t{{.Label "com.docker.compose.project"}}',
            "docker container ls --all --no-trunc --format {{.Names}}\t{{.State}}\t{{.Mounts}}",
            "docker system df -v --format {{json .}}",
        ])

    def test_a_volume_of_a_proto_that_names_its_compose_project_is_never_an_orphan(self):
        # Its compose file sets name: crm, not the name of its folder.
        folder = self.add_compose_proto("shop")
        (folder / "fake-compose.json").write_text(json.dumps({"name": "crm", "services": {"web": {}}}))
        volumes = self.volume_list(**self.volume_env([("crm_db", "crm"), ("gone_db", "gone")]))
        self.assertEqual(volumes["crm_db"]["status"], "used")
        self.assertEqual(volumes["gone_db"]["status"], "orphan")

    def test_lists_no_volume_as_an_empty_list(self):
        self.assertEqual(self.volume_list(**self.volume_env([])), {})

    def test_lists_the_volumes_as_a_table(self):
        result = self.nebula("volume", "list", **self.shop_volumes())
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0].split(), ["VOLUME", "PROTO", "SIZE", "STATUS"])
        shop = next(line for line in lines if line.startswith("shop_db"))
        self.assertEqual(shop.split(), ["shop_db", "shop", "1.5", "GB", "used", "(running)"])
        self.assertIn("orphan", next(line for line in lines if line.startswith("old_db")))

    def test_says_why_docker_cannot_list_the_volumes(self):
        result = self.nebula("volume", "list", "--json", FAKE_DF_FAILS="Cannot connect to the Docker daemon",
                             **self.volume_env([("shop_db", "shop")]))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Cannot connect to the Docker daemon", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_deletes_a_volume_no_container_uses(self):
        result = self.nebula("volume", "delete", "old_db", **self.shop_volumes())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.docker_calls()[-1], "docker volume rm old_db")
        self.assertIn("Deleted the volume old_db", result.stdout)

    def test_refuses_to_delete_a_volume_a_running_container_uses(self):
        result = self.nebula("volume", "delete", "shop_db", **self.shop_volumes())
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop_db is used by the running container shop-db-1", result.stderr)
        self.assertIn("stop shop first: nebula proto stop shop", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse([call for call in self.docker_calls() if " rm " in call])

    def test_deletes_a_volume_of_a_stopped_proto_with_its_stopped_containers(self):
        # Docker refuses to remove a volume a container still has: the stopped ones go first, and
        # the next start of the Proto creates them again.
        result = self.nebula("volume", "delete", "blog_db", **self.shop_volumes())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.docker_calls()[-2:], ["docker container rm blog-db-1", "docker volume rm blog_db"])
        self.assertIn("blog-db-1", result.stdout)

    def test_refuses_to_delete_a_volume_a_running_container_of_no_proto_uses(self):
        env = self.volume_env([("cache", "")], [("helper", "running", ["cache"])])
        result = self.nebula("volume", "delete", "cache", **env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("cache is used by the running container helper: stop it first", result.stderr)

    def test_refuses_to_delete_a_volume_that_does_not_exist(self):
        for name in ("ghost", "-x", "", "shop"):
            with self.subTest(name=name):
                result = self.nebula("volume", "delete", "--", name, **self.shop_volumes())
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"no volume named '{name}'", result.stderr)
        self.assertFalse([call for call in self.docker_calls() if " rm " in call])

    def test_gives_the_message_of_docker_when_it_cannot_delete_a_volume(self):
        failure = "Error response from daemon: remove old_db: volume is in use"
        result = self.nebula("volume", "delete", "old_db", FAKE_DOCKER_RM_FAILS=failure, **self.shop_volumes())
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not delete the volume old_db: {failure}", result.stderr)

    def test_purges_the_orphan_volumes_only(self):
        result = self.nebula("volume", "prune", **self.shop_volumes())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call for call in self.docker_calls() if " rm " in call], ["docker volume rm old_db scratch"])
        self.assertIn("old_db, scratch", result.stdout)

    def test_purges_the_given_orphan_volumes_only(self):
        result = self.nebula("volume", "prune", "--", "scratch", **self.shop_volumes())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call for call in self.docker_calls() if " rm " in call], ["docker volume rm scratch"])

    def test_purges_nothing_when_a_given_volume_is_no_longer_an_orphan(self):
        # The list shown is out of date: a Proto took the volume since. Nothing goes.
        for name, message in (("blog_cache", "blog_cache is not an orphan"), ("ghost", "no volume named 'ghost'")):
            with self.subTest(name=name):
                result = self.nebula("volume", "prune", "--", "old_db", name, **self.shop_volumes())
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
        self.assertFalse([call for call in self.docker_calls() if " rm " in call])

    def test_purges_nothing_without_orphans(self):
        env = self.volume_env([("shop_db", "shop")], [("shop-db-1", "running", ["shop_db"])])
        self.add_proto("shop")
        result = self.nebula("volume", "prune", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No orphan volumes", result.stdout)
        self.assertFalse([call for call in self.docker_calls() if " rm " in call])

    # --- configuration --------------------------------------------------------

    def test_fails_clearly_without_its_configuration(self):
        result = self.nebula("proto", "list", NEBULA_CONFIG=str(self.root / "missing.conf"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
