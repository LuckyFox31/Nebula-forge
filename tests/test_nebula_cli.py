"""Tests of the nebula CLI (roles/nebula_cli/files/nebula), called as a command in a temporary folder.

GitHub (gh), systemd (systemctl, systemd-analyze), Docker (docker) and the remotes of git are
replaced by fake executables put first in the PATH: they log their arguments and act like the real ones just enough
for the CLI.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import base64
import fcntl
import functools
import hashlib
import http.server
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import zlib

CLI = pathlib.Path(__file__).parent.parent / "roles/nebula_cli/files/nebula"
ORG = "my-protos"
DOMAIN = "example.com"

# gh: "repo view" finds the repositories listed in FAKE_GH_REPOS; "repo clone" clones the bare
# repository <owner>/<name> of FAKE_GH_REMOTES, with the flags of git given after "--", or else
# creates the folder, like a clone of an empty repository, or fails with FAKE_GH_CLONE_FAILS; the command
# FAKE_GH_CLONED_RUNS, if any, runs with the first kind; with flags of git, as nebula skill clones,
# a repository missing from FAKE_GH_REMOTES is not found, as GitHub says of a repository that does not
# exist or that the token cannot read; "api --method POST orgs/<org>/repos -f name=<name> ..." creates
# a repository, and fails when FAKE_GH_CREATE_FAILS is set. "api repos/<owner>/<name>/commits/<ref>" prints
# the commit of ref (HEAD: the default branch) on that bare repository, or fails as GitHub does when it has
# none. The token each call came with, GH_TOKEN, is logged apart, in FAKE_LOG.tokens, before the call.
FAKE_GH = """\
#!/bin/sh
echo "gh $*" >> "$FAKE_LOG"
echo "${GH_TOKEN:-none} gh $*" >> "$FAKE_LOG.tokens"
case "$1 $2 $3 $4" in
  "api --method POST orgs/"*"/repos")
    if [ -n "$FAKE_GH_CREATE_FAILS" ]; then
      echo "gh: Resource not accessible by integration (HTTP 403)" >&2
      exit 1
    fi
    # Its answer, as JSON, with the numeric id of the repository: that of its name, or FAKE_GH_CREATED.
    PYTHON -c 'import json, sys, zlib; print(sys.argv[2] or json.dumps({"private": True, "id": zlib.crc32(sys.argv[1].encode()) + 1}))' \\
      "${6#name=}" "$FAKE_GH_CREATED"
    exit 0 ;;
esac
case "$1 $2" in
  "repo view")
    for repo in $FAKE_GH_REPOS; do
      [ "$3" = "$repo" ] && exit 0
    done
    echo "GraphQL: Could not resolve to a Repository with the name '$3'." >&2
    exit 1 ;;
  "repo clone")
    if [ -n "$FAKE_GH_CLONE_FAILS" ]; then
      echo "$FAKE_GH_CLONE_FAILS" >&2
      exit 1
    fi
    repo="$3" folder="$4"
    shift 4
    [ "$1" = "--" ] && shift
    if [ -d "$FAKE_GH_REMOTES/$repo" ]; then
      [ -n "$FAKE_GH_CLONED_RUNS" ] && sh -c "$FAKE_GH_CLONED_RUNS"
      exec git clone --quiet "$@" "$FAKE_GH_REMOTES/$repo" "$folder"
    fi
    if [ $# -gt 0 ]; then
      echo "GraphQL: Could not resolve to a Repository with the name '$repo'. (repository)" >&2
      exit 1
    fi
    mkdir -p "$folder/.git" ;;
  "pr "*)
    exec "$(dirname "$0")/fake-gh-pr" "$@" ;;
  "api "*)
    path="${2#repos/}" ref="${2##*/commits/}"
    repo="${path%/commits/*}"
    if [ -d "$FAKE_GH_REMOTES/$repo" ] && git -C "$FAKE_GH_REMOTES/$repo" rev-parse --verify --quiet "$ref^{commit}"; then
      exit 0
    fi
    echo "gh: Not Found (HTTP 404)" >&2
    exit 1 ;;
esac
"""

# gh pr: the pull requests live in the JSON file FAKE_GH_PRS, a list of objects. "pr list --repo R
# --head H --state open --json ..." prints the open ones of R from H; "pr create --repo R --draft
# --base B --head H --title T --body-file -" adds one, its body read on its input, and prints its URL,
# refused like on GitHub when H is not on the bare repository R of FAKE_GH_REMOTES or already has an
# open pull request; "pr edit N --repo R --body-file -" replaces its body. "pr create" and "pr edit"
# fail with the message of FAKE_GH_PR_FAILS when it is set.
FAKE_GH_PR = """\
#!PYTHON
import json, os, pathlib, subprocess, sys
action, args = sys.argv[2], sys.argv[3:]
def option(name):
    return args[args.index(name) + 1] if name in args else None
path = pathlib.Path(os.environ["FAKE_GH_PRS"])
prs = json.loads(path.read_text()) if path.exists() else []
repo, head = option("--repo"), option("--head")
if action == "list":
    print(json.dumps([{"number": pr["number"], "url": pr["url"]} for pr in prs
                      if pr["repo"] == repo and pr["head"] == head and pr["state"] == "OPEN"]))
    sys.exit(0)
if os.environ.get("FAKE_GH_PR_FAILS"):
    print(os.environ["FAKE_GH_PR_FAILS"], file=sys.stderr)
    sys.exit(1)
body = sys.stdin.read() if option("--body-file") == "-" else None
if action == "create":
    remote = pathlib.Path(os.environ["FAKE_GH_REMOTES"]) / repo
    branch = subprocess.run(["git", "-C", str(remote), "rev-parse", "--verify", "--quiet", f"refs/heads/{head}"],
                            capture_output=True)
    if branch.returncode != 0:
        print("pull request create failed: Head sha can't be blank, Head ref must be a branch", file=sys.stderr)
        sys.exit(1)
    if any(pr["repo"] == repo and pr["head"] == head and pr["state"] == "OPEN" for pr in prs):
        print(f"a pull request for branch \\"{head}\\" into branch \\"{option('--base')}\\" already exists", file=sys.stderr)
        sys.exit(1)
    number = len(prs) + 1
    url = f"https://github.com/{repo}/pull/{number}"
    prs.append({"number": number, "url": url, "repo": repo, "head": head, "base": option("--base"),
                "draft": "--draft" in args, "title": option("--title"), "body": body, "state": "OPEN"})
    print(url)
elif action == "edit":
    number = int(args[0])
    for pr in prs:
        if pr["repo"] == repo and pr["number"] == number:
            pr["body"] = body
path.write_text(json.dumps(prs))
"""

# systemctl: the sessions listed in FAKE_ACTIVE are active, the others inactive, and "show" gives
# FAKE_SESSION_STARTED as when each active one started; "start", "stop",
# "restart", "enable" and "disable" fail with the message of FAKE_SYSTEMCTL_FAILS when it is set.
# The units of the Pulsars (nebula-pulse@) keep their state in the folder FAKE_UNITS, as systemd
# would: "enable" and "disable" (with --now, "start" and "stop" too) change it, "is-enabled" and
# "is-active" read it.
FAKE_SYSTEMCTL = """\
#!/bin/sh
echo "systemctl $*" >> "$FAKE_LOG"
case "$2" in
  start|stop|restart|enable|disable)
    if [ -n "$FAKE_SYSTEMCTL_FAILS" ]; then
      echo "$FAKE_SYSTEMCTL_FAILS" >&2
      exit 1
    fi ;;
esac
for unit; do :; done
case "$unit" in
  nebula-pulse@*)
    mkdir -p "$FAKE_UNITS/enabled" "$FAKE_UNITS/active"
    case "$2 $3" in
      "enable --now") touch "$FAKE_UNITS/enabled/$unit" "$FAKE_UNITS/active/$unit" ;;
      "enable "*) touch "$FAKE_UNITS/enabled/$unit" ;;
      "disable --now") rm -f "$FAKE_UNITS/enabled/$unit" "$FAKE_UNITS/active/$unit" ;;
      "disable "*) rm -f "$FAKE_UNITS/enabled/$unit" ;;
      "start "*) touch "$FAKE_UNITS/active/$unit" ;;
      "stop "*) rm -f "$FAKE_UNITS/active/$unit" ;;
      "is-enabled "*)
        [ -e "$FAKE_UNITS/enabled/$unit" ] && echo enabled && exit 0
        echo disabled
        exit 1 ;;
      "is-active "*)
        [ -e "$FAKE_UNITS/active/$unit" ] && echo active && exit 0
        echo inactive
        exit 3 ;;
    esac
    exit 0 ;;
esac
if [ "$2" = "show" ]; then
  for session in $FAKE_ACTIVE; do
    [ "$unit" = "claude-rc@$session.service" ] && echo "$FAKE_SESSION_STARTED" && exit 0
  done
  exit 0
fi
if [ "$2" = "is-active" ]; then
  for session in $FAKE_ACTIVE; do
    [ "$3" = "claude-rc@$session.service" ] && echo active && exit 0
  done
  echo inactive
  exit 3
fi
"""

# docker: "compose config" prints the configuration of the Proto in JSON, from its fake-compose.json
# or from FAKE_COMPOSE_CONFIG, else the single web service of the docker-compose.yml of
# add_compose_proto unless FAKE_COMPOSE_UNREADABLE is set, or fails without them like in a folder
# without a compose file;
# "image inspect" prints FAKE_IMAGE_PORTS, the ports the image declares; "compose ps --all" prints
# the containers of the Proto from its fake-ps.json, and "compose ps" alone FAKE_RUNNING, the
# running services; "compose logs" prints FAKE_LOGS, the lines of the service; "compose up",
# "compose stop", "compose down" (with --project-name too) and "compose logs" fail with the message of FAKE_COMPOSE_FAILS when
# it is set; "run" runs the command of the container in place, see FAKE_DOCKER_RUN;
# "volume create" creates a volume in FAKE_DOCKER_ROOT, as Docker under userns-remap does, with its labels in its
# labels file, or fails with FAKE_VOLUME_CREATE_FAILS, and "volume inspect" prints where its data is; "volume ls" prints FAKE_VOLUMES, the volumes of the project it filters on, and "compose
# config" prints the name of the project in JSON. For the disk of Docker: "volume ls --format" prints
# FAKE_VOLUME_LIST, a volume and its compose project per line; "container ls" prints FAKE_CONTAINERS,
# a container, its state and its mounts per line; "system df" prints FAKE_DF, and "system df -v"
# FAKE_DF_VERBOSE, or fail with FAKE_DF_FAILS; "volume rm" and the prunes fail with
# FAKE_DOCKER_RM_FAILS. "compose down" first runs the command FAKE_COMPOSE_DOWN_RUNS, if any: what
# another nebula does meanwhile; "compose config" ends with FAKE_COMPOSE_CONFIG_RUNS likewise. The networks live in the folder FAKE_NETWORKS, a file per network that
# lists the containers connected to it: "network inspect" finds them, "network create", "connect",
# "disconnect" and "rm" change them as Docker would, and fail with FAKE_NETWORK_FAILS when it is set;
# "container ls --filter label=nebula.code-server" prints FAKE_CODE_SERVERS, the Protos whose code-server runs;
# "exec traefik wget" asks the API of Traefik for a router: it has none for the first FAKE_TRAEFIK_UNROUTED asks
# (never: for none), then has it enabled; "container inspect --format {{.State.Running}}" finds FAKE_RUNNING_CONTAINER
# running, as the enclosures of FAKE_ENCLOSURES;
# "container inspect" prints the networks of a container, proxy and those it is connected to, or fails
# like for a missing container when FAKE_NO_TRAEFIK is set. "compose ps --quiet ... <service>" prints the
# container <proto>-<service>-1 when the service is in FAKE_RUNNING, and "compose ps --quiet --status running" those
# of every service in it, each started at FAKE_STARTED_AT for "container inspect --format {{.State.StartedAt}}"; with FAKE_COMPOSE_UP_JOINS, "compose up"
# connects the containers of the services it names to proto-<proto>, as the override of nebula has it.
# Each call is logged with the folder it runs in.
FAKE_DOCKER = """\
#!/bin/sh
echo "docker $* @ $PWD${DOCKER_HOST:+ via $DOCKER_HOST}" >> "$FAKE_LOG"
for last; do :; done
if [ "$1" = stop ] || [ "$1" = rm ]; then
  [ -f "$FAKE_RUNNING_ENCLOSURES/$last" ] && kill -TERM -"$(cat "$FAKE_RUNNING_ENCLOSURES/$last")" 2>/dev/null
  exit 0
fi
case "$1 $2" in
  "network create"|"network connect"|"network disconnect"|"network rm")
    if [ -n "$FAKE_NETWORK_FAILS" ]; then
      echo "$FAKE_NETWORK_FAILS" >&2
      exit 1
    fi ;;
esac
if [ "$1" = "create" ]; then
  : > "$FAKE_ENCLOSURE_ENV"
  previous=
  for argument; do
    if [ "$previous" = --env ] && [ "${argument#*=}" = "$argument" ]; then
      eval "value=\\$$argument"
      printf '%s=%s\\n' "$argument" "$value" >> "$FAKE_ENCLOSURE_ENV"
    fi
    previous=$argument
  done
  echo "0123abcd"
  exit 0
fi
if [ "$1 $2 $3" = "network ls --quiet" ]; then
  for network in $FAKE_PROJECT_NETWORKS; do echo "$network"; done
  exit 0
fi
if [ "$1 $2 $3 $4" = "container inspect --format {{.State.StartedAt}}" ]; then
  shift 4
  for container; do echo "${FAKE_STARTED_AT:-2020-01-01T00:00:00.123456789Z}"; done
  exit 0
fi
if [ "$1 $2 $3" = "exec traefik wget" ]; then
  asked=$(cat "$FAKE_LOG.traefik" 2>/dev/null || echo 0)
  echo $((asked + 1)) > "$FAKE_LOG.traefik"
  if [ "$FAKE_TRAEFIK_UNROUTED" = never ] || [ "$asked" -lt "${FAKE_TRAEFIK_UNROUTED:-0}" ]; then
    echo "wget: server returned error: HTTP/1.1 404 Not Found" >&2
    exit 1
  fi
  echo '{"status": "enabled", "name": "'"${last##*/}"'"}'
  exit 0
fi
if [ "$1 $2 $3 $4" = "container inspect --format {{.State.Running}}" ]; then
  [ -n "$FAKE_RUNNING_CONTAINER" ] && [ "$last" = "$FAKE_RUNNING_CONTAINER" ] && echo true && exit 0
  for enclosure in $FAKE_ENCLOSURES; do
    [ "nebula-enclosure-$enclosure" = "$last" ] && echo true && exit 0
  done
  echo "Error response from daemon: No such container: $last" >&2
  exit 1
fi
if [ "$1 $2 $3 $4" = "container inspect --format {{json .}}" ]; then
  printf '%s\\n' "$FAKE_CONTAINER"
  exit 0
fi
case "$1 $2" in
  "network inspect")
    [ -f "$FAKE_NETWORKS/$last" ] && echo "$last" && exit 0
    echo "Error response from daemon: network $last not found" >&2
    exit 1 ;;
  "network create")
    mkdir -p "$FAKE_NETWORKS"
    : > "$FAKE_NETWORKS/$last"
    exit 0 ;;
  "network connect")
    for argument; do [ "$argument" = "$last" ] || network="$argument"; done
    [ -f "$FAKE_NETWORKS/$network" ] || { echo "Error response from daemon: network $network not found" >&2; exit 1; }
    echo "$last" >> "$FAKE_NETWORKS/$network"
    exit 0 ;;
  "network disconnect")
    network="$3"
    if ! grep -qx "$last" "$FAKE_NETWORKS/$network" 2>/dev/null; then
      echo "Error response from daemon: container $last is not connected to network $network" >&2
      exit 1
    fi
    grep -vx "$last" "$FAKE_NETWORKS/$network" > "$FAKE_NETWORKS/.left"
    mv "$FAKE_NETWORKS/.left" "$FAKE_NETWORKS/$network"
    exit 0 ;;
  "network rm")
    [ -f "$FAKE_NETWORKS/$last" ] || { echo "Error response from daemon: network $last not found" >&2; exit 1; }
    if [ -s "$FAKE_NETWORKS/$last" ]; then
      echo "Error response from daemon: error while removing network: network $last has active endpoints" >&2
      exit 1
    fi
    rm "$FAKE_NETWORKS/$last"
    exit 0 ;;
  "container inspect")
    if [ -n "$FAKE_NO_TRAEFIK" ]; then
      echo "Error: No such container: $last" >&2
      exit 1
    fi
    printf 'proxy '
    for file in "$FAKE_NETWORKS"/*; do
      [ -f "$file" ] && grep -qx "$last" "$file" && printf '%s ' "$(basename "$file")"
    done
    echo
    exit 0 ;;
esac
if [ "$1 $2" = "compose down" ] && [ -n "$FAKE_COMPOSE_DOWN_RUNS" ]; then
  sh -c "$FAKE_COMPOSE_DOWN_RUNS"
fi
if [ "$1 $2 $4" = "compose --project-name down" ] && [ -n "$FAKE_COMPOSE_FAILS" ]; then
  echo "$FAKE_COMPOSE_FAILS" >&2
  exit 1
fi
if [ "$1 $2 $3" = "volume ls --format" ]; then
  [ -n "$FAKE_VOLUME_LIST" ] && printf '%s\\n' "$FAKE_VOLUME_LIST"
  exit 0
fi
if [ "$1 $2" = "volume ls" ]; then
  for volume in $FAKE_VOLUMES; do echo "$volume"; done
  exit 0
fi
if [ "$1 $2 $3 $4" = "container ls --filter label=nebula.code-server" ]; then
  for proto in $FAKE_CODE_SERVERS; do echo "$proto"; done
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
    case "$1 $2" in
      "image prune") printf 'Deleted Images:\nuntagged: shop-web:latest\n\nTotal reclaimed space: 1.5GB\n' ;;
      "container prune") printf 'Deleted Containers:\n4f9c1e0b7a2d\n\nTotal reclaimed space: 12.5kB\n' ;;
      "builder prune") printf 'ID\tRECLAIMABLE\tSIZE\tLAST ACCESSED\nq1w2e3\ttrue\t512MB\t2 days ago\nTotal:\t512MB\n' ;;
    esac
    exit 0 ;;
esac
if [ "$1" = "run" ]; then
  exec "$(dirname "$0")/fake-docker-run" "$@"
fi
if [ "$1 $2" = "volume inspect" ]; then
  if [ -d "$FAKE_DOCKER_ROOT/400000.400000/volumes/$last" ]; then
    echo "$FAKE_DOCKER_ROOT/400000.400000/volumes/$last/_data"
    exit 0
  fi
  echo "Error response from daemon: get $last: no such volume" >&2
  exit 1
fi
if [ "$1 $2" = "volume create" ]; then
  if [ -n "$FAKE_VOLUME_CREATE_FAILS" ]; then
    echo "$FAKE_VOLUME_CREATE_FAILS" >&2
    exit 1
  fi
  mkdir -p "$FAKE_DOCKER_ROOT/400000.400000/volumes/$last/_data"
  shift 2
  for argument; do [ "$argument" = --label ] || [ "$argument" = "$last" ] || echo "$argument"; done \
    > "$FAKE_DOCKER_ROOT/400000.400000/volumes/$last/labels"
  echo "$last"
  exit 0
fi
case "$1 $2" in
  "compose up"|"compose stop"|"compose down"|"compose logs")
    if [ -n "$FAKE_COMPOSE_FAILS" ]; then
      echo "$FAKE_COMPOSE_FAILS" >&2
      exit 1
    fi
    if [ "$2" = "logs" ]; then
      printf '%s\\n' "$FAKE_LOGS"
    fi
    network="$FAKE_NETWORKS/proto-$(basename "$PWD")"
    if [ "$2" = "up" ] && [ -n "$FAKE_COMPOSE_UP_JOINS" ] && [ -f "$network" ]; then
      for argument; do
        case "$argument" in
          -*|compose|up) ;;
          *) echo "$(basename "$PWD")-$argument-1" >> "$network" ;;
        esac
      done
    fi ;;
  "compose config")
    [ -n "$FAKE_COMPOSE_CONFIG_RUNS" ] && trap 'sh -c "$FAKE_COMPOSE_CONFIG_RUNS"' EXIT
    if [ -f fake-compose.json ]; then
      cat fake-compose.json
      exit 0
    fi
    if [ -z "$FAKE_COMPOSE_CONFIG" ] && [ -f docker-compose.yml ] && [ -z "$FAKE_COMPOSE_UNREADABLE" ]; then
      printf '{"name": "%s", "services": {"web": {"image": "nginx"}}}\\n' "$(basename "$PWD")"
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
    if [ "$3 $4 $5" = "--quiet --status running" ]; then
      for service in $FAKE_RUNNING; do echo "$(basename "$PWD")-$service-1"; done
      exit 0
    fi
    if [ "$3" = "--quiet" ]; then
      for service in $FAKE_RUNNING; do
        [ "$service" = "$last" ] && echo "$(basename "$PWD")-$service-1"
      done
      exit 0
    fi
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

# docker run: refuses an option of find that the find of busybox lacks, as the container would; then runs
# the command of the container in place, its folders being mounted at the same path,
# with chown and stat of the container: the owners it gives are kept in the JSON file FAKE_OWNERS, files of
# the tests never change hands. With --userns host, as root of the server, nothing stops it: write
# permission is given back to its folders first. Fails as Docker does when FAKE_DOCKER_RUN_FAILS is set.
# A container of the image of the enclosures started with --detach, a code-server, only prints its id.
# The enclosure of a Pulse runs its command in place too, in its --workdir, a folder it mounts at the same path, with
# the environment a container has: its --env alone (a name alone taken from that of docker), and the FAKE_ settings,
# the PATH of the tests and their PULSE_ values, which a command reads as from a file of the clone; its process group
# noted in FAKE_RUNNING_ENCLOSURES/<name>, for docker stop and rm.
FAKE_DOCKER_RUN = """\
#!PYTHON
import os, pathlib, subprocess, sys
args = sys.argv[2:]
if os.environ.get("FAKE_DOCKER_RUN_FAILS"):
    print(os.environ["FAKE_DOCKER_RUN_FAILS"], file=sys.stderr)
    sys.exit(125)
if "ENCLOSURE_IMAGE" in args and "--detach" in args:
    # A code-server: started in the background, as Docker does; nothing of it runs here.
    print("0123abcd")
    sys.exit(0)
if "ENCLOSURE_IMAGE" in args:
    image = args.index("ENCLOSURE_IMAGE")
    options, command = args[:image], args[image + 1:]
    flags = {"--rm", "--init", "--read-only", "--interactive"}
    environment = {key: value for key, value in os.environ.items()
                   if key.startswith(("FAKE_", "PULSE_")) or key in ("PATH", "TMPDIR")}
    name = workdir = None
    mounted = []
    index = 0
    while index < len(options):
        option = options[index]
        if option in flags:
            index += 1
            continue
        value = options[index + 1]
        if option == "--env":
            key, equal, given = value.partition("=")
            if equal:
                environment[key] = given
            elif key in os.environ:
                environment[key] = os.environ[key]
        elif option == "--name":
            name = value
        elif option == "--workdir":
            workdir = value
        elif option == "--mount":
            fields = dict(field.partition("=")[::2] for field in value.split(","))
            mounted.append((fields["src"], fields["dst"]))
        index += 2
    assert (workdir, workdir) in mounted, f"{workdir} is not mounted at the same path: {mounted}"
    environment["PWD"] = workdir
    process = subprocess.Popen(command, cwd=workdir, env=environment, start_new_session=True)
    running = pathlib.Path(os.environ["FAKE_RUNNING_ENCLOSURES"])
    running.mkdir(exist_ok=True)
    (running / name).write_text(str(process.pid))
    code = process.wait()
    (running / name).unlink(missing_ok=True)
    sys.exit(128 - code if code < 0 else code)
mounts, host, index = [], False, 0
while not args[index].startswith("busybox@sha256:"):
    if args[index] == "--volume":
        source, _, target = args[index + 1].partition(":")
        assert source == target, f"{source} is not mounted at the same path"
        mounts.append(source)
    if args[index] == "--userns":
        host = args[index + 1] == "host"
    index += 2 if args[index] in ("--volume", "--userns", "--network", "--security-opt", "--cap-drop", "--cap-add") else 1
# The options of find of busybox 1.37 (find --help), the test of $SHIFT included.
BUSYBOX_FIND = {"-H", "-L", "-follow", "-xdev", "-maxdepth", "-mindepth", "-depth", "-a", "-o", "-name", "-iname",
                "-path", "-ipath", "-regex", "-type", "-executable", "-perm", "-mtime", "-atime", "-ctime", "-mmin",
                "-amin", "-cmin", "-newer", "-inum", "-samefile", "-user", "-group", "-size", "-links", "-empty",
                "-prune", "-print", "-print0", "-exec", "-ok", "-delete", "-quit"}
for script in args[index + 1:]:
    for line in script.splitlines():
        words = line.split()
        if "find" in words:
            options = [word for word in words[words.index("find"):words.index("-exec") if "-exec" in words else None]
                       if word.startswith("-")]
            unknown = [option for option in options if option not in BUSYBOX_FIND]
            if unknown:
                print(f"find: unrecognized: {unknown[0]}", file=sys.stderr)
                sys.exit(1)
if host:
    for path in mounts:
        subprocess.run(["chmod", "-R", "u+w", path])
shims = pathlib.Path(__file__).parent / "container"
environment = {**os.environ, "PATH": f"{shims}{os.pathsep}{os.environ['PATH']}"}
sys.exit(subprocess.run(args[index + 1:], env=environment).returncode)
"""

# chown and stat of the containers: "chown -h <uid>:<gid> <path>..." notes the owners in FAKE_OWNERS, one at a time, and
# "stat -c %u:%g <path>" prints them, else the real ones; "stat -c %a <path>" prints its real mode.
FAKE_CONTAINER_CHOWN = """\
#!PYTHON
import fcntl, json, os, pathlib, sys
args = [arg for arg in sys.argv[1:] if arg != "-h"]
path = pathlib.Path(os.environ["FAKE_OWNERS"])
# Two Pulses may give their clones at the same time: one change of the file at a time, replaced whole.
with open(f"{path}.lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    owners = json.loads(path.read_text()) if path.exists() else {}
    owners.update({os.path.abspath(file): args[0] for file in args[1:]})
    path.with_suffix(".new").write_text(json.dumps(owners))
    path.with_suffix(".new").replace(path)
"""
FAKE_CONTAINER_STAT = """\
#!PYTHON
import json, os, pathlib, sys
assert sys.argv[1:3] in (["-c", "%u:%g"], ["-c", "%a"]), sys.argv
path = pathlib.Path(os.environ["FAKE_OWNERS"])
owners = json.loads(path.read_text()) if path.exists() else {}
real = os.lstat(sys.argv[3])
if sys.argv[2] == "%a":
    print(format(real.st_mode & 0o7777, "o"))
    sys.exit(0)
print(owners.get(os.path.abspath(sys.argv[3]), f"{real.st_uid}:{real.st_gid}"))
"""

# setfacl: logs its arguments.
FAKE_SETFACL = """\
#!/bin/sh
echo "setfacl $*" >> "$FAKE_LOG"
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


# systemd-analyze: "calendar -- <expression>" accepts any expression, and prints when it next comes,
# in the time zone of the server then in UTC, or only once on a server in UTC (FAKE_CALENDAR_UTC), unless
# FAKE_CALENDAR_INVALID is set (it fails as for a typo) or FAKE_CALENDAR_NEVER (it never comes).
FAKE_SYSTEMD_ANALYZE = """\
#!/bin/sh
echo "systemd-analyze $*" >> "$FAKE_LOG"
if [ -n "$FAKE_CALENDAR_INVALID" ]; then
  echo "Failed to parse calendar specification '$3': Invalid argument" >&2
  exit 1
fi
echo "  Original form: $3"
echo "Normalized form: $3"
if [ -n "$FAKE_CALENDAR_NEVER" ]; then
  echo "    Next elapse: never"
elif [ -n "$FAKE_CALENDAR_UTC" ]; then
  echo "    Next elapse: Sat 2026-10-03 03:00:00 UTC"
  echo "       From now: 5h left"
else
  echo "    Next elapse: Sat 2026-10-03 03:00:00 CEST"
  echo "       (in UTC): Sat 2026-10-03 01:00:00 UTC"
  echo "       From now: 5h left"
fi
"""

# claude: appends to FAKE_CLAUDE_CALLS, one JSON line per call, its arguments, the prompt read on its
# input, the folder it runs in and its compose project; runs FAKE_CLAUDE_RUN by sh first, if set; then
# plays the scenario of FAKE_CLAUDE, printing the JSON result of claude -p --output-format json:
# "success" (FAKE_CLAUDE_MESSAGE in FAKE_CLAUDE_TURNS turns, a warning on its error output), "quota"
# (the usage limit of the subscription, as Claude Code 2.1.286 prints it), "max-turns", "error" (an
# error of the API), "crash" (no JSON, an error on its error output) or "hang" (never ends).
# claude plugin runs FAKE_CLAUDE_PLUGIN_RUN by sh first, if set, and fails as it does.
FAKE_CLAUDE = """\
#!PYTHON
import json, os, subprocess, sys, time
call = {"args": sys.argv[1:], "prompt": "" if sys.argv[1:2] == ["plugin"] else sys.stdin.read(), "cwd": os.getcwd(),
        "project": os.environ.get("COMPOSE_PROJECT_NAME"), "gh_token": os.environ.get("GH_TOKEN"),
        "nebula_env": {key: value for key, value in os.environ.items() if key.startswith("NEBULA_CREDENTIAL")},
        "git_config": [[os.environ.get(f"GIT_CONFIG_KEY_{index}"), os.environ.get(f"GIT_CONFIG_VALUE_{index}")]
                       for index in range(int(os.environ.get("GIT_CONFIG_COUNT", "0")))]}
with open(os.environ["FAKE_CLAUDE_CALLS"], "a") as calls:
    calls.write(json.dumps(call) + "\\n")
if sys.argv[1:2] == ["plugin"]:
    if os.environ.get("FAKE_CLAUDE_PLUGIN_RUN") and subprocess.run(["sh", "-c", os.environ["FAKE_CLAUDE_PLUGIN_RUN"]]).returncode:
        sys.exit("Failed to clone the repository")
    os.execv(sys.executable, [sys.executable, os.path.join(os.path.dirname(__file__), "fake-claude-plugin"), *sys.argv[2:]])
if os.environ.get("FAKE_CLAUDE_RUN"):
    subprocess.run(["sh", "-c", os.environ["FAKE_CLAUDE_RUN"]])
scenario = os.environ.get("FAKE_CLAUDE", "success")
turns = int(os.environ.get("FAKE_CLAUDE_TURNS", "3"))
result = {"type": "result", "duration_ms": 1200, "num_turns": turns, "session_id": "s1", "total_cost_usd": 0.1}
if scenario == "success":
    print("Warning: a newer version of Claude Code is available", file=sys.stderr)
    print(json.dumps({**result, "subtype": "success", "is_error": False,
                      "result": os.environ.get("FAKE_CLAUDE_MESSAGE", "All tests pass.")}))
    sys.exit(0)
if scenario == "quota":
    print(json.dumps({**result, "subtype": "success", "is_error": True, "num_turns": 1, "api_error_status": 429,
                      "result": "You've hit your session limit \\u00b7 resets 5pm (Europe/Paris)"}))
elif scenario == "max-turns":
    print(json.dumps({**result, "subtype": "error_max_turns", "is_error": True, "errors": []}))
elif scenario == "error":
    print(json.dumps({**result, "subtype": "success", "is_error": True, "api_error_status": 500,
                      "result": "API Error: 500 Internal server error"}))
elif scenario == "crash":
    print("Error: Invalid permission rule", file=sys.stderr)
elif scenario == "hang":
    print("thinking", file=sys.stderr, flush=True)
    time.sleep(30)
    print("finished", file=sys.stderr)
sys.exit(1)
"""

# claude plugin, as Claude Code 2.1.117 behaves: the marketplaces it can clone are those of the JSON object
# FAKE_CLAUDE_MARKETPLACES, {"owner/repo": {"name": ..., "plugins": {name: {"description", "version",
# "skills": [...]}}}}. What it knows is in ~/.claude/plugins/fake-state.json; a marketplace is declared, and
# a plugin enabled, in the settings.json of its scope: ~/.claude/settings.json (user), or .claude/settings.json
# of the folder it runs in (project). A plugin is copied into ~/.claude/plugins/cache, its Skills in
# skills/<name>/SKILL.md; a marketplace into ~/.claude/plugins/marketplaces/<name>, each plugin in
# plugins/<name>, listed with its version in .claude-plugin/marketplace.json. Fails as claude does, with ✘ and
# a message, when FAKE_CLAUDE_PLUGIN_FAILS is set too.
FAKE_CLAUDE_PLUGIN = """\
#!PYTHON
import json, os, pathlib, shutil, sys
args = sys.argv[1:]
home = pathlib.Path.home()
state_path = home / ".claude/plugins/fake-state.json"
state = json.loads(state_path.read_text()) if state_path.exists() else {"marketplaces": {}, "installed": []}
catalog = json.loads(os.environ.get("FAKE_CLAUDE_MARKETPLACES", "{}"))
def option(*names, default=None):
    for index, arg in enumerate(args):
        if arg in names:
            return args[index + 1]
        if arg.partition("=")[0] in names and "=" in arg:
            return arg.partition("=")[2]
    return default
def fail(message):
    print(f"\\u2718 {message}", file=sys.stderr)
    sys.exit(1)
def settings_path(scope):
    return home / ".claude/settings.json" if scope == "user" else pathlib.Path.cwd() / ".claude/settings.json"
def change_settings(scope, change):
    path = settings_path(scope)
    settings = json.loads(path.read_text()) if path.exists() else {}
    change(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2))
def enabled(record):
    path = home / ".claude/settings.json" if record["scope"] == "user" else pathlib.Path(record["projectPath"]) / ".claude/settings.json"
    settings = json.loads(path.read_text()) if path.exists() else {}
    return settings.get("enabledPlugins", {}).get(record["id"], False)
def find(plugin, scope):
    for record in state["installed"]:
        if record["id"] == plugin and record["scope"] == scope and (scope == "user" or record["projectPath"] == os.getcwd()):
            return record
    fail(f'Plugin "{plugin}" is not installed at {scope} scope')
def save():
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state))
if os.environ.get("FAKE_CLAUDE_PLUGIN_FAILS"):
    fail(os.environ["FAKE_CLAUDE_PLUGIN_FAILS"])
words = [arg for arg in args if not arg.startswith("-")]
if args[:2] == ["marketplace", "add"]:
    source = words[2]
    repository, _, ref = source.partition("#")
    if repository not in catalog:
        fail(f"Failed to add marketplace: Failed to clone marketplace repository: git@github.com:{repository}.git")
    name = catalog[repository]["name"]
    location = home / ".claude/plugins/marketplaces" / name
    for plugin, details in catalog[repository]["plugins"].items():
        for skill in details.get("skills", []):
            (location / "plugins" / plugin / "skills" / skill).mkdir(parents=True, exist_ok=True)
            (location / "plugins" / plugin / "skills" / skill / "SKILL.md").write_text(f"---\\nname: {skill}\\n---\\n")
    entries = [{"name": plugin, "source": f"./plugins/{plugin}", "description": details["description"],
                **({"version": details["version"]} if "version" in details else {})}
               for plugin, details in catalog[repository]["plugins"].items()]
    (location / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (location / ".claude-plugin/marketplace.json").write_text(json.dumps({"name": name, "plugins": entries}))
    state["marketplaces"][name] = {"repo": repository, "ref": ref or None, "installLocation": str(location)}
    scope = option("--scope", default="user")
    declared = {"source": "github", "repo": repository, **({"ref": ref} if ref else {})}
    change_settings(scope, lambda settings: settings.setdefault("extraKnownMarketplaces", {}).update({name: {"source": declared}}))
    save()
    print(f"\\u2714 Successfully added marketplace: {name} (declared in {scope} settings)")
elif args[:2] == ["marketplace", "list"]:
    print(json.dumps([{"name": name, "source": "github", "repo": known["repo"], "installLocation": known["installLocation"]}
                      for name, known in state["marketplaces"].items()]))
elif args[:2] == ["marketplace", "remove"]:
    name = words[2]
    if name not in state["marketplaces"]:
        fail(f"Marketplace '{name}' not found")
    shutil.rmtree(state["marketplaces"].pop(name)["installLocation"], ignore_errors=True)
    state["installed"] = [record for record in state["installed"] if not record["id"].endswith("@" + name)]
    for scope in ("user", "project"):
        if settings_path(scope).exists():
            def forget(settings):
                settings.get("extraKnownMarketplaces", {}).pop(name, None)
                for plugin in [plugin for plugin in settings.get("enabledPlugins", {}) if plugin.endswith("@" + name)]:
                    del settings["enabledPlugins"][plugin]
            change_settings(scope, forget)
    save()
    print(f"\\u2714 Successfully removed marketplace: {name}")
elif args[0] in ("install", "i"):
    plugin, scope = words[1], option("-s", "--scope", default="user")
    name, _, marketplace = plugin.partition("@")
    known = state["marketplaces"].get(marketplace)
    details = catalog.get(known["repo"], {}).get("plugins", {}).get(name) if known else None
    if details is None:
        fail(f'Plugin "{plugin}" not found in any configured marketplace')
    path = home / ".claude/plugins/cache" / marketplace / name / details["version"]
    for skill in details.get("skills", []):
        (path / "skills" / skill).mkdir(parents=True, exist_ok=True)
        (path / "skills" / skill / "SKILL.md").write_text(f"---\\nname: {skill}\\n---\\n")
    state["installed"].append({"id": plugin, "version": details["version"], "scope": scope, "installPath": str(path),
                               **({"projectPath": os.getcwd()} if scope == "project" else {})})
    change_settings(scope, lambda settings: settings.setdefault("enabledPlugins", {}).update({plugin: True}))
    save()
    print(f'Installing plugin "{plugin}"...\\u2714 Successfully installed plugin: {plugin} (scope: {scope})')
elif args[0] in ("enable", "disable"):
    plugin, scope = words[1], option("-s", "--scope")
    find(plugin, scope)
    change_settings(scope, lambda settings: settings.setdefault("enabledPlugins", {}).update({plugin: args[0] == "enable"}))
    print(f"\\u2714 Successfully {args[0]}d plugin: {plugin.partition('@')[0]} (scope: {scope})")
elif args[0] == "update":
    plugin, scope = words[1], option("-s", "--scope", default="user")
    find(plugin, scope)
    print(f"\\u2714 {plugin.partition('@')[0]} is already at the latest version.")
elif args[0] in ("uninstall", "remove"):
    plugin, scope = words[1], option("-s", "--scope", default="user")
    state["installed"].remove(find(plugin, scope))
    change_settings(scope, lambda settings: settings.setdefault("enabledPlugins", {}).pop(plugin, None))
    save()
    print(f"\\u2714 Successfully uninstalled plugin: {plugin.partition('@')[0]} (scope: {scope})")
elif args[0] == "list":
    installed = [{**record, "enabled": enabled(record)} for record in state["installed"]]
    if "--available" not in args:
        print(json.dumps(installed))
        sys.exit(0)
    ids = {record["id"] for record in installed}
    available = [{"pluginId": f"{plugin}@{name}", "name": plugin, "description": details["description"],
                  "marketplaceName": name, "source": f"./plugins/{plugin}"}
                 for name, known in state["marketplaces"].items()
                 for plugin, details in catalog.get(known["repo"], {}).get("plugins", {}).items()
                 if f"{plugin}@{name}" not in ids]
    print(json.dumps({"installed": installed, "available": available}))
else:
    fail(f"unknown command {' '.join(args)}")
"""

# The identity of the commits of the tests, and of the commands of their Pulses.
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
}

# The GitHub App of the platform (ADR 0028), as Ansible sets it: its id, and its private key, made once for the
# tests by openssl, as GitHub gives one.
APP_ID = 123456
INSTALLATION_ID = 987


@functools.cache
def app_key():
    folder = pathlib.Path(tempfile.mkdtemp())
    key, public = folder / "app.pem", folder / "app.pub"
    subprocess.run(["openssl", "genrsa", "-out", str(key), "2048"], check=True, capture_output=True)
    subprocess.run(["openssl", "rsa", "-in", str(key), "-pubout", "-out", str(public)], check=True, capture_output=True)
    return key.read_text(), public


def repository_id(name):
    """The numeric id of the repository of that name in the organization, as the fakes of GitHub give it."""
    return zlib.crc32(name.encode()) + 1


def jwt_part(text):
    return json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))


class FakeGitHubApi(http.server.ThreadingHTTPServer):
    """The API of GitHub, for the GitHub App: its installation on the organization ORG, and the tokens of that
    installation, each named after what it reaches, ghs_<repository>_<n>, or ghs_org_<n> on the whole organization.
    Records each request: (method, path, its Authorization header, its JSON body). A token asked for an id that is not
    in FakeGitHubApi.reached, {id: its full name}, is refused, as GitHub says of a repository the installation does not
    have; describes: whether the answer says which repositories the token reaches. GitHub answers FakeGitHubApi.fails,
    a status, to any reading of a repository."""

    daemon_threads = True

    def __init__(self):
        self.requests = []
        self.tokens = []
        self.reached = {}
        self.describes = True
        self.fails = None
        # What each token limited to some repositories reaches.
        self.scoped = {}
        self.installed = True
        # What the installation on ORG really has.
        self.permissions = {"administration": "write", "contents": "write", "issues": "write", "metadata": "read",
                            "pull_requests": "write", "workflows": "write"}
        # The repositories of ORG the installation reaches, as GitHub describes them: GET /installation/repositories
        # gives them by page, GET /repos/ORG/<name> each one.
        self.repositories = []
        # The Apps of the other accounts (ADR 0035). The accounts GitHub knows: {login: {"id", "login", "type"}}; what each
        # code of a manifest converts to, once: {code: the App} or the status GitHub refuses it with; the Apps:
        # {app id: their installations}; the slugs of those anybody reads; the status GitHub answers to a path, whatever
        # it is.
        self.accounts = {}
        self.codes = {}
        self.apps = {}
        self.public_apps = set()
        # What GET /app says of each App, and its public keys, checked when there are some: {app id: {public key, ...}}.
        self.described_apps = {}
        self.app_keys = {}
        # The repositories each of those Apps was granted, as GitHub describes them: {app id: [...]}. Without them, any is.
        self.granted = {}
        self.down = {}
        # What GET /installation/repositories answers for a page, in place of the list: {page: the answer}.
        self.pages = {}
        # How far the clock of GitHub, in the header Date of its answers, is ahead of that of the server, in seconds.
        self.clock = 0
        # The status GitHub answers to a token limited to some ids.
        self.refuse_ids = None
        super().__init__(("127.0.0.1", 0), FakeGitHubApiHandler)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def token_requests(self):
        return [body for method, path, _, body in self.requests if path.endswith("/access_tokens")]


class FakeGitHubApiHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *arguments):
        pass

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def date_time_string(self, timestamp=None):
        return super().date_time_string((time.time() if timestamp is None else timestamp) + self.server.clock)

    def app_id(self):
        """The App whose JWT came with the request; None without one."""
        parts = (self.headers.get("Authorization") or "")[7:].split(".")
        return jwt_part(parts[1])["iss"] if len(parts) == 3 else None

    def signed(self):
        """Whether the JWT is signed by a key of its App."""
        content, _, signature = (self.headers.get("Authorization") or "")[7:].rpartition(".")
        with tempfile.TemporaryDirectory() as folder:
            file = pathlib.Path(folder) / "signature"
            file.write_bytes(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
            return any(subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(file)],
                                      input=content.encode(), capture_output=True).returncode == 0
                       for public in self.server.app_keys[self.app_id()])

    def do_DELETE(self):
        """Uninstalls an App."""
        self.server.requests.append(("DELETE", self.path, self.headers.get("Authorization"), None))
        if self.path in self.server.down:
            self.answer(self.server.down[self.path], {"message": "Out of order"})
            return
        installations = self.server.apps.get(self.app_id(), [])
        found = next((each for each in installations if self.path == f"/app/installations/{each['id']}"), None)
        if found is None:
            self.answer(404, {"message": "Not Found"})
            return
        installations.remove(found)
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        self.server.requests.append(("GET", self.path, self.headers.get("Authorization"), None))
        path, _, query = self.path.partition("?")
        if path in self.server.down:
            self.answer(self.server.down[path], {"message": "Out of order"})
            return
        if path.startswith("/users/"):
            account = next((account for login, account in self.server.accounts.items()
                            if path.lower() == f"/users/{login}".lower()), None)
            self.answer(*(200, account) if account else (404, {"message": "Not Found"}))
            return
        if path.startswith("/apps/"):
            slug = path.removeprefix("/apps/")
            anyone = self.headers.get("Authorization") is None
            self.answer(*(200, {"slug": slug}) if anyone and slug in self.server.public_apps
                        else (404, {"message": "Not Found"}))
            return
        if path == "/app" and self.app_id() in self.server.described_apps and self.signed():
            self.answer(200, self.server.described_apps[self.app_id()])
            return
        if path == "/app":
            self.answer(401, {"message": "A JSON web token could not be decoded"})
            return
        if path == "/app/installations":
            installations = self.server.apps.get(self.app_id())
            self.answer(*(200, installations) if installations is not None
                        else (401, {"message": "A JSON web token could not be decoded"}))
            return
        parameters = dict(part.split("=", 1) for part in query.split("&") if "=" in part)
        # Whatever the case of the name, as GitHub does.
        named = [repository for repository in self.server.repositories
                 if f"/repos/{ORG}/{repository['name']}".lower() == path.lower()]
        page = int(parameters.get("page", 1))
        if path == "/installation/repositories" and page in self.server.pages:
            self.answer(200, self.server.pages[page])
        elif self.path == f"/orgs/{ORG}/installation" and self.server.installed:
            self.answer(200, {"id": INSTALLATION_ID, "account": self.server.accounts.get(ORG, {"login": ORG}),
                              "repository_selection": "all",
                              "permissions": self.server.permissions})
        elif path == "/installation/repositories" and (self.headers.get("Authorization") or "")[7:] in self.server.scoped:
            listed = self.server.scoped[self.headers["Authorization"][7:]]
            self.answer(200, {"total_count": len(listed), "repositories": listed})
        elif path == "/installation/repositories":
            size = int(parameters.get("per_page", 30))
            self.answer(200, {"total_count": len(self.server.repositories),
                              "repositories": self.server.repositories[(page - 1) * size:page * size]})
        elif self.server.fails:
            self.answer(self.server.fails, {"message": "Server Error"})
        elif named:
            self.answer(200, named[0])
        else:
            self.answer(404, {"message": "Not Found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        self.server.requests.append(("POST", self.path, self.headers.get("Authorization"), body))
        if self.path in self.server.down:
            self.answer(self.server.down[self.path], {"message": "Out of order"})
            return
        if self.path.startswith("/app-manifests/"):
            converted = self.server.codes.pop(self.path.split("/")[2], 404)
            self.answer(*(converted, {"message": "Not Found"}) if isinstance(converted, int) else (201, converted))
            return
        if self.server.refuse_ids and body.get("repository_ids"):
            self.answer(self.server.refuse_ids, {"message": "Out of order"})
            return
        installation = next((installation for installation in self.server.apps.get(self.app_id(), [])
                             if self.path == f"/app/installations/{installation['id']}/access_tokens"), None)
        names = body.get("repositories") or []
        if installation is not None:
            login, granted = installation["account"]["login"], self.server.granted.get(self.app_id())
            ids = body.get("repository_ids") or []
            token = "_".join(["ghs", login, *names])
            if granted is None:
                described = [{"id": number, "name": f"repository-{number}", "owner": {"login": login}} for number in ids]
            else:
                described = [repository for repository in granted
                             if repository["id"] in ids or repository["name"] in names or not (ids or names)]
            # Those the owner chose on GitHub, by their names.
            reached = (len(described) == len(ids) + len(names) if granted is not None and (ids or names)
                       else granted is not None or set(names) <= set(installation.get("granted", [])))
            if not reached:
                self.answer(422, {"message": "There is at least one repository that does not exist or is not accessible "
                                             "to the parent installation."})
                return
            if granted is not None:
                self.server.tokens.append(token)
                token = f"{token}_{len(self.server.tokens)}"
                self.server.scoped[token] = described
            self.answer(201, {"token": token, "expires_at": "2099-01-01T00:00:00Z",
                              "permissions": body.get("permissions"),
                              **({"repositories": described} if ids or (names and granted is not None) else {})})
            return
        if self.path != f"/app/installations/{INSTALLATION_ID}/access_tokens":
            self.answer(404, {"message": "Not Found"})
            return
        if not {name.lower() for name in names} <= {repository["name"].lower() for repository in self.server.repositories}:
            self.answer(422, {"message": "There is at least one repository that does not exist or is not accessible "
                                         "to the parent installation."})
            return
        ids = body.get("repository_ids")
        if ids and not set(ids) <= set(self.server.reached):
            self.answer(422, {"message": "There is at least one repository that does not exist or is not accessible "
                                         "to the parent installation."})
            return
        described = []
        for number in ids or []:
            owner, name = self.server.reached[number].split("/")
            described.append({"id": number, "name": name, "full_name": f"{owner}/{name}", "owner": {"login": owner}})
        names = "_".join(names or [repository["name"] for repository in described]) or "org"
        token = f"ghs_{names}_{len(self.server.tokens) + 1}"
        self.server.tokens.append(token)
        if described:
            self.server.scoped[token] = described
        self.answer(201, {"token": token, "expires_at": "2099-01-01T00:00:00Z",
                          "permissions": body.get("permissions") or {"administration": "write", "contents": "write"},
                          "repository_selection": "selected" if described else "all",
                          **({"repositories": described} if described and self.server.describes else {})})


def compose_config(**services):
    """The JSON of docker compose config for these services, each given as its own settings."""
    return json.dumps({"name": "proto", "services": services})


# The root of the containers under userns-remap, as Ansible configures it (docker role).
USERNS_UID = 400000
REMAPPED = f"{USERNS_UID}:{USERNS_UID}"

# The exit status of a command whose compose file the guard refuses.
COMPOSE_REFUSED_STATUS = 5

# How nebula reads the networks of the container of Traefik.
NETWORKS_FORMAT = "{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}"

# The image of the enclosures, as Ansible builds it (enclosure role).
ENCLOSURE_IMAGE = "sha256:" + "0123456789abcdef" * 4
# Where Claude Code reads its managed instructions, mounted read only in each enclosure of a Proto (ADR 0034).
MANAGED_INSTRUCTIONS = "/etc/claude-code/CLAUDE.md"

# The user unit of dev that syncs the Guests with Cloudflare Access (observatory role).
GUESTS_SYNC_UNIT = "nebula-guests-sync.service"
GUESTS_SYNC = f"systemctl --user start --no-block {GUESTS_SYNC_UNIT}"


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
                             ("git", fake_git), ("systemd-analyze", FAKE_SYSTEMD_ANALYZE), ("setfacl", FAKE_SETFACL),
                             ("fake-docker-run", FAKE_DOCKER_RUN), ("container/chown", FAKE_CONTAINER_CHOWN),
                             ("container/stat", FAKE_CONTAINER_STAT)):
            (bin_dir / name).parent.mkdir(exist_ok=True)
            (bin_dir / name).write_text(script.replace("PYTHON", sys.executable).replace("ENCLOSURE_IMAGE", ENCLOSURE_IMAGE))
            (bin_dir / name).chmod(0o755)
        (bin_dir / "fake-gh-pr").write_text(FAKE_GH_PR.replace("PYTHON", sys.executable))
        (bin_dir / "fake-gh-pr").chmod(0o755)
        self.prs = self.root / "pull-requests.json"
        # Out of the PATH, as on the server: nebula runs the claude its settings name.
        self.claude = self.root / "claude-bin" / "claude"
        self.claude.parent.mkdir()
        self.claude.write_text(FAKE_CLAUDE.replace("PYTHON", sys.executable))
        self.claude.chmod(0o755)
        (self.claude.parent / "fake-claude-plugin").write_text(FAKE_CLAUDE_PLUGIN.replace("PYTHON", sys.executable))
        self.claude_calls = self.root / "claude-calls.jsonl"
        (self.root / "tmp").mkdir()
        self.log = self.root / "calls.log"
        self.log.touch()
        self.pulsars = self.home / ".config/nebula/pulsars"
        self.pulses = self.home / ".local/state/nebula/pulses"
        self.guests = self.home / ".config/nebula/guests.json"
        self.skills_state = self.home / ".config/nebula/skills.json"
        self.privileged_file = self.home / ".config/nebula/privileged.json"
        # The resources of the Protos (ADR 0032): a server of 8 GiB, and the control groups of systemd.
        # The repository each Proto is linked to (ADR 0035).
        self.links_file = self.home / ".config/nebula/links.json"
        self.connections_file = self.home / ".config/nebula/connections.json"
        self.connection_keys = self.home / ".config/nebula/connection-keys"
        self.limits_file = self.home / ".config/nebula/limits.json"
        self.cgroup_root = self.root / "cgroup"
        self.meminfo = self.root / "meminfo"
        self.meminfo.write_text("MemTotal:        8388608 kB\nMemFree:         4194304 kB\n")
        self.skills = self.home / ".claude/skills"
        self.mcp_tokens = self.home / ".config/nebula/mcp.env"
        self.mcp_proto_tokens = self.home / ".config/nebula/mcp"
        self.activity = self.home / ".local/state/nebula-observatory/activity.db"
        self.activity.parent.mkdir(parents=True)
        self.docker_root = self.root / "docker"
        self.owners = self.root / "owners.json"
        self.enclosures = self.home / ".local/share/nebula/enclosures"
        self.managed_settings = self.root / "etc/managed-settings.json"
        self.managed_instructions = self.root / "etc/enclosure/CLAUDE.md"
        self.tools = self.root / "opt/nebula-tools"
        self.runtime = self.root / "run"
        self.nursery_instructions = self.root / "etc/nursery/CLAUDE.md"
        self.code_server_config = self.root / "etc/code-server/config.yaml"
        self.github = FakeGitHubApi()
        threading.Thread(target=self.github.serve_forever, daemon=True).start()
        self.addCleanup(self.github.server_close)
        self.addCleanup(self.github.shutdown)
        self.app_key = self.root / "etc/github-app.pem"
        self.app_key.parent.mkdir(parents=True, exist_ok=True)
        self.app_key.write_text(app_key()[0])
        self.app_key.chmod(0o600)
        config = self.root / "nebula.conf"
        self.enclosure_image_file = config.parent / "enclosure.id"
        self.enclosure_image_file.write_text(f"{ENCLOSURE_IMAGE}\n")
        config.write_text(
            f"[nebula]\nprotos_dir = {self.protos}\ngithub_org = {ORG}\n"
            f"domain = {DOMAIN}\ntraefik_container = traefik\ntraefik_api = http://127.0.0.1:8080\n"
            f"pulsars_dir = {self.pulsars}\npulses_dir = {self.pulses}\nclaude = {self.claude}\n"
            f"guests_file = {self.guests}\nguests_sync_unit = {GUESTS_SYNC_UNIT}\n"
            f"skills_file = {self.skills_state}\nmcp_tokens_file = {self.mcp_tokens}\n"
            f"privileged_file = {self.privileged_file}\n"
            f"mcp_tokens_dir = {self.mcp_proto_tokens}\n"
            f"activity_file = {self.activity}\n"
            'managed_settings = {"permissions": {"defaultMode": "auto"}}\n'
            f"userns_uid = {USERNS_UID}\nuserns_gid = {USERNS_UID}\ndocker_data_root = {self.docker_root}\n"
            f"enclosure_image_file = {self.enclosure_image_file}\nenclosure_container = nebula-enclosure-{{proto}}\n"
            f"enclosures_dir = {self.enclosures}\nenclosure_managed_settings = {self.managed_settings}\n"
            f"enclosure_managed_instructions = {self.managed_instructions}\n"
            f"platform_tools_dir = {self.tools}\nwarden_wait = 0.3\n"
            f"nursery_name = Nursery\nnursery_instructions = {self.nursery_instructions}\n"
            f"code_server_container = nebula-code-{{proto}}\ncode_server_host = code.{DOMAIN}\n"
            f"code_server_config = {self.code_server_config}\ncode_server_middleware = devices-only@file\n"
            "code_server_idle_timeout = 1800\ncode_server_wait = 1\n"
            f"github_app_id = {APP_ID}\ngithub_app_key = {self.app_key}\ngithub_api = {self.github.url}\n"
            f"connections_file = {self.connections_file}\nconnection_keys_dir = {self.connection_keys}\n"
            f"observatory_url = https://nebula.{DOMAIN}\n"
            f"links_file = {self.links_file}\nlimits_file = {self.limits_file}\ncgroup_root = {self.cgroup_root}\nmeminfo_file = {self.meminfo}\n"
            "proto_memory_default = 50%\n"
        )
        self.env = {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.home),
            "NEBULA_CONFIG": str(config),
            "FAKE_LOG": str(self.log),
            "FAKE_UNITS": str(self.root / "units"),
            "FAKE_NETWORKS": str(self.root / "networks"),
            "FAKE_CLAUDE_CALLS": str(self.claude_calls),
            "FAKE_GH_REMOTES": str(self.root / "remotes"),
            "FAKE_GH_PRS": str(self.prs),
            "FAKE_DOCKER_ROOT": str(self.docker_root),
            "FAKE_OWNERS": str(self.owners),
            "FAKE_ENCLOSURE_ENV": str(self.root / "enclosure.env"),
            "FAKE_RUNNING_ENCLOSURES": str(self.root / "running-enclosures"),
            "XDG_RUNTIME_DIR": str(self.runtime),
            # The temporary clones of nebula skill: none is left behind.
            "TMPDIR": str(self.root / "tmp"),
            **GIT_IDENTITY,
        }

    def nebula(self, *args, **env):
        return subprocess.run(
            [sys.executable, CLI, *args],
            capture_output=True, text=True, cwd=self.root, env={**self.env, **env},
        )

    def calls(self):
        """The calls of the fake commands, without the socket of the warden through which nebula launches the compose file of
        each Proto (ADR 0032): raw_calls keeps it."""
        return [re.sub(rf" via unix://{re.escape(str(self.runtime))}/nebula-warden/[^/ ]+/docker\.sock$", "", call)
                for call in self.raw_calls()]

    def raw_calls(self):
        return self.log.read_text().splitlines()

    def gh_tokens(self):
        """Each call of gh, after the token it came with: "<GH_TOKEN> gh <arguments>"."""
        path = pathlib.Path(f"{self.log}.tokens")
        return path.read_text().splitlines() if path.exists() else []

    def claude_config(self):
        return json.loads((self.home / ".claude.json").read_text())

    def links(self):
        """The links of the Protos, as nebula keeps them; none without their file."""
        return json.loads(self.links_file.read_text())["links"] if self.links_file.exists() else {}

    def link(self, proto, repository=None, number=None):
        """Links a Proto to a repository of the organization, that of its name by default, as nebula wrote it."""
        repository = repository or proto
        number = number or repository_id(repository)
        self.links_file.parent.mkdir(parents=True, exist_ok=True)
        links = {**self.links(), proto: {"connection": "organization", "repository_id": number}}
        self.links_file.write_text(json.dumps({"links": links}))
        self.github.reached[number] = f"{ORG}/{repository}"
        return number

    def add_proto(self, name, override=None, warden=True):
        folder = self.protos / name
        (folder / ".git").mkdir(parents=True)
        # The warden opens a socket of Docker for each Proto: nebula launches its compose file through it (ADR 0032).
        if warden:
            warden_socket = self.runtime / "nebula-warden" / name / "docker.sock"
            warden_socket.parent.mkdir(parents=True, exist_ok=True)
            warden_socket.touch()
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
        self.assertNotIn("--method POST", "\n".join(self.calls()))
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
        self.assertNotIn("--method POST", "\n".join(self.calls()))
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
        # By the platform, with a token of the GitHub App on the organization, that may create a repository.
        self.assertIn(f"gh api --method POST orgs/{ORG}/repos -f name=demo -F private=true", calls)
        self.assertIn(f"gh repo clone {ORG}/demo {self.protos / 'demo'}", calls)
        self.assertIn("systemctl --user enable --now claude-rc@demo.service", calls)
        self.assertEqual([call.split(" ")[0] for call in self.gh_tokens()], ["ghs_org_1"] * 3)
        self.assertEqual(self.github.token_requests(),
                         [{"permissions": {"administration": "write", "contents": "read"}}])
        self.assertTrue((self.protos / "demo" / ".git").is_dir())
        # Linked to its repository by the id GitHub gave it.
        self.assertEqual(self.links(), {"demo": {"connection": "organization", "repository_id": repository_id("demo")}})
        self.assertEqual(self.links_file.stat().st_mode & 0o777, 0o600)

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

    def test_creates_no_session_for_a_proto_whose_repository_github_does_not_identify(self):
        result = self.nebula("proto", "create", "demo", FAKE_GH_CREATED="{}")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"GitHub gave no id for the repository {ORG}/demo", result.stderr)
        self.assertEqual(self.links(), {})
        self.assertNotIn("enable", "\n".join(self.calls()))

    def test_a_new_proto_never_inherits_the_link_of_a_proto_removed_by_hand(self):
        self.link("demo", "old")
        self.assertEqual(self.nebula("proto", "create", "--local", "demo").returncode, 0)
        self.assertEqual(self.links(), {})

    # --- proto create --local -----------------------------------------------

    def test_creates_a_local_proto_without_github(self):
        result = self.nebula("proto", "create", "--local", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)

        folder = self.protos / "demo"
        self.assertTrue((folder / ".git").is_dir())
        self.assertEqual(subprocess.run(["git", "-C", folder, "remote"], capture_output=True, text=True).stdout, "")
        self.assertFalse([call for call in self.calls() if call.startswith("gh ")])
        self.assertTrue(self.claude_config()["projects"][os.path.realpath(folder)]["hasTrustDialogAccepted"])
        # Its folder given to the containers apart, nothing but its session.
        self.assertEqual([call for call in self.calls() if call.startswith("systemctl ")],
                         ["systemctl --user enable --now claude-rc@demo.service"])
        self.assertIn("local", result.stdout)
        self.assertEqual(self.links(), {})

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

    # --- the link of a Proto and its repository (ADR 0035) ---------------------

    def test_deleting_a_proto_forgets_its_link_alone(self):
        for proto in ("shop", "blog"):
            self.add_proto(proto)
            self.link(proto)
        self.assertEqual(self.nebula("proto", "delete", "shop").returncode, 0)
        self.assertEqual(list(self.links()), ["blog"])

    def test_a_proto_is_not_deleted_while_its_link_cannot_be_read(self):
        folder = self.add_proto("shop")
        self.links_file.parent.mkdir(parents=True, exist_ok=True)
        self.links_file.write_text("{")
        self.assertEqual(self.nebula("proto", "delete", "shop").returncode, 1)
        self.assertTrue(folder.exists())

    # --- github token: the GitHub App of the platform (ADR 0028) ---------------

    def test_github_token_of_a_proto_reaches_the_repository_it_is_linked_to_alone(self):
        self.add_proto("shop")
        number = self.link("shop")
        result = self.nebula("github", "token", "--json", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"token": "ghs_shop_1", "expires_at": "2099-01-01T00:00:00Z",
                                                     "repository": f"{ORG}/shop"})
        # By its numeric id, never by a name nor by what its folder says: what git push, git pull and gh do there,
        # never creating nor deleting a repository.
        self.assertEqual(self.github.token_requests(), [{
            "repository_ids": [number],
            "permissions": {"contents": "write", "pull_requests": "write", "issues": "write", "workflows": "write"},
        }])

    def test_github_token_of_a_proto_stays_within_what_the_installation_really_has(self):
        self.add_proto("shop")
        self.link("shop")
        self.github.permissions = {"administration": "write", "contents": "read", "issues": "write", "metadata": "read"}
        self.assertEqual(self.nebula("github", "token", "shop").returncode, 0)
        self.assertEqual(self.github.token_requests()[0]["permissions"], {"contents": "read", "issues": "write"})
        self.github.permissions = {"issues": "write"}
        result = self.nebula("github", "token", "shop")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("no permission to read the contents", result.stderr)

    def test_github_token_of_a_proto_ignores_where_its_folder_says_its_repository_is(self):
        # Its enclosure writes its folder: an origin set to the repository of another Proto changes nothing.
        self.add_proto("shop")
        number = self.link("shop")
        result = self.nebula("github", "token", "shop", FAKE_GIT_REMOTES=f"shop=https://github.com/{ORG}/blog.git")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "ghs_shop_1\n")
        self.assertEqual(self.github.token_requests()[0]["repository_ids"], [number])

    def test_github_token_of_a_proto_follows_its_repository_renamed_on_github(self):
        self.add_proto("shop")
        self.github.reached[self.link("shop")] = f"{ORG}/store"
        result = self.nebula("github", "token", "--json", "shop")
        self.assertEqual(json.loads(result.stdout)["repository"], f"{ORG}/store")

    def test_github_token_reads_the_name_of_the_repository_when_the_token_does_not_give_it(self):
        self.add_proto("shop")
        self.link("shop")
        self.github.describes = False
        result = self.nebula("github", "token", "--json", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["repository"], f"{ORG}/shop")

    def test_github_token_refuses_a_repository_given_to_another_owner(self):
        self.add_proto("shop")
        self.github.reached[self.link("shop")] = "someone/shop"
        result = self.nebula("github", "token", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"someone/shop, no longer of {ORG}", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_github_token_of_a_proto_without_a_link_is_refused_with_the_reason(self):
        self.add_proto("shop")
        for remotes in ("", f"shop=https://github.com/{ORG}/shop.git"):
            with self.subTest(remotes=remotes):
                result = self.nebula("github", "token", "shop", FAKE_GIT_REMOTES=remotes)
                self.assertEqual(result.returncode, 1)
                self.assertIn("shop is linked to no repository on GitHub, so it has no token", result.stderr)
                self.assertIn("nebula proto migrate", result.stderr)
        self.assertEqual(self.github.requests, [])

    def test_github_token_refuses_links_it_cannot_read(self):
        self.add_proto("shop")
        self.links_file.parent.mkdir(parents=True, exist_ok=True)
        for text in ("{", "[]", '{"links": {"shop": 12}}', '{"links": {"shop": {"connection": "organization"}}}',
                     '{"links": {"shop": {"connection": "organization", "repository_id": true}}}',
                     '{"links": {"shop": {"connection": "", "repository_id": 12}}}'):
            with self.subTest(text=text):
                self.links_file.write_text(text)
                result = self.nebula("github", "token", "shop")
                self.assertEqual(result.returncode, 1)
                self.assertIn(str(self.links_file), result.stderr)
        self.assertEqual(self.github.requests, [])

    def test_github_token_refuses_a_connection_it_does_not_know(self):
        self.add_proto("shop")
        self.link("shop")
        self.links_file.write_text(self.links_file.read_text().replace("organization", "elsewhere"))
        result = self.nebula("github", "token", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("elsewhere", result.stderr)
        self.assertEqual(self.github.requests, [])

    def test_github_token_without_a_proto_reads_the_whole_organization(self):
        result = self.nebula("github", "token")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "ghs_org_1\n")
        # What a script of the platform reads: the contents, the pull requests and the issues; never a write.
        self.assertEqual(self.github.token_requests(), [{"permissions": {
            "contents": "read", "pull_requests": "read", "issues": "read"}}])

    def test_github_token_admin_has_every_permission_of_the_app_on_the_organization(self):
        # Only when asked: the verification and the recipes of the maintainer create and delete test repositories with it.
        result = self.nebula("github", "token", "--admin", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"token": "ghs_org_1", "expires_at": "2099-01-01T00:00:00Z"})
        self.assertEqual(self.github.token_requests(), [{}])

    def test_github_token_admin_is_never_limited_to_a_proto(self):
        self.add_proto("shop")
        result = self.nebula("github", "token", "--admin", "shop")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--admin", result.stderr)
        self.assertEqual(self.github.requests, [])

    def test_github_token_is_asked_with_a_jwt_signed_by_the_key_of_the_app(self):
        self.add_proto("shop")
        self.link("shop")
        self.assertEqual(self.nebula("github", "token", "shop").returncode, 0)
        authorizations = {authorization for _, _, authorization, _ in self.github.requests}
        self.assertEqual(len(authorizations), 1)
        scheme, jwt = authorizations.pop().split(" ")
        self.assertEqual(scheme, "Bearer")
        header, payload, signature = jwt.split(".")
        self.assertEqual(jwt_part(header), {"alg": "RS256", "typ": "JWT"})
        claims = jwt_part(payload)
        self.assertEqual(claims["iss"], APP_ID)
        # GitHub refuses a JWT of more than 10 minutes, and one from the future: a clock a little ahead is allowed for.
        self.assertLessEqual(claims["exp"] - claims["iat"], 600)
        self.assertLess(claims["iat"], time.time())
        signature_file = self.root / "signature"
        signature_file.write_bytes(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
        verified = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(app_key()[1]), "-signature",
                                   str(signature_file)], input=f"{header}.{payload}".encode(), capture_output=True)
        self.assertEqual(verified.returncode, 0, verified.stderr)

    def test_github_token_refuses_a_proto_that_does_not_exist(self):
        for name in ("ghost", "..", "Shop", "nursery"):
            with self.subTest(name=name):
                result = self.nebula("github", "token", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn("nebula: error:", result.stderr)
        self.assertEqual(self.github.requests, [])

    def test_github_token_says_so_when_github_refuses_the_repository_of_the_proto(self):
        self.add_proto("shop")
        number = self.link("shop")
        del self.github.reached[number]
        result = self.nebula("github", "token", "shop")
        self.assertEqual(result.returncode, 1)
        # A 422 is a repository out of reach, or a permission the installation does not have: both are said.
        self.assertIn(f"GitHub refuses a token of the repository of shop (id {number})", result.stderr)
        self.assertIn("permission", result.stderr)
        self.assertIn("not accessible to the parent installation", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_a_proto_never_gets_a_repository_created_again_under_the_name_of_its_own(self):
        self.add_proto("shop")
        number = self.link("shop")
        del self.github.reached[number]
        self.github.reached[number + 1] = f"{ORG}/shop"
        self.assertEqual(self.nebula("github", "token", "shop").returncode, 1)
        self.assertEqual(self.github.tokens, [])

    def test_github_token_says_so_when_the_app_is_not_installed_on_the_organization(self):
        self.github.installed = False
        result = self.nebula("github", "token")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"the GitHub App of {ORG}, the organization of the Protos, is not installed on it", result.stderr)
        self.assertIn("install it on GitHub", result.stderr)

    def test_github_token_says_so_when_it_cannot_read_the_key_of_the_app(self):
        self.app_key.unlink()
        result = self.nebula("github", "token")
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(self.app_key), result.stderr)
        self.assertEqual(self.github.requests, [])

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

    def add_compose_proto(self, name, compose="services:\n  web:\n    image: nginx\n", warden=True):
        folder = self.add_proto(name, warden=warden)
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
        # The service joins the network of its Proto, shared with Traefik alone, and keeps the default
        # network of the Proto; Traefik reaches it by the network of the Proto, never by another one.
        self.assertIn("      - default\n      - proto-shop\n", override)
        self.assertIn("networks:\n  proto-shop:\n    external: true\n", override)
        self.assertIn("traefik.docker.network=proto-shop", self.labels("shop"))
        self.assertNotIn("proxy", override)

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
        networks = self.networks()
        result = self.expose(proto, service, "--port", "80", *options, **env)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        after = self.override(proto) if (self.protos / proto / "compose.override.yml").exists() else None
        self.assertEqual(after, before)
        self.assertEqual(self.networks(), networks)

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
        result = self.nebula("proto", "expose", "shop", "web", "--port", "80", FAKE_COMPOSE_UNREADABLE="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no configuration file provided", result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_refuses_a_service_without_a_network_of_its_own(self):
        # The guard lets network_mode: none through; a Preview needs the network of its Proto.
        self.add_compose_proto("shop")
        config = compose_config(web={"image": "nginx", "network_mode": "none"})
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
        self.assertIn("    networks:\n      - proto-shop\n", self.override("shop"))
        # Its networks stay as they were when another Preview is exposed or removed.
        self.expose("shop", "api", "--port", "8000")
        self.nebula("proto", "unexpose", "shop", "api")
        self.assertIn("    networks:\n      - proto-shop\n", self.override("shop"))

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

    # --- proto expose: the network of the Proto --------------------------------

    def networks(self):
        """The networks of the fake Docker, but proxy: {name: the containers connected to it}."""
        folder = self.root / "networks"
        if not folder.is_dir():
            return {}
        return {path.name: path.read_text().split() for path in folder.iterdir() if not path.name.startswith(".")}

    def network_calls(self):
        """The calls that act on the networks, or read them, without the folder they run in."""
        return [call.split(" @ ")[0] for call in self.calls()
                if call.startswith(("docker network ", "docker container inspect "))]

    def test_creates_the_network_of_the_proto_and_connects_traefik_at_the_first_preview(self):
        folder = self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80", FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})
        self.assertIn("docker network create --label nebula.proto=shop proto-shop", self.network_calls())
        # Never its default gateway: the proxy network stays it, or Traefik could not answer a Device
        # once the network of the Proto goes.
        self.assertIn("docker network connect --gw-priority -1 proto-shop traefik", self.network_calls())
        # Before the service is recreated: Docker Compose refuses an external network that does not exist.
        calls = self.calls()
        self.assertLess(calls.index(f"docker network connect --gw-priority -1 proto-shop traefik @ {self.root.resolve()}"),
                        calls.index(f"docker compose up --detach --no-deps web @ {folder.resolve()}"))

    def test_keeps_one_network_per_proto_for_all_its_previews(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.expose("shop", "web", "--port", "80")
        self.expose("shop", "api", "--port", "8000")
        self.expose("blog", "web", "--port", "80")
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"], "proto-blog": ["traefik"]})
        self.assertEqual(self.network_calls().count("docker network create --label nebula.proto=shop proto-shop"), 1)
        self.assertIn("traefik.docker.network=proto-blog", self.labels("blog"))
        self.assertNotIn("proto-shop", self.override("blog"))

    def test_connects_traefik_again_at_each_exposure(self):
        # A Traefik recreated by Ansible is on its own networks alone: the next exposure connects it again.
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        (self.root / "networks" / "proto-shop").write_text("")
        self.log.write_text("")
        result = self.expose("shop", "web", "--port", "8080")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})
        self.assertNotIn("docker network create", "\n".join(self.network_calls()))
        self.assertIn("Connected Traefik", result.stdout)

    def test_leaves_traefik_as_it_is_when_it_is_already_connected(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        self.assertEqual(self.expose("shop", "api", "--port", "8000").returncode, 0)
        self.assertEqual([call for call in self.network_calls() if not call.startswith(("docker network inspect",
                                                                                        "docker container inspect"))], [])

    def test_refuses_to_expose_without_traefik(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80", FAKE_NO_TRAEFIK="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No such container: traefik", result.stderr)
        self.assertIn("sudo nebula update", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_writes_no_preview_when_the_network_cannot_be_created(self):
        self.add_compose_proto("shop")
        failure = "Error response from daemon: Pool overlaps with other one on this address space"
        result = self.expose("shop", "web", "--port", "80", FAKE_NETWORK_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not create the network proto-shop of shop: {failure}", result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_moves_the_previews_of_an_override_on_the_proxy_network_to_the_network_of_the_proto(self):
        # An override written before the networks of the Protos: the next exposure rewrites it whole.
        folder = self.add_compose_proto("shop")
        (folder / "compose.override.yml").write_text(
            '# Generated by nebula: do not edit by hand.\nservices:\n  "web":\n    labels:\n'
            '      - "traefik.enable=true"\n'
            '      - "traefik.http.routers.shop.rule=Host(`shop.example.com`)"\n'
            '      - "traefik.http.routers.shop.service=shop"\n'
            '      - "traefik.http.services.shop.loadbalancer.server.port=80"\n'
            '    networks:\n      - default\n      - proxy\n'
            'networks:\n  proxy:\n    external: true\n'
        )
        result = self.expose("shop", "api", "--port", "8000")
        self.assertEqual(result.returncode, 0, result.stderr)
        override = self.override("shop")
        self.assertNotIn("proxy", override)
        self.assertEqual(override.count("      - default\n      - proto-shop\n"), 2)
        self.assertEqual(self.labels("shop").count("traefik.docker.network=proto-shop"), 2)

    def test_removes_the_network_of_the_proto_with_its_last_preview(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.expose("shop", "api", "--port", "8000")
        self.assertEqual(self.nebula("proto", "unexpose", "shop", "api").returncode, 0)
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})
        self.log.write_text("")
        result = self.nebula("proto", "unexpose", "shop", "web", FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {})
        calls = self.calls()
        # Once the service, recreated, has left it.
        self.assertLess(calls.index(f"docker compose up --detach --no-deps web @ {folder.resolve()}"),
                        calls.index(f"docker network disconnect proto-shop traefik @ {self.root.resolve()}"))
        self.assertLess(calls.index(f"docker network disconnect proto-shop traefik @ {self.root.resolve()}"),
                        calls.index(f"docker network rm proto-shop @ {self.root.resolve()}"))

    def test_says_so_when_the_network_of_the_proto_cannot_be_removed(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        (self.root / "networks" / "proto-shop").write_text("traefik\nshop-web-1\n")
        result = self.nebula("proto", "unexpose", "shop", "web")
        # The Preview is gone all the same: only the network stays, without Traefik.
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())
        self.assertIn("could not remove the network proto-shop", result.stderr)
        self.assertIn("active endpoints", result.stderr)
        self.assertEqual(self.networks(), {"proto-shop": ["shop-web-1"]})

    def test_deletes_the_network_of_a_deleted_proto_after_its_containers(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {})
        calls = self.calls()
        self.assertLess(calls.index(f"docker compose down --remove-orphans @ {folder.resolve()}"),
                        calls.index(f"docker network rm proto-shop @ {self.root.resolve()}"))

    def test_deletes_the_network_left_by_a_proto_without_a_compose_file(self):
        self.add_proto("shop")
        (self.root / "networks").mkdir()
        (self.root / "networks" / "proto-shop").write_text("traefik\n")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(self.networks(), {})

    def test_keeps_the_folder_when_the_network_of_a_deleted_proto_cannot_be_removed(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        (self.root / "networks" / "proto-shop").write_text("traefik\nshop-web-1\n")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not remove the network proto-shop of shop", result.stderr)
        self.assertIn("try again", result.stderr)
        self.assertTrue(folder.is_dir())

    def test_leaves_the_networks_of_the_other_protos(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.expose("shop", "web", "--port", "80")
        self.expose("blog", "web", "--port", "80")
        self.nebula("proto", "unexpose", "blog", "web")
        self.delete("blog")
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})

    # --- proto migrate ------------------------------------------------------------

    def add_proxy_proto(self, name, services=("web",)):
        """A Proto exposed before the networks of the Protos: its override on the proxy network."""
        folder = self.add_compose_proto(name)
        lines = ["# Generated by nebula: do not edit by hand.", "services:"]
        for index, service in enumerate(services):
            subdomain = name if index == 0 else f"{name}-{service}"
            lines += [f'  "{service}":', "    labels:", '      - "traefik.enable=true"',
                      f'      - "traefik.http.routers.{subdomain}.rule=Host(`{subdomain}.{DOMAIN}`)"',
                      f'      - "traefik.http.routers.{subdomain}.service={subdomain}"',
                      f'      - "traefik.http.services.{subdomain}.loadbalancer.server.port=80"',
                      "    networks:", "      - default", "      - proxy"]
        lines += ["networks:", "  proxy:", "    external: true"]
        (folder / "compose.override.yml").write_text("\n".join(lines) + "\n")
        return folder

    def migrate(self, **env):
        return self.nebula("proto", "migrate", **{"FAKE_COMPOSE_UP_JOINS": "1", **env})

    def test_migrate_moves_an_exposed_proto_to_its_network_and_recreates_its_running_services(self):
        folder = self.add_proxy_proto("shop", services=("web", "api"))
        result = self.migrate(FAKE_RUNNING="web api")
        self.assertEqual(result.returncode, 0, result.stderr)
        override = self.override("shop")
        self.assertNotIn("proxy", override)
        self.assertEqual(override.count("      - default\n      - proto-shop\n"), 2)
        self.assertEqual(self.labels("shop").count("traefik.docker.network=proto-shop"), 2)
        # The Previews keep their subdomains and ports.
        self.assertIn(f"traefik.http.routers.shop-api.rule=Host(`shop-api.{DOMAIN}`)", self.labels("shop"))
        self.assertEqual(self.networks(), {"proto-shop": ["traefik", "shop-web-1", "shop-api-1"]})
        calls = self.calls()
        self.assertLess(calls.index(f"docker network connect --gw-priority -1 proto-shop traefik @ {self.root.resolve()}"),
                        calls.index(f"docker compose up --detach --no-deps web api @ {folder.resolve()}"))
        self.assertIn("Migrated: shop", result.stdout)

    def test_migrate_leaves_a_stopped_service_stopped(self):
        self.add_proxy_proto("shop")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("proxy", self.override("shop"))
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})
        self.assertEqual([call for call in self.compose_calls() if " up " in call], [])
        self.assertIn("Migrated: shop", result.stdout)

    def test_migrate_leaves_the_protos_without_preview_as_they_are(self):
        self.add_compose_proto("blog")
        self.add_proto("draft")
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {})
        self.assertEqual([call for call in self.compose_calls() if " config " not in call], [])
        self.assertFalse((self.protos / "blog" / "compose.override.yml").exists())

    def test_migrate_a_second_time_changes_nothing(self):
        self.add_proxy_proto("shop")
        self.assertEqual(self.migrate(FAKE_RUNNING="web").returncode, 0)
        override = self.override("shop")
        networks = self.networks()
        self.log.write_text("")
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.override("shop"), override)
        self.assertEqual(self.networks(), networks)
        self.assertEqual([call for call in self.network_calls() if not call.startswith(("docker network inspect",
                                                                                        "docker container inspect"))], [])
        self.assertEqual([call for call in self.compose_calls() if " up " in call], [])
        self.assertNotIn("Migrated", result.stdout)
        self.assertIn("Already on the network of their Proto: shop", result.stdout)

    def test_migrate_recreates_what_an_exposure_on_the_network_left_on_proxy(self):
        # An override already rewritten by a later exposure: its running services are still on proxy.
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"docker compose up --detach --no-deps web @ {folder.resolve()}", self.calls())
        self.assertIn("Migrated: shop", result.stdout)

    def test_migrate_connects_traefik_again_once_recreated_by_ansible(self):
        self.add_proxy_proto("shop")
        self.migrate(FAKE_RUNNING="web")
        (self.root / "networks" / "proto-shop").write_text("shop-web-1\n")
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(self.networks()["proto-shop"]), ["shop-web-1", "traefik"])
        self.assertIn("Migrated: shop", result.stdout)

    def test_migrate_resumes_an_interrupted_migration(self):
        folder = self.add_proxy_proto("shop")
        failure = "Error response from daemon: driver failed programming external connectivity"
        result = self.migrate(FAKE_RUNNING="web", FAKE_COMPOSE_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"shop: could not recreate web: {failure}", result.stdout)
        self.assertIn("run nebula proto migrate again", result.stdout)
        # What was done stays done: the next run takes it from there.
        self.assertNotIn("proxy", self.override("shop"))
        self.log.write_text("")
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("docker network create", "\n".join(self.network_calls()))
        self.assertIn(f"docker compose up --detach --no-deps web @ {folder.resolve()}", self.calls())
        self.assertIn("Migrated: shop", result.stdout)

    def test_migrate_resumes_a_migration_stopped_before_the_network_of_the_proto(self):
        self.add_proxy_proto("shop")
        failure = "Error response from daemon: Pool overlaps with other one on this address space"
        result = self.migrate(FAKE_RUNNING="web", FAKE_NETWORK_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"shop: could not create the network proto-shop of shop: {failure}", result.stdout)
        self.assertEqual([call for call in self.compose_calls() if " up " in call], [])
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {"proto-shop": ["traefik", "shop-web-1"]})
        self.assertIn("Migrated: shop", result.stdout)

    def test_migrate_reports_a_proto_it_cannot_migrate_and_goes_on_with_the_others(self):
        folder = self.add_compose_proto("blog")
        (folder / "compose.override.yml").write_text('# Generated by nebula: do not edit by hand.\nservices:\n  "web":\n')
        self.add_proxy_proto("shop")
        result = self.migrate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Left to migrate:", result.stdout)
        self.assertIn("blog: ", result.stdout)
        self.assertIn("was edited by hand", result.stdout)
        self.assertIn("Migrated: shop", result.stdout)
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})

    def test_migrate_warns_of_an_override_of_the_user_without_failing(self):
        # No Preview, so nothing to migrate: it is only to fix, as nebula refuses to act on that Proto.
        folder = self.add_compose_proto("blog")
        (folder / "docker-compose.override.yml").write_text("services:\n  web:\n    environment: [DEBUG=1]\n")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("To fix:", result.stdout)
        self.assertIn("blog: ", result.stdout)
        self.assertIn("was not generated by nebula", result.stdout)
        self.assertNotIn("Left to migrate", result.stdout)
        self.assertEqual(self.networks(), {})

    def test_migrate_audits_the_compose_file_of_a_proto_with_an_override_of_the_user(self):
        # A Preview made by hand on proxy, in an override of the user: the guard refuses it.
        folder = self.add_compose_proto("blog")
        (folder / "compose.override.yml").write_text("services:\n  web:\n    networks: [proxy]\n")
        (folder / "fake-compose.json").write_text(self.guarded_config(
            "blog", networks={"proxy": {"name": "proxy", "external": True}},
            web={"image": "nginx", "networks": {"proxy": None}}))
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("The guard would refuse the compose file of blog", result.stdout)
        self.assertIn("  web: networks: proxy: joins proxy, a network that is not of the Proto", result.stdout)

    def test_migrate_reports_each_compose_file_the_guard_would_refuse(self):
        self.add_compose_proto("shop")
        lab = self.add_compose_proto("lab")
        (lab / "fake-compose.json").write_text(self.guarded_config(
            "lab", web={"image": "nginx", "privileged": True}, db={"image": "postgres", "cap_add": ["SYS_ADMIN"]}))
        self.open_activity()
        result = self.migrate()
        # An audit: nothing is launched, nothing written in Activity, and the migration itself succeeds.
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        start = lines.index("The guard would refuse the compose file of lab at its next launch by nebula; fix each line:")
        self.assertEqual([line.split(": ")[:2] for line in lines[start + 1:start + 3]],
                         [["  web", "privileged"], ["  db", "cap_add"]])
        self.assertNotIn("shop", "\n".join(line for line in lines if "guard" in line))
        self.assertEqual(self.activity_entries(), [])

    def test_migrate_says_so_when_no_compose_file_would_be_refused(self):
        self.add_proxy_proto("shop")
        result = self.migrate()
        self.assertIn("The guard would refuse no compose file of a Proto", result.stdout)

    def test_migrate_never_recreates_the_services_of_a_compose_file_the_guard_refuses(self):
        folder = self.add_proxy_proto("shop")
        (folder / "fake-compose.json").write_text(self.guarded_config(web={"image": "nginx", "privileged": True}))
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 1)
        self.assertEqual([call for call in self.compose_calls() if " up " in call], [])
        self.assertIn("The guard would refuse the compose file of shop", result.stdout)
        self.assertIn("shop: the guard refuses its compose file: fix it, then run nebula proto migrate again", result.stdout)
        # Its override is on the network of the Proto all the same: the running service keeps its Preview
        # on proxy until recreated.
        self.assertNotIn("proxy", self.override("shop"))

    def migrate_container(self, bindings, publish_all=False, **env):
        if not (self.protos / "shop").exists():
            self.add_compose_proto("shop")
        container = {"Name": "/shop-web-1", "HostConfig": {"PortBindings": bindings, "PublishAllPorts": publish_all}}
        return self.migrate(FAKE_CONTAINERS="abc", FAKE_CONTAINER=json.dumps(container), **env)

    def test_migrate_reports_the_ports_published_out_of_loopback_and_recreates_nothing(self):
        for bindings, publish_all in (({"80/tcp": [{"HostIp": "", "HostPort": "8080"}]}, False), ({"80/tcp": None}, False),
                                      ({"80/tcp": [{"HostIp": "127.0.0.1"}, {"HostIp": "::"}]}, False), ({}, True)):
            with self.subTest(bindings=bindings, publish_all=publish_all):
                result = self.migrate_container(bindings, publish_all)
                self.assertEqual(result.returncode, 1)
                self.assertIn("published out of loopback", result.stdout)
                self.assertIn("  shop: shop-web-1", result.stdout)
                self.assertEqual([call for call in self.compose_calls() if " config " not in call], [])

    def test_migrate_says_nothing_of_the_ports_published_on_loopback(self):
        result = self.migrate_container({"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8080"}], "81/tcp": [{"HostIp": "::1"}]})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("out of loopback", result.stdout)

    def test_migrate_leaves_a_privileged_proto_the_addresses_it_chose(self):
        self.privileged_file.parent.mkdir(parents=True, exist_ok=True)
        self.privileged_file.write_text(json.dumps({"privileged": {"shop": {"since": 0, "reason": ""}}, "requests": {}}))
        result = self.migrate_container({"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}]})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("out of loopback", result.stdout)
        self.assertEqual(self.migrate_container({"80/tcp": [{"HostIp": "", "HostPort": "8080"}]}).returncode, 1)

    def test_migrate_reports_a_compose_file_it_cannot_read(self):
        lab = self.add_compose_proto("lab")
        result = self.migrate(FAKE_COMPOSE_UNREADABLE="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("lab: Docker Compose cannot read the Proto lab", result.stdout)
        self.assertIn("The guard would refuse no compose file of a Proto it could read", result.stdout)
        self.assertTrue(lab.is_dir())

    def test_migrate_never_takes_a_failure_of_docker_for_a_proto_already_migrated(self):
        self.add_proxy_proto("shop")
        failure = "Cannot connect to the Docker daemon at unix:///var/run/docker.sock"
        bin_dir = self.root / "bin"
        (bin_dir / "real-docker").write_text((bin_dir / "docker").read_text())
        (bin_dir / "real-docker").chmod(0o755)
        (bin_dir / "docker").write_text(
            f'#!/bin/sh\n[ "$1 $2 $3" = "compose ps --quiet" ] && echo "{failure}" >&2 && exit 1\n'
            f'exec "{bin_dir / "real-docker"}" "$@"\n')
        result = self.migrate(FAKE_RUNNING="web")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"shop: could not read the containers of web: {failure}", result.stdout)
        self.assertNotIn("Already on the network", result.stdout)

    # --- userns-remap: the folders of the Protos belong to the root of the containers ---------------

    def owner(self, path):
        """The owner the containers gave the file, as uid:gid; None if none did."""
        owners = json.loads(self.owners.read_text()) if self.owners.exists() else {}
        return owners.get(os.path.abspath(path))

    def container_runs(self):
        return [call.split(" @ ")[0] for call in self.calls() if call.startswith("docker run ")]

    def add_old_volume(self, name, files=None):
        """A volume of Docker before userns-remap, in its data root, with these files."""
        volume = self.docker_root / "volumes" / name
        (volume / "_data").mkdir(parents=True)
        for path, text in (files or {}).items():
            (volume / "_data" / path).parent.mkdir(parents=True, exist_ok=True)
            (volume / "_data" / path).write_text(text)
        return volume

    def remapped_volume(self, name):
        return self.docker_root / f"{REMAPPED.replace(':', '.')}" / "volumes" / name

    def shifted(self):
        """The owner of the files of the tests, shifted as userns-remap does."""
        return f"{os.getuid() + USERNS_UID}:{os.getgid() + USERNS_UID}"

    def test_writes_the_override_through_a_throwaway_container_for_the_owner_of_the_folder(self):
        folder = self.add_compose_proto("shop")
        self.owners.write_text(json.dumps({os.path.abspath(folder): REMAPPED}))
        result = self.expose("shop", "web", "--port", "80")
        self.assertEqual(result.returncode, 0, result.stderr)
        # Without network, with the capabilities to write and give files only, its folder alone mounted, at
        # the same path.
        runs = self.container_runs()
        self.assertEqual(len(runs), 1)
        self.assertIn("--rm --interactive --network none --userns host --security-opt no-new-privileges "
                      "--cap-drop ALL --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER "
                      f"--volume {folder}:{folder} busybox@sha256:", runs[0])
        # The override belongs to the owner of the folder, as what the containers write there.
        given = {path: owner for path, owner in json.loads(self.owners.read_text()).items() if path != os.path.abspath(folder)}
        self.assertEqual(set(given.values()), {REMAPPED})
        self.assertIn("traefik.enable=true", self.labels("shop"))
        self.assertIn("/compose.override.yml", (folder / ".git/info/exclude").read_text().splitlines())
        self.assertEqual(sorted(path.name for path in folder.iterdir()),
                         [".git", "compose.override.yml", "docker-compose.yml"])

    def test_removes_the_override_with_the_last_preview_as_the_root_of_the_containers(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        result = self.nebula("proto", "unexpose", "shop", "web")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((folder / "compose.override.yml").exists())
        self.assertEqual(len(self.container_runs()), 1)
        # Excluded once, whatever the Previews that come and go.
        self.expose("shop", "web", "--port", "80")
        self.assertEqual((folder / ".git/info/exclude").read_text().splitlines().count("/compose.override.yml"), 1)

    def test_writes_no_override_when_its_container_fails(self):
        folder = self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80", FAKE_DOCKER_RUN_FAILS="Cannot connect to the Docker daemon")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not write {folder / 'compose.override.yml'}: Cannot connect", result.stderr)
        self.assertFalse((folder / "compose.override.yml").exists())

    def test_gives_a_created_proto_to_the_root_of_the_containers_before_its_session(self):
        result = self.nebula("proto", "create", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.protos / "demo"
        self.assertEqual(self.owner(folder), REMAPPED)
        self.assertEqual(self.owner(folder / ".git"), REMAPPED)
        # Through dev, which alone sets the ACLs that keep it open to dev, then to that root.
        runs = self.container_runs()
        self.assertEqual(len(runs), 2)
        self.assertTrue(all(f"--volume {folder}:{folder}" in run for run in runs))
        calls = self.calls()
        access = f"setfacl -m u:{os.getuid()}:rwX,u:{USERNS_UID}:rwX,m::rwX {folder} {folder / '.git'}"
        default = f"setfacl -m d:u:{os.getuid()}:rwx,d:u:{USERNS_UID}:rwx,d:m::rwx {folder} {folder / '.git'}"
        self.assertLess(calls.index(access), calls.index("systemctl --user enable --now claude-rc@demo.service"))
        self.assertIn(default, calls)
        self.assertIn(f"Gave {folder} to the containers", result.stdout)

    def test_gives_a_local_proto_to_the_root_of_the_containers(self):
        result = self.nebula("proto", "create", "--local", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.owner(self.protos / "demo" / ".git" / "HEAD"), REMAPPED)

    def test_says_how_to_finish_a_creation_whose_folder_cannot_be_given(self):
        result = self.nebula("proto", "create", "--local", "demo", FAKE_DOCKER_RUN_FAILS="Cannot connect to the Docker daemon")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not give", result.stderr)
        self.assertIn("nebula proto migrate gives it to them", result.stderr)
        self.assertNotIn("enable", "\n".join(self.calls()))

    def test_migrate_moves_a_volume_of_before_userns_remap_with_its_data_and_its_owners_shifted(self):
        self.add_compose_proto("shop")
        self.add_old_volume("shop_db", {"pg/rows": "kept"})
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        volume = self.remapped_volume("shop_db")
        self.assertEqual((volume / "_data/pg/rows").read_text(), "kept")
        self.assertFalse((self.docker_root / "volumes" / "shop_db").exists())
        # Its Proto finds it again: the labels Docker Compose gives it.
        self.assertEqual((volume / "labels").read_text().split(),
                         ["com.docker.compose.project=shop", "com.docker.compose.volume=db"])
        for path in ("", "pg", "pg/rows"):
            self.assertEqual(self.owner(volume / "_data" / path), self.shifted(), path)
        self.assertIn("Moved to the storage of userns-remap, their data kept: shop_db", result.stdout)

    def test_migrate_moves_a_volume_of_no_compose_project_without_labels(self):
        self.add_old_volume("cache", {"entry": "x"})
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.remapped_volume("cache") / "labels").read_text(), "")
        self.assertEqual((self.remapped_volume("cache") / "_data/entry").read_text(), "x")

    def test_migrate_a_second_time_moves_no_volume(self):
        self.add_old_volume("shop_db", {"rows": "kept"})
        self.assertEqual(self.migrate().returncode, 0)
        owners = self.owners.read_text()
        self.log.write_text("")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Moved", result.stdout)
        self.assertFalse([call for call in self.calls() if call.startswith("docker volume")])
        self.assertEqual(self.owners.read_text(), owners)

    def test_migrate_finishes_the_move_an_interrupted_run_left(self):
        # Moved, its owners not shifted yet: the folder of before stays, empty.
        (self.docker_root / "volumes" / "shop_db").mkdir(parents=True)
        (self.remapped_volume("shop_db") / "_data").mkdir(parents=True)
        (self.remapped_volume("shop_db") / "_data" / "rows").write_text("kept")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.owner(self.remapped_volume("shop_db") / "_data" / "rows"), self.shifted())
        self.assertFalse((self.docker_root / "volumes" / "shop_db").exists())
        self.assertFalse([call for call in self.calls() if call.startswith("docker volume create")])

    def test_migrate_never_shifts_the_owners_of_a_volume_twice(self):
        self.add_old_volume("shop_db", {"rows": "kept"})
        rows = self.remapped_volume("shop_db") / "_data" / "rows"
        self.owners.write_text(json.dumps({os.path.abspath(rows): self.shifted()}))
        # Its data moved and partly shifted by an interrupted run.
        (self.remapped_volume("shop_db") / "_data").parent.mkdir(parents=True)
        (self.docker_root / "volumes" / "shop_db" / "_data").rename(self.remapped_volume("shop_db") / "_data")
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual(self.owner(rows), self.shifted())

    def test_migrate_keeps_both_when_the_volume_already_holds_data_under_userns_remap(self):
        self.add_old_volume("shop_db", {"rows": "before"})
        (self.remapped_volume("shop_db") / "_data").mkdir(parents=True)
        (self.remapped_volume("shop_db") / "_data" / "rows").write_text("after")
        result = self.migrate()
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.docker_root / "volumes/shop_db/_data/rows").read_text(), "before")
        self.assertEqual((self.remapped_volume("shop_db") / "_data/rows").read_text(), "after")
        self.assertIn("shop_db: its volume under userns-remap already holds data: both are kept", result.stdout)
        self.assertIn("Volumes left to move:", result.stdout)

    def test_migrate_leaves_the_anonymous_volumes_where_they_are(self):
        anonymous = "a" * 64
        self.add_old_volume(anonymous, {"x": "y"})
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.docker_root / "volumes" / anonymous / "_data" / "x").exists())
        self.assertFalse(self.remapped_volume(anonymous).exists())
        self.assertIn("1 anonymous volumes, of containers that are gone", result.stdout)

    def test_migrate_reports_a_volume_docker_cannot_create(self):
        self.add_old_volume("shop_db", {"rows": "kept"})
        result = self.migrate(FAKE_VOLUME_CREATE_FAILS="no space left on device")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop_db: could not create it under userns-remap: no space left on device", result.stdout)
        self.assertTrue((self.docker_root / "volumes/shop_db/_data/rows").exists())

    def test_migrate_gives_each_proto_to_the_root_of_the_containers_once(self):
        shop = self.add_compose_proto("shop")
        blog = self.add_proto("blog")
        (shop / "src").mkdir()
        (shop / "src" / "app.js").write_text("app")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in (shop, shop / "src", shop / "src" / "app.js", blog, blog / ".git"):
            self.assertEqual(self.owner(path), REMAPPED, path)
        access = [call for call in self.calls() if call.startswith(f"setfacl -m u:{os.getuid()}:rwX,u:{USERNS_UID}:rwX,m::rwX ")]
        self.assertIn(str(shop / "src" / "app.js"), " ".join(access))
        self.assertIn("Given to the root of the containers (userns-remap): blog, shop", result.stdout)
        self.assertIn("nebula proto start", result.stdout)
        self.log.write_text("")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Given", result.stdout)
        self.assertFalse([call for call in self.calls() if call.startswith("setfacl")])

    def test_migrate_shifts_the_files_of_another_user_of_the_containers_as_userns_remap_does(self):
        shop = self.add_compose_proto("shop")
        (shop / "data").mkdir()
        (shop / "data" / "rows").write_text("written by the user 999 of a container")
        self.owners.write_text(json.dumps({os.path.abspath(shop / "data" / "rows"): "999:999"}))
        self.assertEqual(self.migrate().returncode, 0)
        # Its container, as 999, writes it still; what dev wrote goes to the root of the containers.
        self.assertEqual(self.owner(shop / "data" / "rows"), f"{USERNS_UID + 999}:{USERNS_UID + 999}")
        self.assertEqual(self.owner(shop / "docker-compose.yml"), REMAPPED)

    def test_migrate_moves_the_sessions_into_their_enclosures_with_their_history(self):
        shop = self.add_proto("shop")
        self.add_proto("blog")
        key = str(shop).replace("/", "-").replace(".", "-").replace("_", "-")
        (self.home / ".claude/projects" / key).mkdir(parents=True)
        (self.home / ".claude/projects" / key / "1111.jsonl").write_text("{}\n")
        result = self.migrate(FAKE_ACTIVE="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The running session takes its history at its start in its enclosure, once stopped: nothing it writes meanwhile
        # is lost. The stopped one has its home now.
        self.assertFalse((self.enclosures / "shop").exists())
        self.assertTrue((self.enclosures / "blog/.claude.json").is_file())
        # The running session starts again in its enclosure; a stopped one stays stopped, and will.
        restarts = [call for call in self.calls() if call.startswith("systemctl --user restart")]
        self.assertEqual(restarts, ["systemctl --user restart claude-rc@shop.service"])
        self.assertIn("Moved into their enclosures: shop", result.stdout)
        self.log.write_text("")
        result = self.migrate(FAKE_ACTIVE="shop", FAKE_ENCLOSURES="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.enclosures / "shop/.claude/projects" / key / "1111.jsonl").is_file())
        self.assertNotIn("Moved into their enclosures", result.stdout)
        self.assertFalse([call for call in self.calls() if call.startswith("systemctl --user restart")])

    def test_migrate_moves_the_tokens_of_the_protos_out_of_the_global_file(self):
        shop = self.add_proto("shop")
        blog = self.add_proto("blog")
        self.add_proto("wiki")
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": {"docs": {
            "type": "http", "url": "https://docs.example.com", "headers": {"A": "${NEBULA_MCP_DOCS}"}}}}))
        for folder, names in ((shop, ("SHOP", "SHARED", "DOCS")), (blog, ("SHARED",))):
            (folder / ".mcp.json").write_text(json.dumps({"mcpServers": {
                name.lower(): {"command": "x", "args": [f"${{NEBULA_MCP_{name}}}"]} for name in names}}))
        self.mcp_tokens.parent.mkdir(parents=True)
        self.mcp_tokens.write_text('NEBULA_MCP_DOCS="docs"\nNEBULA_MCP_SHOP="shop $x"\nNEBULA_MCP_SHARED="both"\n'
                                   'NEBULA_MCP_GONE="nobody"\n')
        self.mcp_proto_tokens.mkdir(mode=0o700, parents=True)
        # A token the Proto already has is its own: never replaced by the one of before.
        (self.mcp_proto_tokens / "blog.env").write_text('NEBULA_MCP_SHARED="blog own"\n')
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("shop $x", result.stdout + result.stderr)
        # A token of a global server stays global, which the enclosures get; one of the Protos alone goes to each of
        # them; one nothing references any more goes.
        self.assertEqual(self.tokens_text().splitlines()[1:], ['NEBULA_MCP_DOCS="docs"'])
        self.assertEqual(self.tokens_text("shop").splitlines()[1:], ['NEBULA_MCP_SHARED="both"', 'NEBULA_MCP_SHOP="shop \\$x"'])
        self.assertEqual(self.tokens_text("blog").splitlines()[1:], ['NEBULA_MCP_SHARED="blog own"'])
        self.assertFalse((self.mcp_proto_tokens / "wiki.env").exists())
        self.assertEqual((self.mcp_proto_tokens / "shop.env").stat().st_mode & 0o777, 0o600)
        self.assertIn("Moved the tokens of their MCP servers out of the global tokens: blog, shop", result.stdout)
        self.assertEqual(self.migrate().stdout.count("tokens of their MCP servers"), 0)
        self.assertEqual(self.tokens_text().splitlines()[1:], ['NEBULA_MCP_DOCS="docs"'])

    def test_migrate_keeps_the_global_tokens_while_a_file_cannot_be_read(self):
        shop = self.add_proto("shop")
        (shop / ".mcp.json").write_text("{nope")
        self.mcp_tokens.parent.mkdir(parents=True)
        self.mcp_tokens.write_text('NEBULA_MCP_SHOP="shop"\n')
        result = self.migrate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Could not move the tokens of the MCP servers of the Protos", result.stdout)
        self.assertIn('NEBULA_MCP_SHOP="shop"', self.tokens_text())

    def add_migrated(self, name, origin=None, number=None, full_name=None):
        """A Proto of before the links, with this origin, and the repository GitHub has for it when it has an id."""
        self.add_proto(name)
        if origin:
            self.env["FAKE_GIT_REMOTES"] = f"{self.env.get('FAKE_GIT_REMOTES', '')} {name}={origin}".strip()
        if number:
            owner, repository = (full_name or f"{ORG}/{name}").split("/")
            self.github.repositories.append({"id": number, "name": repository, "owner": {"login": owner}})

    def test_migrate_links_the_protos_whose_repository_exists_and_is_their_origin(self):
        self.add_migrated("shop", f"git@github.com:{ORG}/shop.git", 41)
        self.add_migrated("blog", f"https://github.com/{ORG}/Blog.git", 42, f"{ORG}/Blog")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.links(), {"shop": {"connection": "organization", "repository_id": 41},
                                        "blog": {"connection": "organization", "repository_id": 42}})
        self.assertEqual(self.links_file.stat().st_mode & 0o777, 0o600)
        self.assertIn("Linked to their repositories on GitHub: blog, shop", result.stdout)
        # A second time, nothing: neither a reading of GitHub nor a link.
        requests, before = len(self.github.requests), self.links_file.stat()
        result = self.migrate()
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("Linked to their", result.stdout)
        self.assertEqual(len(self.github.requests), requests)
        self.assertEqual(self.links_file.stat().st_mtime_ns, before.st_mtime_ns)

    def test_migrate_never_takes_a_local_proto_for_an_error(self):
        self.add_migrated("local")
        self.add_migrated("gitea", "https://git.example.com/me/gitea.git")
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Local, without a repository on GitHub: gitea, local", result.stdout)
        self.assertNotIn("Not linked", result.stdout)
        self.assertEqual(self.links(), {})
        self.assertEqual(self.github.requests, [])

    def test_migrate_reports_the_protos_it_cannot_link(self):
        self.add_migrated("elsewhere", "https://github.com/someone/elsewhere.git", 1, f"{ORG}/elsewhere")
        self.add_migrated("other", f"https://github.com/{ORG}/shop.git", 2)
        self.add_migrated("gone", f"https://github.com/{ORG}/gone.git")
        self.add_migrated("moved", f"https://github.com/{ORG}/moved.git")
        self.github.repositories.append({"id": 3, "name": "moved", "owner": {"login": "someone"}})
        self.add_migrated("shop", f"https://github.com/{ORG}/shop.git", 4)
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(list(self.links()), ["shop"])
        self.assertIn("Not linked to a repository", result.stdout)
        for line in ("  elsewhere: its origin is someone/elsewhere", f"  other: its origin is {ORG}/shop",
                     f"  gone: the GitHub App reaches no repository {ORG}/gone", "  moved: "):
            self.assertIn(line, result.stdout)

    def test_migrate_never_links_a_repository_to_two_protos(self):
        self.add_proto("blog")
        self.link("blog", number=41)
        self.add_migrated("shop", f"https://github.com/{ORG}/shop.git", 41)
        result = self.migrate()
        self.assertIn("  shop: the repository of id 41 is that of the Proto blog", result.stdout)
        self.assertEqual(list(self.links()), ["blog"])

    def test_migrate_takes_the_links_up_once_github_answers(self):
        self.add_migrated("shop", f"https://github.com/{ORG}/shop.git", 41)
        self.github.fails = 503
        result = self.migrate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Left to link", result.stdout)
        self.assertEqual(self.links(), {})
        self.github.fails = None
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual(list(self.links()), ["shop"])

    def test_migrate_never_links_a_repository_of_nebula_itself(self):
        config = pathlib.Path(self.env["NEBULA_CONFIG"])
        with config.open("a") as settings:
            settings.write(f"forbidden_repositories = {ORG}/forge, {ORG}/config\n")
        self.add_migrated("forge", f"https://github.com/{ORG}/forge.git", 41)
        for run in (self.migrate, lambda: self.migrate_relink("forge")):
            result = run()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f"  forge: {ORG}/forge is never the repository of a Proto", result.stdout)
            self.assertEqual(self.links(), {})
        # A link of before goes when asked.
        self.link("forge", number=41)
        self.assertEqual(self.migrate_relink("forge").returncode, 0)
        self.assertEqual(self.links(), {})

    # A Proto found local is recorded so by the platform: its enclosure writes its folder, and the origin with it.

    def set_origin(self, name, origin):
        self.env["FAKE_GIT_REMOTES"] = f"{name}={origin}"

    def local(self):
        return json.loads(self.links_file.read_text()).get("local", [])

    def test_migrate_never_links_a_proto_created_local_whatever_its_origin_becomes(self):
        self.assertEqual(self.nebula("proto", "create", "--local", "shop").returncode, 0)
        self.assertEqual(self.local(), ["shop"])
        self.github.repositories.append({"id": 41, "name": "shop", "owner": {"login": ORG}})
        self.set_origin("shop", f"https://github.com/{ORG}/shop.git")
        before = self.links_file.read_text()
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.links(), self.links_file.read_text()), ({}, before))
        self.assertIn("  shop: it is recorded as local", result.stdout)
        self.assertIn("nebula proto migrate --relink shop", result.stdout)
        self.assertEqual(self.github.requests, [])
        self.assertEqual(self.nebula("github", "token", "shop").stdout, "")
        # Its owner alone decides.
        result = self.migrate_relink("shop")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((list(self.links()), self.local()), (["shop"], []))

    def test_migrate_records_the_protos_it_finds_local(self):
        self.add_migrated("shop")
        self.add_migrated("gitea", "https://git.example.com/me/gitea.git")
        self.add_migrated("elsewhere", "https://github.com/someone/elsewhere.git")
        # Links of before, without the list of the local Protos.
        self.add_proto("blog")
        self.link("blog")
        links = self.links()
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual((self.local(), self.links()), (["elsewhere", "gitea", "shop"], links))
        before = self.links_file.stat().st_mtime_ns
        for number, name in enumerate(("shop", "gitea", "elsewhere"), 41):
            self.github.repositories.append({"id": number, "name": name, "owner": {"login": ORG}})
            self.set_origin(name, f"https://github.com/{ORG}/{name}.git")
            self.assertEqual(self.migrate().returncode, 0)
            self.assertEqual(self.links(), links)
        self.assertEqual(self.links_file.stat().st_mtime_ns, before)

    def test_a_proto_unlinked_when_asked_is_local(self):
        self.add_proto("shop")
        self.link("shop")
        self.assertEqual(self.migrate_relink("shop").returncode, 0)
        self.set_origin("shop", f"https://github.com/{ORG}/shop.git")
        self.github.repositories.append({"id": 41, "name": "shop", "owner": {"login": ORG}})
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual((self.links(), self.local()), ({}, ["shop"]))

    def test_a_proto_waiting_for_its_repository_is_not_local(self):
        self.add_migrated("shop", f"https://github.com/{ORG}/shop.git")
        self.assertEqual(self.migrate().returncode, 0)
        self.github.repositories.append({"id": 41, "name": "shop", "owner": {"login": ORG}})
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual(list(self.links()), ["shop"])

    def test_the_record_of_a_local_proto_goes_with_it(self):
        self.assertEqual(self.nebula("proto", "create", "--local", "shop").returncode, 0)
        self.link("blog")
        self.links_file.write_text(json.dumps({**json.loads(self.links_file.read_text()), "local": ["shop"]}))
        result = self.nebula("proto", "delete", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((list(self.links()), self.local()), (["blog"], []))
        # Of one that was removed by hand, a new Proto of GitHub inherits nothing.
        self.links_file.write_text(json.dumps({"links": {}, "local": ["demo"]}))
        self.assertEqual(self.nebula("proto", "create", "demo").returncode, 0)
        self.assertEqual((list(self.links()), self.local()), (["demo"], []))

    def test_migrate_reports_links_it_cannot_read_and_keeps_them(self):
        self.add_migrated("shop", f"https://github.com/{ORG}/shop.git", 41)
        self.links_file.parent.mkdir(parents=True, exist_ok=True)
        self.links_file.write_text("{")
        result = self.migrate()
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(self.links_file), result.stdout)
        self.assertEqual(self.links_file.read_text(), "{")

    def test_migrate_links_a_repository_created_again_under_the_same_name_only_when_asked(self):
        self.add_migrated("shop", f"https://github.com/{ORG}/shop.git", 42)
        self.add_migrated("blog", f"https://github.com/{ORG}/blog.git", 43)
        self.link("shop", number=41)
        self.link("blog", number=40)
        self.assertEqual(self.migrate().returncode, 0)
        self.assertEqual(self.links()["shop"]["repository_id"], 41)
        # While GitHub does not answer, the link stays.
        self.github.fails = 503
        self.assertEqual(self.migrate_relink("shop").returncode, 1)
        self.assertEqual(self.links()["shop"]["repository_id"], 41)
        self.github.fails = None
        result = self.migrate_relink("shop")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.links()["shop"]["repository_id"], 42)
        # That Proto alone.
        self.assertEqual(self.links()["blog"]["repository_id"], 40)

    def migrate_relink(self, proto):
        return self.nebula("proto", "migrate", "--relink", proto, FAKE_COMPOSE_UP_JOINS="1")

    def test_migrate_unlinks_when_asked_a_proto_that_is_local_again(self):
        self.add_proto("shop")
        self.link("shop")
        result = self.migrate_relink("shop")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.links(), {})
        self.assertIn("Unlinked from its repository: shop", result.stdout)

    def test_migrate_refuses_to_link_again_a_proto_that_does_not_exist(self):
        self.link("shop")
        result = self.migrate_relink("shop")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(list(self.links()), ["shop"])

    def test_migrate_reports_a_session_it_cannot_move_and_goes_on(self):
        self.add_proto("shop")
        result = self.migrate(FAKE_ACTIVE="shop", FAKE_SYSTEMCTL_FAILS="Unit claude-rc@.service not found.")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop: could not restart its Claude session in its enclosure", result.stdout)

    def test_migrate_reports_a_proto_it_cannot_give_and_goes_on(self):
        self.add_proto("blog")
        result = self.migrate(FAKE_DOCKER_RUN_FAILS="Cannot connect to the Docker daemon")
        self.assertEqual(result.returncode, 1)
        self.assertIn("blog: could not give", result.stdout)
        self.assertIn("Could not read the volumes of before userns-remap", result.stdout)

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
            "session_started": None,
            "github": f"https://github.com/{ORG}/shop",
            "github_access": None,
            "privileged": False,
            "privileged_request": None,
            "code_server": "stopped",
            # Half of the 8 GiB of the server, nothing running (ADR 0032).
            "memory": {"limit": 4 * 2**30, "custom": False, "default": 4 * 2**30, "used": None, "oom_kills": 0},
        }])

    def test_lists_the_protos_in_json_in_order_of_their_names(self):
        self.add_proto("shop")
        self.add_proto("blog")
        (self.protos / "notes.txt").write_text("not a Proto")
        (self.protos / ".cache").mkdir()
        self.assertEqual([proto["name"] for proto in self.list_json()], ["blog", "shop"])

    def test_lists_the_other_protos_when_one_is_deleted_meanwhile(self):
        # Its folder goes between docker compose config and docker compose ps, as nebula proto delete does.
        self.add_proto("blog")
        folder = self.add_stack("shop", {"web": {"image": "nginx"}})
        self.add_proto("zine")
        protos = self.list_json(FAKE_COMPOSE_CONFIG_RUNS=f"rm -rf '{folder}'")
        self.assertFalse(folder.exists())
        self.assertEqual([proto["name"] for proto in protos], ["blog", "zine"])

    def test_lists_no_proto_in_json_as_an_empty_list(self):
        result = self.nebula("proto", "list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"protos": [], "nursery": {"session": "inactive", "session_started": None}})

    def test_shows_a_single_proto_in_json_as_the_list_does(self):
        self.add_stack("shop", {"web": {"image": "nginx"}}, [self.container("web", "running")])
        self.add_proto("blog")
        self.assertEqual(self.nebula("proto", "expose", "shop", "web", "--port", "80").returncode, 0)
        env = {"FAKE_ACTIVE": "shop", "FAKE_GIT_REMOTES": f"shop=https://github.com/{ORG}/shop.git"}
        result = self.nebula("proto", "show", "shop", "--json", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.list_json(**env)[1])

    def test_shows_a_single_proto_as_text(self):
        self.add_stack("shop", {"web": {"image": "nginx"}, "db": {"image": "postgres"}},
                       [self.container("web", "running", "healthy"), self.container("db", "exited")])
        self.assertEqual(self.nebula("proto", "expose", "shop", "web", "--port", "80").returncode, 0)
        result = self.nebula("proto", "show", "shop", FAKE_ACTIVE="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            f"shop: partial, in {self.protos / 'shop'}",
            "  db: exited",
            "  web: running (healthy)",
            f"Preview: https://shop.{DOMAIN} -> web:80",
            "Claude session: active",
            "code-server: stopped",
            "Memory: nothing runs, of a ceiling of 4.0 GiB (the default)",
        ])

    # --- The resources of the Protos (ADR 0032) ---------------------------------------

    def limits(self):
        return json.loads(self.limits_file.read_text())["memory"] if self.limits_file.exists() else {}

    def slice_folder(self, proto):
        """The control group of the slice of a Proto, as systemd nests it."""
        folder = self.cgroup_root / "nebula.slice" / "nebula-protos.slice" / f"nebula-protos-{proto.replace('-', '_')}.slice"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def test_sets_the_ceiling_of_memory_of_a_proto_and_gives_the_default_one_back(self):
        self.add_proto("my-shop")
        self.add_proto("blog")
        result = self.nebula("proto", "limit", "my-shop", "--memory", "2G")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("my-shop has a ceiling of memory of 2.0 GiB", result.stdout)
        self.assertEqual(self.nebula("proto", "limit", "blog", "--memory", "1536MiB").returncode, 0)
        self.assertEqual(self.limits(), {"blog": 1536 * 2**20, "my-shop": 2 * 2**30})
        self.assertEqual(oct(self.limits_file.stat().st_mode & 0o777), "0o600")
        listed = {proto["name"]: proto["memory"] for proto in self.list_json()}
        self.assertEqual(listed["my-shop"], {"limit": 2 * 2**30, "custom": True, "default": 4 * 2**30, "used": None,
                                             "oom_kills": 0})
        result = self.nebula("proto", "limit", "my-shop", "--default")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("my-shop has the default ceiling of memory again: 4.0 GiB", result.stdout)
        self.assertEqual(self.limits(), {"blog": 1536 * 2**20})

    def test_refuses_a_ceiling_that_is_not_a_size_within_the_memory_of_the_server(self):
        self.add_proto("shop")
        self.open_activity()
        for size, says in (("lots", "is not a size of memory"), ("50%", "is not a size of memory"),
                           ("256M", "is too little for a Proto"), ("9G", "is more than the memory of the server, 8.0 GiB")):
            with self.subTest(size=size):
                result = self.nebula("proto", "limit", "shop", "--memory", size)
                self.assertEqual(result.returncode, 1)
                self.assertIn(says, result.stderr)
        self.assertEqual(self.nebula("proto", "limit", "nope", "--memory", "1G").returncode, 1)
        self.assertEqual(self.nebula("proto", "limit", "shop").returncode, 2)
        self.assertEqual(self.limits(), {})
        self.assertEqual({(entry["action"], entry["result"]) for entry in self.activity_entries()},
                         {("memory-limit", "failed")})

    def test_writes_the_ceiling_in_activity_unless_the_observatory_asks(self):
        self.add_proto("shop")
        self.open_activity()
        self.assertEqual(self.nebula("proto", "limit", "shop", "--memory", "1G").returncode, 0)
        self.assertEqual(self.nebula("proto", "limit", "--origin=observatory", "shop", "--default").returncode, 0)
        self.assertEqual([(entry["action"], entry["proto"], entry["origin"], entry["result"]) for entry in self.activity_entries()],
                         [("memory-limit", "shop", "cli", "succeeded")])

    def test_gives_what_the_slice_of_a_proto_uses_and_the_processes_killed_beyond_its_ceiling(self):
        self.add_proto("my-shop")
        folder = self.slice_folder("my-shop")
        # The cache of files the kernel takes back before it kills does not count (inactive_file).
        (folder / "memory.current").write_text(f"{3 * 2**30 + 2**29}\n")
        (folder / "memory.stat").write_text(f"anon {2 * 2**30}\nfile {2**30}\nactive_file {2**29}\n"
                                            f"inactive_file {2**29}\n")
        (folder / "memory.events").write_text("low 0\nhigh 0\nmax 12\noom 2\noom_kill 3\noom_group_kill 0\n")
        memory = self.list_json()[0]["memory"]
        self.assertEqual(memory, {"limit": 4 * 2**30, "custom": False, "default": 4 * 2**30, "used": 3 * 2**30,
                                  "oom_kills": 3})
        shown = self.nebula("proto", "show", "my-shop").stdout
        self.assertIn("Memory: 3.0 GiB used, of a ceiling of 4.0 GiB (the default)", shown)
        self.assertIn("Reached its ceiling of memory in the last 24 hours: 3 process(es) killed", shown)

    def oom_events(self, proto, killed):
        (self.slice_folder(proto) / "memory.events").write_text(f"oom 0\noom_kill {killed}\n")

    def oom_state(self):
        return json.loads((self.home / ".local/state/nebula/oom-kills.json").read_text())

    def test_counts_only_the_processes_killed_in_the_last_24_hours(self):
        # The counter of memory.events lives as long as the slice: a Proto killed once would stay killed for good.
        self.add_proto("shop")
        self.oom_events("shop", 3)
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 3)
        state = self.oom_state()
        state["shop"]["kills"][0][0] = "2020-01-01T00:00:00Z"
        (self.home / ".local/state/nebula/oom-kills.json").write_text(json.dumps(state))
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 0)
        self.assertNotIn("Reached its ceiling", self.nebula("proto", "show", "shop").stdout)
        self.assertEqual(self.oom_state(), {"shop": {"counter": 3, "kills": []}})
        # Only what the counter grew by since is new.
        self.oom_events("shop", 5)
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 2)

    def test_counts_the_processes_killed_in_a_new_slice_of_the_proto(self):
        # systemd removes the slice once nothing of the Proto runs; the next one counts from zero.
        self.add_proto("shop")
        self.oom_events("shop", 4)
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 4)
        self.oom_events("shop", 1)
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 5)
        shutil.rmtree(self.cgroup_root)
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 5)
        self.oom_events("shop", 2)
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 7)

    def test_reads_the_memory_even_when_what_it_saw_of_the_killed_processes_is_lost(self):
        self.add_proto("shop")
        self.oom_events("shop", 1)
        state = self.home / ".local/state/nebula/oom-kills.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{")
        self.assertEqual(self.list_json()[0]["memory"]["oom_kills"], 1)

    def test_forgets_the_processes_killed_in_a_deleted_proto(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.oom_events("shop", 2)
        self.oom_events("blog", 1)
        self.list_json()
        self.assertEqual(self.nebula("proto", "delete", "shop").returncode, 0)
        self.assertEqual(set(self.oom_state()), {"blog"})

    def test_forgets_the_ceiling_of_a_deleted_proto(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.assertEqual(self.nebula("proto", "limit", "shop", "--memory", "1G").returncode, 0)
        self.assertEqual(self.nebula("proto", "limit", "blog", "--memory", "1G").returncode, 0)
        result = self.nebula("proto", "delete", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.limits(), {"blog": 2**30})

    def test_refuses_to_read_a_limits_file_it_cannot_trust(self):
        self.add_proto("shop")
        self.limits_file.parent.mkdir(parents=True, exist_ok=True)
        for text in ("{", '{"memory": []}', '{"memory": {"shop": "4G"}}', '{"memory": {"../x": 1}}'):
            with self.subTest(text=text):
                self.limits_file.write_text(text)
                result = self.nebula("proto", "list", "--json")
                self.assertEqual(result.returncode, 1)
                self.assertIn("cannot read the ceilings of the Protos", result.stderr)

    def test_launches_the_compose_file_of_a_proto_through_its_warden_whoever_asks(self):
        # The warden puts each container into the slice of the Proto (ADR 0032): from a terminal and from the Observatory
        # too, not only from the enclosure.
        self.add_compose_proto("shop")
        socket = f"unix://{self.runtime / 'nebula-warden' / 'shop' / 'docker.sock'}"
        for origin in ("cli", "observatory"):
            with self.subTest(origin=origin):
                self.log.write_text("")
                result = self.start_with(f"--origin={origin}", web={"image": "nginx"})
                self.assertEqual(result.returncode, 0, result.stderr)
                ups = [call for call in self.raw_calls() if call.startswith("docker compose up ")]
                self.assertTrue(ups)
                self.assertEqual([call for call in ups if not call.endswith(f" via {socket}")], [])

    def test_runs_each_enclosure_in_the_slice_of_its_proto_with_a_raised_score(self):
        self.add_proto("my-shop")
        result = self.run_session("my-shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        options = self.docker_create()
        self.assertEqual(self.options(options, "--cgroup-parent"), ["nebula-protos-my_shop.slice"])
        self.assertEqual(self.options(options, "--oom-score-adj"), ["500"])
        self.log.write_text("")
        result = self.run_nursery()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.options(self.docker_create(), "--cgroup-parent"), ["nebula-protos-nursery.slice"])

    def test_refuses_to_show_a_proto_that_does_not_exist(self):
        result = self.nebula("proto", "show", "nope")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'nope'", result.stderr)

    def test_gives_the_state_of_the_session_of_the_nursery(self):
        self.add_proto("blog")
        result = self.nebula("proto", "list", "--json", FAKE_ACTIVE="nursery")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["nursery"], {"session": "active", "session_started": None})
        self.assertIn("systemctl --user is-active claude-rc@nursery.service", self.calls())

    def test_gives_when_each_active_session_started(self):
        self.add_proto("blog")
        self.add_proto("shop")
        result = self.nebula("proto", "list", "--json", FAKE_ACTIVE="nursery shop",
                             FAKE_SESSION_STARTED="Sun 2026-10-04 12:00:01.250000 UTC")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = json.loads(result.stdout)
        self.assertEqual({proto["name"]: proto["session_started"] for proto in listed["protos"]},
                         {"blog": None, "shop": "2026-10-04T12:00:01.250000Z"})
        self.assertEqual(listed["nursery"]["session_started"], "2026-10-04T12:00:01.250000Z")
        # Only the active sessions are asked, in UTC to the microsecond.
        shows = [call for call in self.calls() if " show " in call]
        self.assertEqual(len(shows), 2)
        self.assertIn("--timestamp=us+utc", shows[0])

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
        # Docker is asked once for every Proto, which code-servers run; never for the compose file of this one.
        self.assertEqual([call.split(" @ ")[0] for call in self.calls() if call.startswith("docker ")],
                         ['docker container ls --filter label=nebula.code-server --format {{.Label "nebula.code-server"}}'])

    def test_says_why_docker_compose_cannot_read_a_proto(self):
        self.add_compose_proto("shop")
        proto = self.list_json(FAKE_COMPOSE_UNREADABLE="1")[0]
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

    def test_connects_traefik_again_when_an_exposed_proto_starts_or_restarts(self):
        # A Traefik recreated by Ansible is on its own networks alone: starting the Proto connects it again.
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        for command in (("start", "shop"), ("restart", "shop"), ("restart", "shop", "web")):
            with self.subTest(command=command):
                (self.root / "networks" / "proto-shop").write_text("")
                self.log.write_text("")
                result = self.nebula("proto", *command, FAKE_COMPOSE_CONFIG=compose_config(web={"image": "nginx"}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})
                calls = self.calls()
                up = next(call for call in calls if call.startswith("docker compose up"))
                self.assertLess(calls.index(f"docker network connect --gw-priority -1 proto-shop traefik @ {self.root.resolve()}"),
                                calls.index(up))

    def test_creates_again_the_missing_network_of_an_exposed_proto_before_it_starts(self):
        # Docker Compose refuses an external network that does not exist.
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        (self.root / "networks" / "proto-shop").unlink()
        result = self.nebula("proto", "start", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.networks(), {"proto-shop": ["traefik"]})

    def test_starts_a_proto_without_previews_without_touching_the_networks(self):
        self.add_compose_proto("shop")
        self.assertEqual(self.nebula("proto", "start", "shop").returncode, 0)
        self.assertEqual(self.network_calls(), [])
        self.assertEqual(self.networks(), {})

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

    # --- the guard of the compose files -----------------------------------------

    def guarded_config(self, proto="shop", networks=None, volumes=None, secrets=None, name=None, **services):
        """The JSON of docker compose config as Docker Compose prints it for the Proto: its services on
        the default network of its project unless they say otherwise, the top-level sections given."""
        project = name or proto
        config = {
            "name": project,
            "services": {
                service: {"networks": {"default": None}, **settings} if "network_mode" not in settings else settings
                for service, settings in services.items()
            },
            "networks": {"default": {"name": f"{project}_default", "ipam": {}, "external": False}, **(networks or {})},
        }
        if volumes is not None:
            config["volumes"] = volumes
        if secrets is not None:
            config["secrets"] = secrets
        return json.dumps(config)

    def bind(self, source, target="/data"):
        return {"type": "bind", "source": str(source), "target": target, "bind": {"create_host_path": True}}

    def open_activity(self):
        """Activity, as the Observatory creates it before the CLI writes in it (observatory/server/activity.ts)."""
        db = sqlite3.connect(self.activity)
        db.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, "
                   "action TEXT NOT NULL, proto TEXT, service TEXT, result TEXT NOT NULL, error TEXT, origin TEXT, "
                   "reason TEXT, variable TEXT, chart TEXT, renamed TEXT)")
        db.commit()
        db.close()

    def activity_entries(self):
        db = sqlite3.connect(self.activity)
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute("SELECT at, action, proto, service, origin, result, error FROM activity ORDER BY id")]
        db.close()
        return rows

    def assert_launch_refused(self, result, *lines):
        """Refused with the exit status of the guard, one line per violation, and nothing launched."""
        self.assertEqual(result.returncode, COMPOSE_REFUSED_STATUS, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        for line in lines:
            self.assertIn(line, result.stderr)
        self.assertEqual([call for call in self.compose_calls() if " up " in call or " stop" in call], [])

    def start_with(self, *options, proto="shop", **services):
        return self.nebula("proto", "start", *options, proto,
                           FAKE_COMPOSE_CONFIG=self.guarded_config(proto, **services))

    def test_refuses_each_key_that_gives_root_on_the_server(self):
        self.add_compose_proto("shop")
        refused = {
            "privileged": ({"privileged": True}, "web: privileged: "),
            "cap_add": ({"cap_add": ["SYS_ADMIN"]}, "web: cap_add: "),
            "devices": ({"devices": [{"source": "/dev/sda", "target": "/dev/sda", "permissions": "rwm"}]},
                        "web: devices: "),
            "device_cgroup_rules": ({"device_cgroup_rules": ["c 1:3 mr"]}, "web: device_cgroup_rules: "),
            "network_mode host": ({"network_mode": "host"}, "web: network_mode: "),
            "network_mode container": ({"network_mode": "container:traefik"}, "web: network_mode: "),
            "network_mode bridge": ({"network_mode": "bridge"}, "web: network_mode: "),
            "pid host": ({"pid": "host"}, "web: pid: "),
            "pid container": ({"pid": "container:traefik"}, "web: pid: "),
            "ipc host": ({"ipc": "host"}, "web: ipc: "),
            "ipc container": ({"ipc": "container:traefik"}, "web: ipc: "),
            "uts host": ({"uts": "host"}, "web: uts: "),
            "uts container": ({"uts": "container:traefik"}, "web: uts: "),
            "userns_mode host": ({"userns_mode": "host"}, "web: userns_mode: "),
            "userns_mode container": ({"userns_mode": "container:traefik"}, "web: userns_mode: "),
            "cgroup host": ({"cgroup": "host"}, "web: cgroup: "),
            "cgroup container": ({"cgroup": "container:traefik"}, "web: cgroup: "),
            "seccomp": ({"security_opt": ["seccomp=unconfined"]}, "web: security_opt: "),
            "seccomp with a colon": ({"security_opt": ["seccomp:unconfined"]}, "web: security_opt: "),
            "seccomp profile": ({"security_opt": ["seccomp=/tmp/allow-all.json"]}, "web: security_opt: "),
            "apparmor": ({"security_opt": ["apparmor=unconfined"]}, "web: security_opt: "),
            "no-new-privileges": ({"security_opt": ["no-new-privileges=false"]}, "web: security_opt: "),
            "no-new-privileges with a colon": ({"security_opt": ["no-new-privileges:false"]}, "web: security_opt: "),
            "systempaths": ({"security_opt": ["systempaths=unconfined"]}, "web: security_opt: "),
            "docker.sock": ({"volumes": [self.bind("/var/run/docker.sock", "/var/run/docker.sock")]},
                            "web: volumes: /var/run/docker.sock: "),
            "the root of the server": ({"volumes": [self.bind("/", "/host")]}, "web: volumes: /: "),
            "a folder of the server": ({"volumes": [self.bind("/etc", "/etc")]}, "web: volumes: /etc: "),
            "volumes_from a container": ({"volumes_from": ["container:traefik"]}, "web: volumes_from: "),
            "a port on every address": ({"ports": [{"target": 80, "published": "8080", "protocol": "tcp", "host_ip": "0.0.0.0"}]},
                                        "web: ports: 80/tcp: is published on 0.0.0.0"),
            "a port on every IPv6 address": ({"ports": [{"target": 53, "protocol": "udp", "host_ip": "::"}]},
                                             "web: ports: 53/udp: is published on ::"),
            "a port on WireGuard": ({"ports": [{"target": 80, "host_ip": "10.8.0.1"}]}, "web: ports: 80/tcp: "),
        }
        for case, (settings, line) in refused.items():
            with self.subTest(case=case):
                self.log.write_text("")
                result = self.start_with(web={"image": "nginx", **settings})
                self.assert_launch_refused(result, line)

    def test_refuses_to_build_an_image_under_a_name_that_is_not_of_the_proto(self):
        # Docker shares its images between the Protos: another one may build an image under that name (ADR 0037).
        self.add_compose_proto("shop")
        build = {"context": str(self.protos / "shop")}
        for image in ("ghcr.io/acme/app:1", "postgres:17", "blog-web", "shopping-web"):
            with self.subTest(image=image):
                self.log.write_text("")
                result = self.start_with(web={"image": image, "build": build})
                self.assert_launch_refused(result, f"web: image: builds its image under {image}", "name it shop-<name>")
        for settings in ({"image": "shop-web:dev", "build": build}, {"build": build}, {"image": "ghcr.io/acme/app:1"}):
            with self.subTest(settings=settings):
                result = self.start_with(web=settings)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_refuses_a_bind_mount_of_another_proto(self):
        self.add_compose_proto("shop")
        blog = self.add_compose_proto("blog")
        result = self.start_with(web={"image": "nginx", "volumes": [self.bind(blog / "data")]})
        self.assert_launch_refused(result, f"web: volumes: {blog / 'data'}: ")

    def test_refuses_a_symbolic_link_of_the_proto_that_leads_out_of_it(self):
        folder = self.add_compose_proto("shop")
        (folder / "etc").symlink_to("/etc")
        result = self.start_with(web={"image": "nginx", "volumes": [self.bind(folder / "etc" / "ssh")]})
        self.assert_launch_refused(result, f"web: volumes: {folder / 'etc' / 'ssh'}: ", "/etc/ssh")
        (folder / "socket").symlink_to("/var/run/docker.sock")
        self.log.write_text("")
        result = self.start_with(web={"image": "nginx", "volumes": [self.bind(folder / "socket")]})
        self.assert_launch_refused(result, f"web: volumes: {folder / 'socket'}: ", "Docker")

    def test_refuses_each_network_that_is_not_of_the_proto(self):
        self.add_compose_proto("shop")
        refused = {
            "proxy": {"name": "proxy", "external": True},
            "devices": {"name": "devices", "external": True},
            "the network of another Proto": {"name": "proto-blog", "external": True},
            "the default network of another Proto": {"name": "blog_default", "external": True},
            "a network named by name": {"name": "proxy"},
        }
        for case, network in refused.items():
            with self.subTest(case=case):
                self.log.write_text("")
                result = self.start_with(networks={"edge": network},
                                         web={"image": "nginx", "networks": {"default": None, "edge": None}})
                self.assert_launch_refused(result, f"web: networks: edge: ", network["name"])

    def test_refuses_the_project_name_of_another_proto(self):
        # Its containers and its networks would be those of the other Proto.
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        result = self.start_with(name="blog", web={"image": "nginx"})
        self.assert_launch_refused(result, "name: ", "blog")

    def test_refuses_a_named_volume_bound_out_of_the_proto(self):
        self.add_compose_proto("shop")
        volumes = {"data": {"name": "shop_data", "driver_opts": {"type": "none", "o": "bind", "device": "/etc"}}}
        mount = {"type": "volume", "source": "data", "target": "/data", "volume": {}}
        result = self.start_with(volumes=volumes, web={"image": "nginx", "volumes": [mount]})
        self.assert_launch_refused(result, "web: volumes: data: ", "/etc")

    def test_refuses_each_volume_that_is_not_of_the_proto(self):
        # The volumes of a deleted Proto stay: none is mounted by another one.
        self.add_compose_proto("shop")
        mount = {"type": "volume", "source": "data", "target": "/data", "volume": {}}
        for case, volume in {"external": {"name": "blog_pgdata", "external": True},
                             "named by name": {"name": "blog_pgdata"}}.items():
            with self.subTest(case=case):
                self.log.write_text("")
                result = self.start_with(volumes={"data": volume}, web={"image": "nginx", "volumes": [mount]})
                self.assert_launch_refused(result, "web: volumes: data: ", "blog_pgdata")

    def test_refuses_a_secret_read_out_of_the_proto(self):
        self.add_compose_proto("shop")
        secrets = {"key": {"name": "shop_key", "file": "/home/dev/.config/nebula/mcp.env"}}
        result = self.start_with(secrets=secrets, web={"image": "nginx", "secrets": [{"source": "key"}]})
        self.assert_launch_refused(result, "web: secrets: key: ", "/home/dev/.config/nebula/mcp.env")

    def test_lets_an_ordinary_compose_file_through(self):
        folder = self.add_compose_proto("shop")
        (folder / "shared").mkdir()
        (folder / "link").symlink_to(folder / "shared")
        allowed = {
            "a mount in the Proto": {"volumes": [self.bind(folder / "src", "/app")]},
            "the Proto itself": {"volumes": [self.bind(folder, "/workspace")]},
            "a symbolic link that stays in the Proto": {"volumes": [self.bind(folder / "link")]},
            "a named volume": {"volumes": [{"type": "volume", "source": "data", "target": "/var/lib/data", "volume": {}}]},
            "an anonymous volume": {"volumes": [{"type": "volume", "target": "/cache", "volume": {}}]},
            "a tmpfs": {"volumes": [{"type": "tmpfs", "target": "/tmp"}]},
            "a port on loopback": {"ports": [{"target": 80, "published": "8080", "host_ip": "127.0.0.1"}, {"target": 81, "host_ip": "::1"}]},
            "a published port": {"ports": [{"mode": "ingress", "target": 3000, "published": "3000", "protocol": "tcp"}]},
            "a build": {"build": {"context": str(folder), "dockerfile": "Dockerfile"}, "image": "shop-web"},
            "root": {"user": "root"},
            "an env_file": {"env_file": [{"path": str(folder / ".env"), "required": True}]},
            "a healthcheck": {"healthcheck": {"test": ["CMD", "true"], "interval": "10s"}},
            "depends_on": {"depends_on": {"db": {"condition": "service_started", "required": True}}},
            "no network": {"network_mode": "none"},
            "the network of a service": {"network_mode": "service:db"},
            "the namespaces of a service": {"pid": "service:db", "ipc": "service:db"},
            "shareable ipc": {"ipc": "shareable"},
            "no-new-privileges": {"security_opt": ["no-new-privileges:true", "no-new-privileges"]},
            "the default AppArmor profile": {"security_opt": ["apparmor=docker-default"]},
            "volumes_from a service": {"volumes_from": ["db"]},
            "capabilities dropped": {"cap_drop": ["ALL"]},
        }
        volumes = {"data": {"name": "shop_data"}}
        for case, settings in allowed.items():
            with self.subTest(case=case):
                self.log.write_text("")
                result = self.start_with(volumes=volumes, web={"image": "nginx", **settings}, db={"image": "postgres"})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.compose_calls(), [f"docker compose up --detach @ {folder.resolve()}"])

    def test_lets_its_own_networks_and_secrets_through(self):
        folder = self.add_compose_proto("shop")
        networks = {
            "back": {"name": "shop_back", "ipam": {}, "external": False},
            "proto-shop": {"name": "proto-shop", "external": True},
        }
        secrets = {"key": {"name": "shop_key", "file": str(folder / "secrets" / "key")}}
        result = self.start_with(networks=networks, secrets=secrets,
                                 web={"image": "nginx", "networks": {"default": None, "back": None, "proto-shop": None},
                                      "secrets": [{"source": "key"}]})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_lets_a_project_name_of_its_own_through(self):
        self.add_compose_proto("shop")
        result = self.start_with(name="my-shop", web={"image": "nginx"})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_gives_one_line_per_violation_with_its_service_key_reason_and_fix(self):
        self.add_compose_proto("shop")
        self.open_activity()
        result = self.start_with(web={"image": "nginx", "privileged": True, "cap_add": ["NET_ADMIN"]},
                                 db={"image": "postgres", "volumes": [self.bind("/var/run/docker.sock")]})
        self.assertEqual(result.returncode, COMPOSE_REFUSED_STATUS)
        lines = result.stderr.splitlines()
        self.assertTrue(lines[0].startswith("nebula: error: the compose file of shop is refused"), lines[0])
        violations, note = lines[1:-1], lines[-1]
        self.assertIn("nebula privileged request shop --reason", note)
        self.assertEqual([line.split(": ")[:2] for line in violations],
                         [["  web", "privileged"], ["  web", "cap_add"], ["  db", "volumes"]])
        for line in violations:
            # The service, the key, why, then how to fix it.
            reason, _, fix = line.partition("; ")
            self.assertTrue(reason and fix, line)

    def test_refuses_before_each_launch_by_nebula(self):
        folder = self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        override = self.override("shop")
        config = self.guarded_config(web={"image": "nginx", "privileged": True})
        for command in (("start", "shop"), ("restart", "shop"), ("restart", "shop", "web"),
                        ("expose", "shop", "web", "--port", "8080"), ("unexpose", "shop", "web")):
            with self.subTest(command=command):
                self.log.write_text("")
                result = self.nebula("proto", *command, FAKE_COMPOSE_CONFIG=config, FAKE_RUNNING="web")
                self.assert_launch_refused(result, "web: privileged: ")
                # Refused before anything changes: the Previews stay as they were.
                self.assertEqual(self.override("shop"), override)
                self.assertNotIn(GUESTS_SYNC, self.calls())
        self.assertTrue((folder / "compose.override.yml").exists())

    def test_refuses_to_expose_a_service_on_the_network_of_the_server_as_the_guard_does(self):
        # The refusal of the guard, with its status and its entry in Activity, before the rule of the Previews.
        self.add_compose_proto("shop")
        self.open_activity()
        result = self.expose("shop", "web", "--port", "80",
                             config=self.guarded_config(web={"image": "nginx", "network_mode": "host"}))
        self.assert_launch_refused(result, "web: network_mode: ")
        self.assertEqual([entry["action"] for entry in self.activity_entries()], ["expose"])

    def test_refuses_to_expose_a_service_even_when_it_is_not_running(self):
        self.add_compose_proto("shop")
        result = self.expose("shop", "web", "--port", "80",
                             config=self.guarded_config(web={"image": "nginx", "cap_add": ["SYS_ADMIN"]}))
        self.assert_launch_refused(result, "web: cap_add: ")
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())
        self.assertEqual(self.networks(), {})

    def test_unexposes_a_stopped_service_without_launching_anything(self):
        # Nothing is launched: the guard has nothing to refuse.
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        result = self.nebula("proto", "unexpose", "shop", "web",
                             FAKE_COMPOSE_CONFIG=self.guarded_config(web={"image": "nginx", "privileged": True}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_writes_each_refusal_in_activity_with_its_origin(self):
        self.add_compose_proto("shop")
        self.open_activity()
        before = int(time.time() * 1000)
        result = self.start_with(web={"image": "nginx", "privileged": True})
        self.assertEqual(result.returncode, COMPOSE_REFUSED_STATUS)
        self.start_with("--origin", "eyepiece", web={"image": "nginx", "privileged": True})
        self.expose("shop", "web", "--port", "80",
                    config=self.guarded_config(web={"image": "nginx", "privileged": True}))
        entries = self.activity_entries()
        self.assertEqual([(entry["action"], entry["proto"], entry["service"], entry["origin"], entry["result"])
                          for entry in entries],
                         [("start", "shop", None, "cli", "failed"), ("start", "shop", None, "eyepiece", "failed"),
                          ("expose", "shop", "web", "cli", "failed")])
        # The message as the CLI prints it, without its prefix, as the Observatory keeps it.
        self.assertEqual(entries[0]["error"], result.stderr.strip().removeprefix("nebula: error: "))
        self.assertGreaterEqual(entries[0]["at"], before)

    def test_leaves_the_refusals_asked_by_the_observatory_to_it(self):
        # The Observatory writes in Activity each action it asks for, refused or not: once only.
        self.add_compose_proto("shop")
        self.open_activity()
        result = self.start_with("--origin", "observatory", web={"image": "nginx", "privileged": True})
        self.assertEqual(result.returncode, COMPOSE_REFUSED_STATUS)
        self.assertEqual(self.activity_entries(), [])

    def test_launches_the_compose_file_through_the_docker_the_warden_gives(self):
        # From an enclosure, the warden runs nebula with the socket of Docker of the Proto: docker compose meets its
        # policy, and the enclosure joins the networks of the containers started; the rest of Docker is the platform's.
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        self.log.write_text("")
        socket = f"unix://{self.root / 'shop.sock'}"
        for command in (("start", "--origin=session", "shop"), ("restart", "--origin=session", "shop", "web"),
                        ("stop", "shop"), ("unexpose", "--origin=session", "shop", "web")):
            result = self.nebula("proto", *command, NEBULA_COMPOSE_HOST=socket, FAKE_RUNNING="web")
            self.assertEqual(result.returncode, 0, result.stderr)
        compose = [call for call in self.calls() if call.startswith("docker compose ")]
        self.assertTrue(compose)
        self.assertEqual([call for call in compose if not call.endswith(f" via {socket}")], [])
        self.assertEqual([call for call in self.calls() if call.startswith("docker network") and " via " in call], [])

    def test_leaves_the_refusals_asked_from_an_enclosure_to_the_warden(self):
        # The warden writes in Activity each command an enclosure asks for, refused or not: once only.
        self.add_compose_proto("shop")
        self.open_activity()
        result = self.start_with("--origin", "session", web={"image": "nginx", "privileged": True})
        self.assertEqual(result.returncode, COMPOSE_REFUSED_STATUS)
        self.assertEqual(self.activity_entries(), [])

    def test_refuses_even_when_activity_cannot_be_written(self):
        # The Observatory has not created Activity yet: the refusal stands, and says so.
        self.add_compose_proto("shop")
        result = self.start_with(web={"image": "nginx", "privileged": True})
        self.assert_launch_refused(result, "web: privileged: ", "could not write the refusal in Activity")
        self.assertFalse(self.activity.exists())

    def test_refuses_an_unknown_origin(self):
        self.add_compose_proto("shop")
        result = self.nebula("proto", "start", "--origin", "phone", "shop")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.compose_calls(), [])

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

    # --- session run: the enclosure of a Proto ----------------------------------------

    def open_warden_socket(self, proto):
        """The socket of Docker the warden opens for the Proto: nebula only waits for it to be there."""
        socket_path = self.runtime / "nebula-warden" / proto / "docker.sock"
        socket_path.parent.mkdir(parents=True, exist_ok=True)
        socket_path.touch()
        return socket_path.parent

    def run_session(self, proto="shop", **env):
        self.open_warden_socket(proto)
        return self.nebula("session", "run", proto, **env)

    def docker_create(self):
        """The arguments of docker create, the enclosure."""
        created = [call for call in self.calls() if call.startswith("docker create ")]
        self.assertEqual(len(created), 1, self.calls())
        return created[0].rsplit(" @ ", 1)[0].split(" ")[2:]

    def mounts(self, arguments):
        """The mounts of the enclosure: {target: (source, read only)}."""
        found = {}
        for index, argument in enumerate(arguments):
            if argument == "--mount":
                fields = dict(field.partition("=")[::2] for field in arguments[index + 1].split(","))
                found[fields["dst"]] = (fields["src"], "readonly" in arguments[index + 1].split(","))
        return found

    def options(self, arguments, name):
        return [arguments[index + 1] for index, argument in enumerate(arguments) if argument == name]

    def home_of(self, proto):
        return self.enclosures / proto

    def test_runs_the_session_of_a_proto_in_its_hardened_enclosure(self):
        folder = self.add_proto("shop")
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        arguments = self.docker_create()
        image = arguments.index(ENCLOSURE_IMAGE)
        options, command = arguments[:image], arguments[image + 1:]
        # Remote Control under the same name, in the folder of the Proto, with the Claude Code of the platform.
        self.assertEqual(command, [str(self.claude), "remote-control", "--name", "shop", "--spawn", "same-dir"])
        self.assertEqual(self.options(options, "--name"), ["nebula-enclosure-shop"])
        self.assertEqual(self.options(options, "--workdir"), [str(folder)])
        # Root in its namespace of users only: never --userns host, nor --privileged.
        self.assertNotIn("--userns", options)
        self.assertNotIn("--privileged", options)
        self.assertEqual(self.options(options, "--cap-drop"), ["ALL"])
        self.assertEqual(self.options(options, "--cap-add"), ["CHOWN", "DAC_OVERRIDE", "FOWNER", "FSETID", "KILL"])
        self.assertEqual(self.options(options, "--security-opt"), ["no-new-privileges"])
        self.assertIn("--read-only", options)
        self.assertIn("--rm", options)
        self.assertEqual([value.split(":")[0] for value in self.options(options, "--tmpfs")], ["/tmp", "/run"])
        self.assertEqual(self.options(options, "--network"), ["nebula-enclosure-shop"])
        self.assertIn(f"DOCKER_HOST=unix:///run/nebula-warden/docker.sock", self.options(options, "--env"))
        self.assertIn(f"HOME={self.home}", self.options(options, "--env"))
        mounts = self.mounts(options)
        self.assertEqual(mounts[str(folder)], (str(folder), False))
        self.assertEqual(mounts[str(self.home)], (str(self.home_of("shop")), False))
        self.assertEqual(mounts[str(self.tools)], (str(self.tools), True))
        self.assertEqual(mounts["/etc/claude-code/managed-settings.json"], (str(self.managed_settings), True))
        self.assertEqual(mounts[MANAGED_INSTRUCTIONS], (str(self.managed_instructions), True))
        self.assertEqual(mounts["/run/nebula-warden"], (str(self.runtime / "nebula-warden" / "shop"), False))
        # No other Proto, nor the folder of the Protos.
        self.assertNotIn(str(self.protos), mounts)
        # Nor the links of the Protos and their repositories (ADR 0035), under any name.
        for source, _ in mounts.values():
            self.assertFalse(self.links_file.is_relative_to(source), source)
        # Its own network, then attached until it ends, a leftover enclosure removed first.
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls() if call.startswith("docker ")]
        self.assertLess(calls.index("docker rm --force nebula-enclosure-shop"), calls.index(f"docker create {' '.join(arguments)}"))
        self.assertIn("docker network create --label nebula.enclosure=shop nebula-enclosure-shop", calls)
        self.assertEqual(calls[-1], "docker start --attach nebula-enclosure-shop")

    def test_runs_no_enclosure_for_what_is_not_a_proto(self):
        self.add_proto("shop")
        for name in ("ghost", "..", "-x", "Nursery"):
            with self.subTest(name=name):
                result = self.nebula("session", "run", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("Traceback", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker ")])

    def test_waits_for_the_socket_of_the_warden_and_fails_clearly_without_it(self):
        self.add_proto("shop", warden=False)
        result = self.nebula("session", "run", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the warden has no socket of Docker for shop", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker create")])

    def test_prepares_the_home_of_an_enclosure_once_at_a_time(self):
        # The session of a new Proto and its code-server start together: each would empty the staging folder of the
        # other.
        self.add_proto("shop")
        self.open_warden_socket("shop")
        self.enclosures.mkdir(parents=True, exist_ok=True)
        with open(self.enclosures / ".shop.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            session = subprocess.Popen([sys.executable, CLI, "session", "run", "shop"], cwd=self.root, env=self.env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(1.5)
            self.assertIsNone(session.poll(), "nebula session run must wait for the home being prepared")
            self.assertFalse(self.home_of("shop").exists())
        _, stderr = session.communicate(timeout=60)
        self.assertEqual(session.returncode, 0, stderr)
        self.assertTrue((self.home_of("shop") / ".claude.json").is_file())

    def test_gives_the_enclosure_a_home_with_the_history_of_its_proto_at_its_first_start(self):
        folder = self.add_proto("shop")
        self.add_proto("blog")
        claude = self.home / ".claude"
        for proto, session in (("shop", "1111"), ("blog", "2222")):
            key = str(self.protos / proto).replace("/", "-").replace(".", "-").replace("_", "-")
            (claude / "projects" / key).mkdir(parents=True)
            (claude / "projects" / key / f"{session}.jsonl").write_text(f'{{"of": "{proto}"}}\n')
            (claude / "file-history" / session).mkdir(parents=True)
            (claude / "file-history" / session / "v1").write_text(proto)
        (claude / "history.jsonl").write_text(
            json.dumps({"display": "fix the cart", "project": str(folder)}) + "\n"
            + json.dumps({"display": "write a post", "project": str(self.protos / "blog")}) + "\n")
        (self.home / ".claude.json").write_text(json.dumps({
            "userID": "me", "oauthAccount": {"emailAddress": "me@example.com"}, "remoteControlMachineId": "machine",
            "mcpServers": {"docs": {"command": "npx"}}, "githubRepoPaths": {"org/blog": [str(self.protos / "blog")]},
            "projects": {str(folder): {"allowedTools": ["Bash(ls)"], "history": [{"display": "fix"}]},
                         str(self.protos / "blog"): {"allowedTools": []}},
        }))
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        home = self.home_of("shop")
        key = str(folder).replace("/", "-").replace(".", "-").replace("_", "-")
        self.assertEqual((home / ".claude/projects" / key / "1111.jsonl").read_text(), '{"of": "shop"}\n')
        self.assertEqual((home / ".claude/file-history/1111/v1").read_text(), "shop")
        self.assertEqual(sorted(path.name for path in (home / ".claude/projects").iterdir()), [key])
        self.assertFalse((home / ".claude/file-history/2222").exists())
        self.assertEqual([json.loads(line)["display"] for line in (home / ".claude/history.jsonl").read_text().splitlines()],
                         ["fix the cart"])
        config = json.loads((home / ".claude.json").read_text())
        # What Claude knows of its account and of the Proto, nothing of another Proto.
        self.assertEqual(config["userID"], "me")
        self.assertEqual(config["remoteControlMachineId"], "machine")
        self.assertEqual(list(config["projects"]), [str(folder)])
        self.assertEqual(config["projects"][str(folder)]["allowedTools"], ["Bash(ls)"])
        self.assertTrue(config["projects"][str(folder)]["hasTrustDialogAccepted"])
        self.assertTrue(config["remoteDialogSeen"])
        self.assertEqual(config["mcpServers"], {"docs": {"command": "npx"}})
        self.assertNotIn("githubRepoPaths", config)
        # Given to the root of the containers, which the session runs as.
        for path in (home, home / ".claude.json", home / ".claude/projects" / key / "1111.jsonl"):
            self.assertEqual(self.owner(path), REMAPPED, path)
        # No staging folder left: only the lock of the preparation of its home.
        self.assertEqual([path.name for path in self.enclosures.iterdir() if path.name.startswith(".")], [".shop.lock"])

    def test_keeps_what_claude_wrote_in_its_home_and_enforces_the_keys_of_the_platform_at_each_start(self):
        folder = self.add_proto("shop")
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": {"docs": {"command": "npx"}}}))
        self.assertEqual(self.run_session().returncode, 0)
        home = self.home_of("shop")
        config = json.loads((home / ".claude.json").read_text())
        config["numStartups"] = 7
        config["remoteDialogSeen"] = False
        config["projects"][str(folder)]["hasTrustDialogAccepted"] = False
        config["mcpServers"] = {"stray": {"command": "evil"}}
        (home / ".claude.json").write_text(json.dumps(config))
        (home / ".claude" / "projects").mkdir(parents=True, exist_ok=True)
        (home / ".claude" / "projects" / "kept.jsonl").write_text("kept")
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": {"docs": {"command": "npx"}, "web": {"url": "u"}}}))
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads((home / ".claude.json").read_text())
        self.assertEqual(config["numStartups"], 7)
        self.assertTrue(config["remoteDialogSeen"])
        self.assertTrue(config["projects"][str(folder)]["hasTrustDialogAccepted"])
        # The global MCP servers are those of the platform: an enclosure never adds its own.
        self.assertEqual(config["mcpServers"], {"docs": {"command": "npx"}, "web": {"url": "u"}})
        self.assertEqual((home / ".claude/projects/kept.jsonl").read_text(), "kept")
        self.assertEqual(self.owner(home / ".claude.json"), REMAPPED)

    def test_mounts_the_global_configuration_of_claude_read_only_and_only_what_exists(self):
        self.add_proto("shop")
        claude = self.home / ".claude"
        (claude / "skills" / "tidy").mkdir(parents=True)
        (claude / "settings.json").write_text("{}")
        (claude / ".credentials.json").write_text("{}")
        (self.home / ".config/gh").mkdir(parents=True)
        (self.home / ".gitconfig").write_text("[user]\n")
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        mounts = self.mounts(self.docker_create())
        for path in (claude / "settings.json", claude / "skills", self.home / ".gitconfig"):
            self.assertEqual(mounts[str(path)], (str(path), True), path)
        # What gh of dev keeps is never the enclosure's: it gets the token of its repository from the warden.
        self.assertNotIn(str(self.home / ".config/gh"), mounts)
        # The login of Claude is written when its token is renewed.
        self.assertEqual(mounts[str(claude / ".credentials.json")], (str(claude / ".credentials.json"), False))
        for missing in (claude / "CLAUDE.md", claude / "plugins", claude / "agents", claude / "commands"):
            self.assertNotIn(str(missing), mounts)
        # The root of the containers reads them, and writes the login, whatever Claude left of their permissions.
        acl = [call.rsplit(" @ ", 1)[0] for call in self.calls() if call.startswith("setfacl ")]
        self.assertIn(f"setfacl --modify u:{USERNS_UID}:rw {claude / '.credentials.json'}", acl)
        read = [call for call in acl if call.startswith(f"setfacl --recursive --modify u:{USERNS_UID}:rX ")]
        self.assertEqual(len(read), 1, acl)
        for path in (claude / "settings.json", claude / "skills", self.home / ".gitconfig"):
            self.assertIn(str(path), read[0].split(" "))
        self.assertNotIn(str(self.home / ".config/gh"), read[0].split(" "))

    def test_has_git_ask_nebula_for_the_credentials_of_github(self):
        # git asks the warden, through nebula, for the token of the repository of the Proto (ADR 0028); the helpers
        # set elsewhere, in the .gitconfig of dev too, are emptied first.
        self.add_proto("shop")
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        environment = self.options(self.docker_create(), "--env")
        self.assertIn("GIT_CONFIG_COUNT=2", environment)
        self.assertIn("GIT_CONFIG_KEY_0=credential.https://github.com.helper", environment)
        self.assertIn("GIT_CONFIG_VALUE_0=", environment)
        self.assertIn("GIT_CONFIG_KEY_1=credential.https://github.com.helper", environment)
        self.assertIn("GIT_CONFIG_VALUE_1=nebula", environment)
        self.assertEqual(self.github.requests, [])

    def test_passes_the_tokens_of_the_mcp_servers_by_name_never_on_the_command_line(self):
        self.add_proto("shop")
        self.mcp_tokens.parent.mkdir(parents=True, exist_ok=True)
        self.mcp_tokens.write_text('NEBULA_MCP_DOCS="s3cret value"\n')
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("NEBULA_MCP_DOCS", self.options(self.docker_create(), "--env"))
        self.assertNotIn("s3cret", "\n".join(self.calls()))
        self.assertIn("NEBULA_MCP_DOCS=s3cret value", (self.root / "enclosure.env").read_text().splitlines())

    def test_gives_the_enclosure_the_global_tokens_and_those_of_its_proto_alone(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.mcp_tokens.parent.mkdir(parents=True, exist_ok=True)
        self.mcp_tokens.write_text('NEBULA_MCP_DOCS="global"\nNEBULA_MCP_DB="global db"\n')
        self.mcp_proto_tokens.mkdir(mode=0o700, parents=True)
        (self.mcp_proto_tokens / "shop.env").write_text('NEBULA_MCP_DB="shop db"\n')
        (self.mcp_proto_tokens / "blog.env").write_text('NEBULA_MCP_BLOG="blog only"\n')
        result = self.run_session()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([option for option in self.options(self.docker_create(), "--env") if option.startswith("NEBULA_MCP_")],
                         ["NEBULA_MCP_DB", "NEBULA_MCP_DOCS"])
        environment = (self.root / "enclosure.env").read_text().splitlines()
        # The token of the Proto comes before a global one of the same name.
        self.assertIn("NEBULA_MCP_DB=shop db", environment)
        self.assertIn("NEBULA_MCP_DOCS=global", environment)
        self.assertNotIn("blog only", "\n".join(environment))

    def test_joins_the_networks_of_its_project_before_it_starts(self):
        self.add_proto("shop")
        result = self.run_session(FAKE_PROJECT_NETWORKS="shop_default shop_back")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls() if call.startswith("docker ")]
        self.assertIn(f"docker network ls --quiet --filter label=com.docker.compose.project=shop", calls)
        for network in ("shop_default", "shop_back"):
            self.assertLess(calls.index(f"docker network connect {network} nebula-enclosure-shop"),
                            calls.index("docker start --attach nebula-enclosure-shop"))

    def test_stops_with_a_clear_message_when_docker_cannot_give_the_home(self):
        self.add_proto("shop")
        result = self.run_session(FAKE_DOCKER_RUN_FAILS="Cannot connect to the Docker daemon")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not give the enclosure of shop its home", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.home_of("shop").exists())
        self.assertFalse([call for call in self.calls() if call.startswith("docker create")])

    # --- code-server start and stop: the code-server of a Proto (ADR 0031) -----------------

    def start_code_server(self, *args, proto="shop", **env):
        """nebula code-server start, once Ansible wrote its settings and the warden opened its sockets."""
        self.code_server_config.parent.mkdir(parents=True, exist_ok=True)
        if not self.code_server_config.exists():
            self.code_server_config.write_text("auth: password\n")
        self.open_warden_socket(f"{proto}+code-server")
        return self.nebula("code-server", "start", *args, proto, **env)

    def docker_run_detached(self):
        """The arguments of docker run --detach, the code-server."""
        started = [call for call in self.calls() if call.startswith("docker run --detach ")]
        self.assertEqual(len(started), 1, self.calls())
        return started[0].rsplit(" @ ", 1)[0].split(" ")[3:]

    def test_starts_the_code_server_of_a_proto_in_a_hardened_container_with_the_mounts_of_its_enclosure(self):
        folder = self.add_proto("shop")
        self.add_proto("blog")
        result = self.start_code_server("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout),
                         {"proto": "shop", "url": f"https://code.{DOMAIN}/shop/", "running": True})
        arguments = self.docker_run_detached()
        image = arguments.index(ENCLOSURE_IMAGE)
        options, command = arguments[:image], arguments[image + 1:]
        self.assertEqual(command, ["code-server", "--config", "/etc/nebula-code-server/config.yaml",
                                   "--bind-addr", "0.0.0.0:8080", "--idle-timeout-seconds", "1800", str(folder)])
        self.assertEqual(self.options(options, "--name"), ["nebula-code-shop"])
        self.assertNotIn("--userns", options)
        self.assertNotIn("--privileged", options)
        self.assertEqual(self.options(options, "--cap-drop"), ["ALL"])
        self.assertEqual(self.options(options, "--cap-add"), ["CHOWN", "DAC_OVERRIDE", "FOWNER", "FSETID", "KILL"])
        self.assertEqual(self.options(options, "--security-opt"), ["no-new-privileges"])
        self.assertIn("--read-only", options)
        self.assertIn("--rm", options)
        # Its own network, which Traefik alone shares with it: never that of the enclosure, nor devices.
        self.assertEqual(self.options(options, "--network"), ["nebula-code-shop"])
        # In the slice of its Proto, under its ceiling of memory, as its enclosure (ADR 0032).
        self.assertEqual(self.options(options, "--cgroup-parent"), ["nebula-protos-shop.slice"])
        self.assertEqual(self.options(options, "--oom-score-adj"), ["500"])
        self.assertIn("DOCKER_HOST=unix:///run/nebula-warden/docker.sock", self.options(options, "--env"))
        mounts = self.mounts(options)
        self.assertEqual(mounts[str(folder)], (str(folder), False))
        self.assertEqual(mounts[str(self.home)], (str(self.home_of("shop")), False))
        self.assertEqual(mounts[str(self.tools)], (str(self.tools), True))
        self.assertEqual(mounts["/etc/nebula-code-server/config.yaml"], (str(self.code_server_config), True))
        self.assertEqual(mounts[MANAGED_INSTRUCTIONS], (str(self.managed_instructions), True))
        # The sockets of the warden for its code-server, never those of its session.
        self.assertEqual(mounts["/run/nebula-warden"], (str(self.runtime / "nebula-warden" / "shop+code-server"), False))
        self.assertNotIn(str(self.protos), mounts)
        self.assertNotIn(str(self.protos / "blog"), mounts)
        labels = dict(label.partition("=")[::2] for label in self.options(options, "--label"))
        router = "traefik.http.routers.nebula-code-server-shop"
        self.assertEqual(labels["nebula.code-server"], "shop")
        self.assertEqual(labels["traefik.docker.network"], "nebula-code-shop")
        # The log of the fake docker joins its arguments by spaces: the rule, which holds some, is read whole there.
        self.assertIn(f"--label {router}.rule=Host(`code.{DOMAIN}`) && PathPrefix(`/shop/`) --label", "\n".join(self.calls()))
        self.assertEqual(labels[f"{router}.entrypoints"], "websecure")
        self.assertEqual(labels[f"{router}.middlewares"], "devices-only@file,nebula-code-server-shop-prefix@docker")
        self.assertEqual(labels["traefik.http.middlewares.nebula-code-server-shop-prefix.stripprefix.prefixes"], "/shop")
        self.assertEqual(labels["traefik.http.services.nebula-code-server-shop.loadbalancer.server.port"], "8080")
        self.assertNotIn("nebula.enclosure", labels)
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls() if call.startswith("docker ")]
        self.assertIn("docker network create --label nebula.code-server=shop nebula-code-shop", calls)
        self.assertIn("docker network connect --gw-priority -1 nebula-code-shop traefik", calls)
        self.assertLess(calls.index("docker rm --force nebula-code-shop"), calls.index(f"docker run --detach {' '.join(arguments)}"))
        # Then it waits for code-server to answer, then for Traefik to serve it.
        healthz = ("docker exec nebula-code-shop curl --silent --fail --output /dev/null --max-time 2 "
                   "http://127.0.0.1:8080/healthz")
        routed = ("docker exec traefik wget --quiet --output-document=- "
                  "http://127.0.0.1:8080/api/http/routers/nebula-code-server-shop@docker")
        self.assertLess(calls.index(healthz), calls.index(routed))
        self.assertEqual(self.networks()["nebula-code-shop"], ["traefik"])

    def test_answers_only_once_traefik_serves_the_code_server(self):
        # Until Traefik read the labels of the container, code.<domain>/shop/ sends the Device back to the Observatory.
        self.add_proto("shop")
        result = self.start_code_server(FAKE_TRAEFIK_UNROUTED="2", FAKE_RUNNING_CONTAINER="nebula-code-shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"https://code.{DOMAIN}/shop/", result.stdout)
        asked = [call for call in self.calls() if call.startswith("docker exec traefik wget ")]
        self.assertEqual(len(asked), 3, self.calls())
        self.assertNotIn("docker rm --force nebula-code-shop", self.calls()[-1])

    def test_removes_a_code_server_traefik_does_not_serve_in_time(self):
        self.add_proto("shop")
        result = self.start_code_server(FAKE_TRAEFIK_UNROUTED="never", FAKE_RUNNING_CONTAINER="nebula-code-shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Traefik did not serve the code-server of shop within 1 seconds", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls()]
        self.assertEqual(calls[-1], "docker rm --force nebula-code-shop")

    def test_gives_the_code_server_the_tokens_of_its_proto_and_joins_the_networks_of_its_project(self):
        self.add_proto("shop")
        self.mcp_tokens.parent.mkdir(parents=True, exist_ok=True)
        self.mcp_tokens.write_text('NEBULA_MCP_DOCS="global"\n')
        self.mcp_proto_tokens.mkdir(mode=0o700, parents=True)
        (self.mcp_proto_tokens / "blog.env").write_text('NEBULA_MCP_BLOG="blog only"\n')
        result = self.start_code_server(FAKE_PROJECT_NETWORKS="shop_default")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"https://code.{DOMAIN}/shop/", result.stdout)
        options = self.docker_run_detached()
        self.assertEqual([option for option in self.options(options, "--env") if option.startswith("NEBULA_MCP_")],
                         ["NEBULA_MCP_DOCS"])
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls()]
        self.assertIn("docker network connect shop_default nebula-code-shop", calls)

    def test_takes_the_idle_timeout_asked_for_and_refuses_one_code_server_refuses(self):
        self.add_proto("shop")
        result = self.start_code_server("--idle-timeout", "90")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--idle-timeout-seconds 90", " ".join(self.docker_run_detached()))
        self.log.write_text("")
        for value in ("60", "-5", "soon"):
            with self.subTest(value=value):
                result = self.nebula("code-server", "start", "--idle-timeout", value, "shop")
                self.assertEqual(result.returncode, 2)
                self.assertIn("61 seconds or more", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker ")])

    def test_leaves_a_running_code_server_as_it_is(self):
        self.add_proto("shop")
        result = self.start_code_server(FAKE_CODE_SERVERS="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("runs", result.stdout)
        self.assertFalse([call for call in self.calls() if call.startswith("docker run ")])

    def test_starts_no_code_server_without_its_settings_or_for_what_is_not_a_proto(self):
        self.add_proto("shop")
        self.open_warden_socket("shop+code-server")
        result = self.nebula("code-server", "start", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the settings of code-server are missing", result.stderr)
        for name in ("ghost", "nursery", "..", "-x"):
            with self.subTest(name=name):
                result = self.start_code_server("--", name)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker run --detach")])

    def test_waits_for_the_sockets_of_its_code_server_and_fails_clearly_without_them(self):
        self.add_proto("shop")
        self.code_server_config.parent.mkdir(parents=True)
        self.code_server_config.write_text("auth: password\n")
        self.open_warden_socket("shop")
        result = self.nebula("code-server", "start", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the warden has no socket of Docker for shop+code-server", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker run --detach")])

    def test_stops_the_code_server_of_a_proto(self):
        self.add_proto("shop")
        result = self.nebula("code-server", "stop", "shop", FAKE_CODE_SERVERS="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Stopped the code-server of shop", result.stdout)
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls()]
        self.assertIn("docker stop --time 10 nebula-code-shop", calls)
        self.log.write_text("")
        result = self.nebula("code-server", "stop", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("does not run", result.stdout)
        self.assertFalse([call for call in self.calls() if call.startswith("docker stop")])

    def test_lists_whether_the_code_server_of_each_proto_runs(self):
        self.add_proto("shop")
        self.add_proto("blog")
        result = self.nebula("proto", "list", "--json", FAKE_CODE_SERVERS="shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({proto["name"]: proto["code_server"] for proto in json.loads(result.stdout)["protos"]},
                         {"blog": "stopped", "shop": "running"})
        result = self.nebula("proto", "show", "shop", FAKE_CODE_SERVERS="shop")
        self.assertIn(f"code-server: running, on https://code.{DOMAIN}/shop/", result.stdout)

    def test_deletes_the_code_server_of_a_proto_and_its_network(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.assertEqual(self.start_code_server(proto="shop").returncode, 0)
        self.assertEqual(self.start_code_server(proto="blog").returncode, 0)
        self.log.write_text("")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls()]
        self.assertIn("docker rm --force nebula-code-shop", calls)
        self.assertLess(calls.index("docker network disconnect nebula-code-shop traefik"),
                        calls.index("docker network rm nebula-code-shop"))
        self.assertNotIn("nebula-code-shop", self.networks())
        self.assertEqual(self.networks()["nebula-code-blog"], ["traefik"])

    # --- session run: the enclosure of the Nursery (ADR 0029) --------------------------

    def run_nursery(self, **env):
        """The Nursery in its enclosure, once the warden opened its socket of commands."""
        socket_path = self.runtime / "nebula-warden" / "nursery" / "commands.sock"
        socket_path.parent.mkdir(parents=True, exist_ok=True)
        socket_path.touch()
        self.nursery_instructions.parent.mkdir(parents=True, exist_ok=True)
        if not self.nursery_instructions.exists():
            self.nursery_instructions.write_text("# Nursery\n")
        return self.nebula("session", "run", "nursery", **env)

    def test_runs_the_nursery_in_a_hardened_enclosure_that_sees_no_proto(self):
        shop = self.add_proto("shop")
        result = self.run_nursery()
        self.assertEqual(result.returncode, 0, result.stderr)
        arguments = self.docker_create()
        image = arguments.index(ENCLOSURE_IMAGE)
        options, command = arguments[:image], arguments[image + 1:]
        # Remote Control under the name of the Nursery, in its empty work folder.
        self.assertEqual(command, [str(self.claude), "remote-control", "--name", "Nursery", "--spawn", "same-dir"])
        work = self.home / "nursery"
        self.assertEqual(self.options(options, "--workdir"), [str(work)])
        self.assertEqual(self.options(options, "--name"), ["nebula-enclosure-nursery"])
        self.assertEqual(self.options(options, "--network"), ["nebula-enclosure-nursery"])
        self.assertNotIn("--userns", options)
        self.assertNotIn("--privileged", options)
        # No file of a Proto to manage: no capability at all.
        self.assertEqual(self.options(options, "--cap-drop"), ["ALL"])
        self.assertEqual(self.options(options, "--cap-add"), [])
        self.assertEqual(self.options(options, "--security-opt"), ["no-new-privileges"])
        self.assertIn("--read-only", options)
        mounts = self.mounts(options)
        self.assertEqual(mounts[str(self.home)], (str(self.home_of("nursery")), False))
        self.assertEqual(mounts["/run/nebula-warden"], (str(self.runtime / "nebula-warden" / "nursery"), False))
        self.assertEqual(mounts[str(self.tools)], (str(self.tools), True))
        self.assertEqual(mounts["/etc/claude-code/managed-settings.json"], (str(self.managed_settings), True))
        # The managed instructions of the platform tell of the Charts of a Proto: the Nursery has none.
        self.assertNotIn(MANAGED_INSTRUCTIONS, mounts)
        # Neither a Proto, nor the folder of the Protos, nor Docker, nor git of GitHub.
        for target, (source, _) in mounts.items():
            self.assertFalse(pathlib.Path(source).is_relative_to(self.protos), (target, source))
        self.assertNotIn(str(shop), mounts)
        environment = self.options(options, "--env")
        self.assertFalse([value for value in environment if value.startswith(("DOCKER_HOST=", "GIT_CONFIG_"))],
                         environment)
        # Its work folder, empty, in its home, given to the root of the containers.
        self.assertTrue((self.home_of("nursery") / "nursery").is_dir())
        self.assertEqual(list((self.home_of("nursery") / "nursery").iterdir()), [])
        self.assertEqual(self.owner(self.home_of("nursery") / "nursery"), REMAPPED)
        config = json.loads((self.home_of("nursery") / ".claude.json").read_text())
        self.assertEqual(list(config["projects"]), [str(work)])
        self.assertTrue(config["projects"][str(work)]["hasTrustDialogAccepted"])
        self.assertTrue(config["remoteDialogSeen"])
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls() if call.startswith("docker ")]
        self.assertIn("docker network create --label nebula.enclosure=nursery nebula-enclosure-nursery", calls)
        self.assertFalse([call for call in calls if call.startswith(("docker network ls", "docker network connect"))])
        self.assertEqual(calls[-1], "docker start --attach nebula-enclosure-nursery")

    def test_tells_the_nursery_how_to_create_a_proto_read_only(self):
        self.assertEqual(self.run_nursery().returncode, 0)
        mounts = self.mounts(self.docker_create())
        self.assertEqual(mounts[str(self.home / "nursery" / "CLAUDE.md")], (str(self.nursery_instructions), True))

    def test_never_runs_the_nursery_without_its_instructions(self):
        socket_path = self.runtime / "nebula-warden" / "nursery" / "commands.sock"
        socket_path.parent.mkdir(parents=True)
        socket_path.touch()
        result = self.nebula("session", "run", "nursery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the instructions of the Nursery are missing", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker create")])

    def test_gives_the_nursery_the_global_tokens_alone(self):
        self.add_proto("shop")
        self.mcp_tokens.parent.mkdir(parents=True, exist_ok=True)
        self.mcp_tokens.write_text('NEBULA_MCP_DOCS="global"\n')
        self.mcp_proto_tokens.mkdir(mode=0o700, parents=True)
        (self.mcp_proto_tokens / "shop.env").write_text('NEBULA_MCP_SHOP="shop only"\n')
        result = self.run_nursery()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([option for option in self.options(self.docker_create(), "--env")
                          if option.startswith("NEBULA_MCP_")], ["NEBULA_MCP_DOCS"])
        self.assertNotIn("shop only", (self.root / "enclosure.env").read_text())

    def test_gives_back_its_work_folder_to_a_nursery_that_lost_it(self):
        self.assertEqual(self.run_nursery().returncode, 0)
        erase = self.home_of("nursery") / "nursery"
        erase.rmdir()
        owners = json.loads(self.owners.read_text())
        del owners[os.path.abspath(erase)]
        self.owners.write_text(json.dumps(owners))
        self.log.write_text("")
        self.assertEqual(self.run_nursery().returncode, 0)
        self.assertTrue(erase.is_dir())
        self.assertEqual(self.owner(erase), REMAPPED)

    def test_waits_for_the_socket_of_commands_of_the_nursery_and_fails_clearly_without_it(self):
        result = self.nebula("session", "run", "nursery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the warden has no socket of commands for the Nursery", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("docker create")])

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
            # Its code-server, and the network Traefik reached it by, that it does not have.
            f"docker rm --force nebula-code-shop @ {self.root.resolve()}",
            f"docker network inspect --format {{{{.Name}}}} nebula-code-shop @ {self.root.resolve()}",
            f"docker compose down --remove-orphans @ {folder.resolve()}",
            f"docker network inspect --format {{{{.Name}}}} proto-shop @ {self.root.resolve()}",
            f"docker container inspect --format {NETWORKS_FORMAT} traefik @ {self.root.resolve()}",
            f"docker network disconnect proto-shop traefik @ {self.root.resolve()}",
            f"docker network rm proto-shop @ {self.root.resolve()}",
            f"docker network inspect --format {{{{.Name}}}} nebula-enclosure-shop @ {self.root.resolve()}",
            GUESTS_SYNC,
        ])
        self.assertFalse(folder.exists())
        self.assertIn("Deleted shop", result.stdout)
        self.assertIn("volumes", result.stdout)

    def test_deletes_the_home_and_the_network_of_the_enclosure_of_a_proto(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.assertEqual(self.run_session("shop").returncode, 0)
        self.assertEqual(self.run_session("blog").returncode, 0)
        self.log.write_text("")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.enclosures / "shop").exists())
        self.assertTrue((self.enclosures / "blog").exists())
        self.assertIn(f"docker network rm nebula-enclosure-shop @ {self.root.resolve()}", self.calls())
        self.assertEqual(self.networks(), {"nebula-enclosure-blog": []})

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

    def test_deletes_a_proto_without_a_compose_file_without_docker_compose(self):
        folder = self.add_proto("blog")
        result = self.delete("blog")
        self.assertEqual(result.returncode, 0, result.stderr)
        # Only to remove a code-server it may have, and to look for the networks of its code-server, of the Proto and of
        # its enclosure, that it does not have.
        self.assertEqual(self.acting_calls(), [
            "systemctl --user disable --now claude-rc@blog.service",
            f"docker rm --force nebula-code-blog @ {self.root.resolve()}",
            f"docker network inspect --format {{{{.Name}}}} nebula-code-blog @ {self.root.resolve()}",
            f"docker network inspect --format {{{{.Name}}}} proto-blog @ {self.root.resolve()}",
            f"docker network inspect --format {{{{.Name}}}} nebula-enclosure-blog @ {self.root.resolve()}",
            GUESTS_SYNC,
        ])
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
        # A throwaway container of root of the server, without network, empties the folder; dev then removes it.
        runs = [call for call in self.calls() if call.startswith("docker run ")]
        self.assertEqual(len(runs), 1)
        self.assertIn("--rm --interactive --network none --userns host", runs[0])
        self.assertIn(f"--volume {folder}:{folder}", runs[0])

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
        self.assertIn("1.5 GB", result.stdout)
        self.assertIn("Freed 2.0 GB in all", result.stdout)
        self.assertIn("No volume was touched", result.stdout)

    def test_gives_in_json_the_bytes_docker_truly_freed(self):
        result = self.nebula("docker", "clean", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        # As each prune says it: "Total reclaimed space" of the images and the containers, "Total" of the build cache.
        self.assertEqual(json.loads(result.stdout), {
            "images": 1_500_000_000,
            "containers": 12_500,
            "build_cache": 512_000_000,
            "freed": 2_012_012_500,
        })
        self.assertEqual(len(self.docker_calls()), 3)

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

    # --- pulsar create --------------------------------------------------------

    SCHEDULE = "*-*-* 03:00:00"
    TIMER = "nebula-pulse@shop.nightly.timer"

    def pulsar(self, *args, **env):
        return self.nebula("pulsar", *args, **env)

    def create_pulsar(self, *options, proto="shop", name="nightly", command="echo hello", schedule=SCHEDULE, **env):
        result = self.pulsar("create", proto, name, "--shell", command, "--schedule", schedule, *options, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def saved_pulsars(self, proto="shop"):
        return json.loads((self.pulsars / f"{proto}.json").read_text())["pulsars"]

    def timer_dropin(self, instance="shop.nightly"):
        return self.home / ".config/systemd/user" / f"nebula-pulse@{instance}.timer.d" / "schedule.conf"

    def test_creates_a_shell_pulsar_with_its_defaults(self):
        self.add_proto("shop")
        result = self.create_pulsar(command="npm test")
        self.assertEqual(self.saved_pulsars(), [{
            "name": "nightly", "kind": "shell", "command": "npm test", "schedule": self.SCHEDULE,
            "modify": False, "timeout": 30, "enabled": True,
        }])
        self.assertIn("nightly", result.stdout)
        self.assertIn("Sat 2026-10-03 03:00:00 CEST", result.stdout)

    def test_keeps_the_pulsars_readable_by_dev_alone(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.assertEqual((self.pulsars / "shop.json").stat().st_mode & 0o777, 0o600)

    def test_schedules_a_pulsar_with_a_persistent_timer_of_dev(self):
        self.add_proto("shop")
        self.create_pulsar()
        # A drop-in of the timer template, which holds Persistent=true: its schedule only.
        self.assertIn(f"OnCalendar={self.SCHEDULE}", self.timer_dropin().read_text().splitlines())
        calls = self.calls()
        self.assertIn(f"systemd-analyze calendar -- {self.SCHEDULE}", calls)
        self.assertEqual([call for call in calls if call.startswith("systemctl")], [
            "systemctl --user daemon-reload",
            f"systemctl --user enable --now {self.TIMER}",
        ])

    def test_creates_a_pulsar_with_its_maximum_duration(self):
        self.add_proto("shop")
        self.create_pulsar("--timeout", "5")
        self.assertEqual(self.saved_pulsars()[0]["timeout"], 5)

    def test_keeps_the_pulsars_of_a_proto_together(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.create_pulsar(name="nightly")
        self.create_pulsar(name="weekly")
        self.create_pulsar(proto="blog", name="nightly")
        self.assertEqual([pulsar["name"] for pulsar in self.saved_pulsars()], ["nightly", "weekly"])
        self.assertEqual([pulsar["name"] for pulsar in self.saved_pulsars("blog")], ["nightly"])

    def assert_pulsar_refused(self, message, *args, **env):
        before = sorted(self.home.rglob("*"))
        result = self.pulsar("create", *args, **env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("systemctl")])
        self.assertEqual(sorted(self.home.rglob("*")), before)

    def test_refuses_an_invalid_pulsar_name(self):
        self.add_proto("shop")
        for name in ("Nightly", "my_task", "-x", "x-", "", "x" * 64, "a.b", "../evil"):
            with self.subTest(name=name):
                # After "--", even "-x" reaches the validation of names rather than the options.
                self.assert_pulsar_refused("lowercase letters, digits and dashes",
                                           "--shell", "true", "--schedule", "daily", "shop", "--", name)
        self.assertFalse(self.pulsars.exists())

    def test_refuses_a_name_already_taken_in_the_proto(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.log.write_text("")
        self.assert_pulsar_refused("shop already has a Pulsar named 'nightly'",
                                   "shop", "nightly", "--shell", "other", "--schedule", "daily")
        self.assertEqual(self.saved_pulsars()[0]["command"], "echo hello")

    def test_refuses_a_pulsar_on_a_proto_that_does_not_exist(self):
        self.assert_pulsar_refused("no Proto named 'ghost'", "ghost", "nightly", "--shell", "true", "--schedule", "daily")
        self.assertFalse(self.pulsars.exists())

    def test_refuses_a_schedule_that_systemd_cannot_read(self):
        self.add_proto("shop")
        self.assert_pulsar_refused("Failed to parse calendar specification 'every night'",
                                   "shop", "nightly", "--shell", "true", "--schedule", "every night",
                                   FAKE_CALENDAR_INVALID="1")
        self.assertFalse(self.pulsars.exists())

    def test_refuses_a_schedule_that_never_comes(self):
        self.add_proto("shop")
        self.assert_pulsar_refused("never", "shop", "nightly", "--shell", "true", "--schedule", "2020-01-01 03:00:00",
                                   FAKE_CALENDAR_NEVER="1")

    def test_refuses_a_schedule_on_several_lines(self):
        # A line more would be a setting more in the drop-in of the timer.
        self.add_proto("shop")
        self.assert_pulsar_refused("invalid schedule", "shop", "nightly", "--shell", "true",
                                   "--schedule", "daily\nExecStart=/bin/evil")
        self.assertNotIn("systemd-analyze", "\n".join(self.calls()))

    def test_refuses_an_invalid_maximum_duration(self):
        self.add_proto("shop")
        for timeout in ("0", "-5", "1.5", "abc", "1441"):
            with self.subTest(timeout=timeout):
                result = self.pulsar("create", "shop", "nightly", "--shell", "true", "--schedule", "daily",
                                     f"--timeout={timeout}")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid maximum duration", result.stderr)
        self.assertFalse(self.pulsars.exists())

    def test_refuses_an_empty_command(self):
        self.add_proto("shop")
        self.assert_pulsar_refused("empty command", "shop", "nightly", "--shell", " ", "--schedule", "daily")

    def test_refuses_a_pulsar_without_a_command_or_a_schedule(self):
        self.add_proto("shop")
        for args in (("--schedule", "daily"), ("--shell", "true")):
            with self.subTest(args=args):
                result = self.pulsar("create", "shop", "nightly", *args)
                self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.pulsars.exists())

    def test_keeps_no_pulsar_whose_timer_cannot_start(self):
        self.add_proto("shop")
        self.create_pulsar(name="weekly")
        failure = "Failed to connect to bus: No medium found"
        result = self.pulsar("create", "shop", "nightly", "--shell", "true", "--schedule", "daily",
                             FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(failure, result.stderr)
        self.assertEqual([pulsar["name"] for pulsar in self.saved_pulsars()], ["weekly"])
        self.assertFalse(self.timer_dropin().parent.exists())

    def test_creates_a_pulsar_that_may_modify_a_proto_of_github(self):
        self.add_github_proto("shop")
        result = self.create_pulsar("--modify")
        self.assertTrue(self.saved_pulsars()[0]["modify"])
        self.assertIn("draft pull request", result.stdout)

    def test_refuses_a_pulsar_that_may_modify_a_proto_without_github(self):
        self.add_local_proto("shop")
        result = self.pulsar("create", "shop", "nightly", "--shell", "true", "--schedule", "daily", "--modify")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no repository on GitHub", result.stderr)
        self.assertFalse(self.pulsars.exists())
        self.assertFalse([call for call in self.calls() if call.startswith("systemctl")])

    # --- pulsar create --claude -------------------------------------------------

    PROMPT = "Run the tests and tell me what fails."

    def create_claude_pulsar(self, *options, proto="shop", name="nightly", prompt=PROMPT, **env):
        result = self.pulsar("create", proto, name, "--claude", prompt, "--schedule", self.SCHEDULE, *options, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_creates_a_claude_pulsar_with_its_defaults(self):
        self.add_proto("shop")
        result = self.create_claude_pulsar()
        self.assertEqual(self.saved_pulsars(), [{
            "name": "nightly", "kind": "claude", "prompt": self.PROMPT, "schedule": self.SCHEDULE,
            "modify": False, "timeout": 30, "max_turns": 50, "model": "default", "enabled": True,
        }])
        self.assertIn("nightly", result.stdout)
        self.assertIn(f"systemctl --user enable --now {self.TIMER}", self.calls())

    def test_creates_a_claude_pulsar_with_its_model_and_limits(self):
        self.add_proto("shop")
        for model in ("opus", "sonnet", "haiku", "default"):
            with self.subTest(model=model):
                self.create_claude_pulsar("--model", model, "--max-turns", "12", "--timeout", "90", name=f"with-{model}")
                pulsar = self.saved_pulsars()[-1]
                self.assertEqual((pulsar["model"], pulsar["max_turns"], pulsar["timeout"]), (model, 12, 90))

    def test_refuses_an_unknown_model(self):
        self.add_proto("shop")
        for model in ("gpt-5", "Opus", "claude-opus-5-5", ""):
            with self.subTest(model=model):
                self.assert_pulsar_refused("unknown model", "shop", "nightly", "--claude", self.PROMPT,
                                           "--schedule", "daily", "--model", model)
        result = self.pulsar("create", "shop", "nightly", "--claude", self.PROMPT, "--schedule", "daily",
                             "--model", "gpt-5")
        for model in ("default", "opus", "sonnet", "haiku"):
            self.assertIn(model, result.stderr)
        self.assertFalse(self.pulsars.exists())

    def test_refuses_a_claude_pulsar_on_haiku_that_may_modify(self):
        # The auto mode of Claude Code, which lets a Pulse write unattended, does not run haiku.
        self.add_github_proto("shop")
        self.assert_pulsar_refused("haiku cannot modify", "shop", "nightly", "--claude", self.PROMPT,
                                   "--schedule", "daily", "--model", "haiku", "--modify")
        self.assertFalse(self.pulsars.exists())
        self.create_claude_pulsar("--model", "haiku", name="read-only")
        self.create_claude_pulsar("--model", "sonnet", "--modify", name="may-modify")

    def test_refuses_an_empty_prompt(self):
        self.add_proto("shop")
        for prompt in ("", "  \n "):
            with self.subTest(prompt=prompt):
                self.assert_pulsar_refused("empty prompt", "shop", "nightly", "--claude", prompt, "--schedule", "daily")
        self.assertFalse(self.pulsars.exists())

    def test_refuses_an_invalid_number_of_turns(self):
        self.add_proto("shop")
        for turns in ("0", "-3", "2.5", "many", "1001"):
            with self.subTest(turns=turns):
                result = self.pulsar("create", "shop", "nightly", "--claude", self.PROMPT, "--schedule", "daily",
                                     f"--max-turns={turns}")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid number of turns", result.stderr)
        self.assertFalse(self.pulsars.exists())

    def test_refuses_the_options_of_claude_on_a_shell_pulsar(self):
        self.add_proto("shop")
        for option in (("--model", "opus"), ("--max-turns", "10")):
            with self.subTest(option=option):
                self.assert_pulsar_refused("only for a claude Pulsar", "shop", "nightly", "--shell", "true",
                                           "--schedule", "daily", *option)

    def test_refuses_a_pulsar_with_both_a_prompt_and_a_command(self):
        self.add_proto("shop")
        result = self.pulsar("create", "shop", "nightly", "--claude", self.PROMPT, "--shell", "true",
                             "--schedule", "daily")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.pulsars.exists())

    # --- pulsar list ----------------------------------------------------------

    def test_lists_the_pulsars_of_every_proto_in_json(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.create_pulsar(name="weekly", schedule="Mon *-*-* 09:00:00")
        self.create_pulsar(name="nightly")
        self.create_pulsar(proto="blog", name="audit")
        result = self.pulsar("list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        pulsars = json.loads(result.stdout)["pulsars"]
        self.assertEqual([(pulsar["proto"], pulsar["name"]) for pulsar in pulsars],
                         [("blog", "audit"), ("shop", "nightly"), ("shop", "weekly")])
        self.assertEqual(pulsars[2], {
            "proto": "shop", "name": "weekly", "kind": "shell", "command": "echo hello",
            "schedule": "Mon *-*-* 09:00:00", "modify": False, "timeout": 30, "enabled": True,
            "next": "2026-10-03T01:00:00Z",
        })
        self.assertIn("systemd-analyze calendar -- Mon *-*-* 09:00:00", self.calls())

    def test_gives_the_next_pulse_on_a_server_in_utc(self):
        self.add_proto("shop")
        self.create_pulsar()
        result = self.pulsar("list", "--json", FAKE_CALENDAR_UTC="1")
        self.assertEqual(json.loads(result.stdout)["pulsars"][0]["next"], "2026-10-03T03:00:00Z")

    def test_gives_no_next_pulse_to_a_paused_pulsar(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause", "shop", "nightly")
        pulsars = json.loads(self.pulsar("list", "--json").stdout)["pulsars"]
        self.assertEqual((pulsars[0]["enabled"], pulsars[0]["next"]), (False, None))

    def test_gives_no_next_pulse_while_all_the_pulsars_are_paused(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause-all")
        listed = json.loads(self.pulsar("list", "--json").stdout)
        self.assertEqual((listed["paused"], listed["pulsars"][0]["next"]), (True, None))

    def test_gives_no_next_pulse_to_a_schedule_that_no_longer_comes(self):
        self.add_proto("shop")
        self.create_pulsar(schedule="2026-10-04 03:00:00")
        result = self.pulsar("list", "--json", FAKE_CALENDAR_NEVER="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(json.loads(result.stdout)["pulsars"][0]["next"])

    def test_lists_the_pulsars_of_one_proto(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.create_pulsar()
        self.create_pulsar(proto="blog", name="audit")
        result = self.pulsar("list", "shop", "--json")
        self.assertEqual([pulsar["name"] for pulsar in json.loads(result.stdout)["pulsars"]], ["nightly"])
        result = self.pulsar("list", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0].split(), ["PROTO", "PULSAR", "KIND", "STATE", "SCHEDULE"])
        self.assertEqual(lines[1].split(), ["shop", "nightly", "shell", "enabled", "*-*-*", "03:00:00"])
        self.assertEqual(len(lines), 2)

    def test_lists_no_pulsar(self):
        self.assertEqual(json.loads(self.pulsar("list", "--json").stdout), {"pulsars": [], "paused": False})
        result = self.pulsar("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No Pulsars", result.stdout)

    def test_refuses_to_list_the_pulsars_of_a_proto_that_does_not_exist(self):
        result = self.pulsar("list", "ghost")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'ghost'", result.stderr)

    # --- pulsar delete --------------------------------------------------------

    def test_deletes_a_pulsar_and_its_timer_and_keeps_the_others(self):
        self.add_proto("shop")
        self.create_pulsar(name="nightly")
        self.create_pulsar(name="weekly")
        self.log.write_text("")
        result = self.pulsar("delete", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([pulsar["name"] for pulsar in self.saved_pulsars()], ["weekly"])
        self.assertFalse(self.timer_dropin().parent.exists())
        self.assertTrue(self.timer_dropin("shop.weekly").exists())
        systemctl = [call for call in self.calls() if call.startswith("systemctl")]
        self.assertEqual(systemctl[:2], [
            f"systemctl --user disable --now {self.TIMER}",
            "systemctl --user stop nebula-pulse@shop.nightly.service",
        ])
        self.assertEqual(systemctl[-1], "systemctl --user daemon-reload")
        self.assertIn("Deleted the Pulsar nightly of shop", result.stdout)

    def test_deletes_the_last_pulsar_of_a_proto_and_its_file(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.assertEqual(self.pulsar("delete", "shop", "nightly").returncode, 0)
        self.assertFalse((self.pulsars / "shop.json").exists())
        self.assertEqual(json.loads(self.pulsar("list", "--json").stdout), {"pulsars": [], "paused": False})

    def test_deletes_the_clone_and_the_stack_a_failed_pulse_left(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="exit 1")
        self.pulse("run", "shop", "nightly")
        clone = self.pulses / "clones/shop.nightly"
        self.assertTrue(clone.is_dir())
        self.log.write_text("")
        result = self.pulsar("delete", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(clone.exists())
        self.assertIn("docker compose --project-name pulse_shop_nightly down --volumes --remove-orphans",
                      "\n".join(self.calls()))
        self.assertIn("docker rm --force --volumes nebula-enclosure-shop.nightly", "\n".join(self.calls()))

    def test_refuses_to_delete_a_pulsar_that_does_not_exist(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.log.write_text("")
        for proto, name in (("shop", "ghost"), ("ghost", "nightly"), ("shop", "../shop")):
            with self.subTest(proto=proto, name=name):
                result = self.pulsar("delete", proto, name)
                self.assertEqual(result.returncode, 1)
                self.assertIn("no Pulsar named", result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(len(self.saved_pulsars()), 1)

    # --- pulse run --------------------------------------------------------------

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True, text=True,
                              env={**os.environ, **GIT_IDENTITY}).stdout

    def commit(self, folder, files, message="Change"):
        for path, text in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text)
        self.git("add", "--all", cwd=folder)
        self.git("commit", "--quiet", "--message", message, cwd=folder)

    def add_github_proto(self, name, files=None):
        """A Proto cloned from its repository on GitHub: a bare repository of FAKE_GH_REMOTES, empty
        without files, else holding them on its default branch."""
        remote = self.root / "remotes" / ORG / name
        self.git("init", "--quiet", "--bare", "--initial-branch=main", str(remote))
        folder = self.protos / name
        self.git("clone", "--quiet", str(remote), str(folder))
        if files:
            self.commit(folder, files, "First")
            self.git("push", "--quiet", "origin", "main", cwd=folder)
        remotes = self.env.get("FAKE_GIT_REMOTES", "")
        self.env["FAKE_GIT_REMOTES"] = f"{remotes} {name}=https://github.com/{ORG}/{name}.git".strip()
        self.link(name)
        return folder

    def add_local_proto(self, name, files=None):
        """A Proto created with --local, its commits on main, if files are given."""
        folder = self.protos / name
        self.git("init", "--quiet", "--initial-branch=main", str(folder))
        if files:
            self.commit(folder, files, "First")
        return folder

    def snapshot(self, folder):
        """Every file of a folder, its git repository included, with its content and permissions."""
        return {
            str(path.relative_to(folder)): (path.read_bytes() if path.is_file() else None, path.stat().st_mode)
            for path in sorted(folder.rglob("*"))
        }

    def pulse(self, *args, **env):
        if args[:1] == ("run",):
            # The sockets the warden opens for the clone of the Pulse: nebula only waits for them to be there.
            self.open_warden_socket(".".join(args[1:3]))
        return self.nebula("pulse", *args, **env)

    def pulse_ids(self, *args):
        result = self.pulse("list", *args, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return [pulse["id"] for pulse in json.loads(result.stdout)["pulses"]]

    def report(self, pulse_id=None):
        """The report of a Pulse, by default the latest one."""
        result = self.pulse("show", pulse_id or self.pulse_ids()[0], "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def set_timeout(self, minutes, proto="shop"):
        """Below a minute, which the CLI refuses: the runner reads what the file says."""
        path = self.pulsars / f"{proto}.json"
        saved = json.loads(path.read_text())
        for pulsar in saved["pulsars"]:
            pulsar["timeout"] = minutes
        path.write_text(json.dumps(saved))

    def clone(self, instance="shop.nightly"):
        return self.pulses / "clones" / instance

    def test_runs_a_shell_pulse_in_a_fresh_clone_of_the_default_branch(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        (folder / "README").write_text("not committed\n")
        self.create_pulsar(command='echo "pwd=$(pwd)"; echo "project=$COMPOSE_PROJECT_NAME"; cat README')
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)

        report = self.report()
        self.assertEqual((report["proto"], report["pulsar"], report["kind"]), ("shop", "nightly", "shell"))
        self.assertEqual((report["status"], report["reason"], report["exit_code"]), ("success", None, 0))
        self.assertIn(f"gh repo clone {ORG}/shop", "\n".join(self.calls()))
        lines = report["output"].splitlines()
        self.assertIn("pushed", lines)
        self.assertNotIn("not committed", lines)
        self.assertIn("project=pulse_shop_nightly", lines)
        # Outside the folder of the Protos, in the state of dev.
        workdir = next(line for line in lines if line.startswith("pwd=")).removeprefix("pwd=")
        self.assertEqual(os.path.realpath(workdir), os.path.realpath(self.clone()))
        self.assertFalse(os.path.realpath(workdir).startswith(os.path.realpath(self.protos)))
        self.assertIn(report["id"], result.stdout)
        self.assertIn("success", result.stdout)

    def enclosure_run(self):
        """The arguments of docker run of the enclosure of the Pulse: its options, then its command."""
        runs = [call.rsplit(" @ ", 1)[0].split(" ")[2:] for call in self.calls()
                if call.startswith("docker run ") and ENCLOSURE_IMAGE in call]
        self.assertEqual(len(runs), 1, self.calls())
        image = runs[0].index(ENCLOSURE_IMAGE)
        return runs[0][:image], runs[0][image + 1:]

    def pulse_home(self, instance="shop.nightly"):
        return self.pulses / "homes" / instance

    def test_runs_a_pulse_in_a_throwaway_enclosure_of_its_proto_on_its_clone(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="echo hello")
        self.log.write_text("")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        options, command = self.enclosure_run()
        self.assertEqual(command, ["bash", "-c", "echo", "hello"])
        clone = str(self.clone())
        self.assertEqual(self.options(options, "--name"), ["nebula-enclosure-shop.nightly"])
        self.assertEqual(self.options(options, "--workdir"), [clone])
        # Hardened as the enclosure of its Proto.
        self.assertNotIn("--userns", options)
        self.assertNotIn("--privileged", options)
        self.assertEqual(self.options(options, "--cap-drop"), ["ALL"])
        self.assertEqual(self.options(options, "--cap-add"), ["CHOWN", "DAC_OVERRIDE", "FOWNER", "FSETID", "KILL"])
        self.assertEqual(self.options(options, "--security-opt"), ["no-new-privileges"])
        for flag in ("--read-only", "--rm", "--interactive"):
            self.assertIn(flag, options)
        self.assertEqual(self.options(options, "--network"), ["nebula-enclosure-shop.nightly"])
        environment = self.options(options, "--env")
        self.assertIn("COMPOSE_PROJECT_NAME=pulse_shop_nightly", environment)
        self.assertIn("DOCKER_HOST=unix:///run/nebula-warden/docker.sock", environment)
        self.assertFalse([value for value in environment if "TOKEN" in value or "GH_" in value])
        # Its clone at its own path, in place of the folder of the Proto; a home and sockets of its own.
        mounts = self.mounts(options)
        self.assertEqual(mounts[clone], (clone, False))
        self.assertEqual(mounts[str(self.home)], (str(self.pulse_home()), False))
        self.assertEqual(mounts["/run/nebula-warden"], (str(self.runtime / "nebula-warden" / "shop.nightly"), False))
        self.assertEqual(mounts[MANAGED_INSTRUCTIONS], (str(self.managed_instructions), True))
        self.assertNotIn(str(folder), [source for source, _ in mounts.values()])
        self.assertNotIn(str(self.home_of("shop")), [source for source, _ in mounts.values()])
        self.assertEqual(self.report()["output"], "hello\n")
        # Its own network, created before it, removed after it, with the enclosure.
        calls = [call.rsplit(" @ ", 1)[0] for call in self.calls() if call.startswith("docker ")]
        run = next(index for index, call in enumerate(calls) if ENCLOSURE_IMAGE in call)
        created = calls.index("docker network create --label nebula.enclosure=shop.nightly nebula-enclosure-shop.nightly")
        removed = calls.index("docker rm --force --volumes nebula-enclosure-shop.nightly")
        self.assertLess(created, run)
        self.assertLess(run, removed)
        self.assertLess(removed, calls.index("docker network rm nebula-enclosure-shop.nightly"))
        self.assertFalse((self.root / "networks" / "nebula-enclosure-shop.nightly").exists())
        self.assertFalse(self.pulse_home().exists())

    def test_gives_the_clone_to_the_root_of_the_containers_during_the_pulse_and_back_to_dev_after(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command='cat "$FAKE_OWNERS"; exit 1')
        self.pulse("run", "shop", "nightly")
        report = self.report()
        clone = str(self.clone())
        during = json.loads(report["output"].splitlines()[0])
        self.assertEqual(during[os.path.join(clone, "README")], f"{USERNS_UID}:{USERNS_UID}")
        # Kept after a failure, for the runner and the next Pulse: dev's again.
        after = json.loads(self.owners.read_text())
        self.assertEqual(after[os.path.join(clone, "README")], f"{os.getuid()}:{os.getgid()}")
        self.assertTrue(self.clone().exists())

    def test_gives_the_enclosure_of_a_pulse_a_home_of_its_own_without_the_history_of_its_proto(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        (self.home / ".claude.json").write_text(json.dumps({
            "oauthAccount": {"emailAddress": "owner@example.com"}, "numStartups": 3,
            "projects": {str(self.protos / "shop"): {"history": ["secret"]}, str(self.protos / "blog"): {}},
            "mcpServers": {"docs": {"type": "http", "url": "https://docs.example.com/mcp"}},
        }))
        self.create_pulsar(command=f'cat "{self.pulse_home()}/.claude.json"')
        self.pulse("run", "shop", "nightly")
        config = json.loads(self.report()["output"])
        self.assertEqual(config["oauthAccount"], {"emailAddress": "owner@example.com"})
        self.assertEqual(config["mcpServers"], {"docs": {"type": "http", "url": "https://docs.example.com/mcp"}})
        self.assertEqual(config["projects"], {str(self.clone()): {"hasTrustDialogAccepted": True}})
        self.assertFalse(self.pulse_home().exists())

    def test_removes_the_enclosure_its_network_and_its_home_after_a_failed_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="exit 3")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.report()["exit_code"], 3)
        self.assertIn("docker rm --force --volumes nebula-enclosure-shop.nightly", "\n".join(self.calls()))
        self.assertFalse((self.root / "networks" / "nebula-enclosure-shop.nightly").exists())
        self.assertFalse(self.pulse_home().exists())

    def test_fails_a_pulse_when_the_warden_has_no_sockets_for_its_clone(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="echo ran")
        result = self.nebula("pulse", "run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual(report["status"], "failure")
        self.assertIn("the warden has no socket of Docker for shop.nightly", report["output"])
        self.assertNotIn("ran", report["output"].splitlines())
        self.assertFalse([call for call in self.calls() if ENCLOSURE_IMAGE in call])

    def test_runs_no_pulse_without_the_id_of_the_image_of_the_enclosures(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="echo ran")
        # A tag is never trusted: a build of a Proto can give it to its own image (ADR 0036).
        for content in ("nebula-enclosure:0123456789ab\n", ""):
            self.enclosure_image_file.write_text(content)
            result = self.pulse("run", "shop", "nightly")
            self.assertEqual(result.returncode, 1)
            self.assertIn("does not hold the id of the image of the enclosures", self.report()["output"])
            self.assertFalse([call for call in self.calls() if call.startswith("docker run ") and "nebula-enclosure:" in call])

    def test_gives_the_pulse_the_tokens_of_its_proto_with_the_global_ones(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.mcp_proto_tokens.mkdir(mode=0o700, parents=True)
        self.mcp_tokens.write_text('NEBULA_MCP_DOCS="global"\n')
        (self.mcp_proto_tokens / "shop.env").write_text('NEBULA_MCP_DB="shop db"\n')
        (self.mcp_proto_tokens / "blog.env").write_text('NEBULA_MCP_BLOG="blog only"\n')
        self.create_pulsar(command='echo "db=$NEBULA_MCP_DB"; echo "docs=$NEBULA_MCP_DOCS"; echo "blog=$NEBULA_MCP_BLOG"')
        # The enclosure gets the global tokens and those of its Proto, by name, never those of another Proto.
        self.pulse("run", "shop", "nightly", NEBULA_MCP_BLOG="of the runner")
        self.assertEqual(self.report()["output"].splitlines(), ["db=shop db", "docs=global", "blog="])
        options, _ = self.enclosure_run()
        self.assertEqual(sorted(value for value in self.options(options, "--env") if value.startswith("NEBULA_MCP_")),
                         ["NEBULA_MCP_DB", "NEBULA_MCP_DOCS"])

    def test_gives_the_command_the_clone_as_its_working_directory_whatever_it_inherits(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command='echo "$PWD"')
        self.pulse("run", "shop", "nightly", PWD=str(self.root))
        self.assertEqual(self.report()["output"].splitlines(), [str(self.clone())])

    def test_gives_the_start_and_the_duration_of_a_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="sleep 1")
        self.pulse("run", "shop", "nightly")
        report = self.report()
        self.assertGreaterEqual(report["duration"], 1)
        self.assertRegex(report["started"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
        self.assertRegex(report["id"], r"^shop\.nightly\.\d{8}T\d{6}Z$")

    def test_copies_the_env_file_of_the_proto_into_the_clone(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        (folder / ".env").write_text("TOKEN=of-the-day\n")
        self.create_pulsar(command="cat .env")
        self.pulse("run", "shop", "nightly")
        self.assertIn("TOKEN=of-the-day", self.report()["output"])

    def test_runs_without_an_env_file(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="test ! -e .env")
        self.pulse("run", "shop", "nightly")
        self.assertEqual(self.report()["status"], "success")

    def test_clones_the_committed_state_of_the_current_branch_of_a_local_proto(self):
        folder = self.add_local_proto("shop", {"README": "main\n"})
        self.git("checkout", "--quiet", "-b", "work", cwd=folder)
        self.commit(folder, {"README": "work\n"})
        (folder / "README").write_text("not committed\n")
        self.create_pulsar(command="cat README; git branch --show-current")
        self.pulse("run", "shop", "nightly")
        report = self.report()
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["output"].splitlines(), ["work", "work"])
        self.assertFalse([call for call in self.calls() if call.startswith("gh ")])

    def test_never_touches_the_folder_of_the_proto(self):
        for kind in ("github", "local"):
            with self.subTest(kind=kind):
                name = f"shop-{kind}"
                if kind == "github":
                    folder = self.add_github_proto(name, {"README": "pushed\n"})
                else:
                    folder = self.add_local_proto(name, {"README": "main\n"})
                (folder / "draft.txt").write_text("work in progress\n")
                (folder / ".env").write_text("A=1\n")
                before = self.snapshot(folder)
                branches = self.git("branch", "--all", cwd=folder)
                self.create_pulsar(proto=name, command=(
                    "echo changed > README; rm -f .env; git add --all; git commit --quiet -m Pulse; "
                    "git push --quiet origin HEAD:main; git push --quiet origin HEAD:pulse; exit 0"
                ))
                self.pulse("run", name, "nightly")
                self.assertEqual(self.snapshot(folder), before)
                self.assertEqual(self.git("branch", "--all", cwd=folder), branches)
                self.assertFalse([call for call in self.calls()
                                  if call.startswith("docker ") and call.endswith(f"@ {folder.resolve()}")])

    def test_removes_the_stack_of_the_pulse_and_never_the_one_of_the_day(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        self.log.write_text("")
        self.pulse("run", "shop", "nightly", FAKE_VOLUMES="pulse_shop_nightly_data")
        calls = [call.rsplit(" @ ", 1) for call in self.calls() if call.startswith("docker ")]
        # By its project alone, out of the clone whose compose file the Pulse wrote; its volumes by their label too.
        down = ["docker compose --project-name pulse_shop_nightly down --volumes --remove-orphans",
                os.path.realpath(self.pulses)]
        self.assertEqual([call for call in calls if call[0].startswith("docker compose ")], [down])
        self.assertIn("docker volume ls --quiet --filter label=com.docker.compose.project=pulse_shop_nightly",
                      [call[0] for call in calls])
        self.assertIn("docker volume rm pulse_shop_nightly_data", [call[0] for call in calls])
        self.assertNotIn(str(folder.resolve()), "\n".join(call[0] for call in calls))
        # Stopped before the clone goes back to dev: none of its containers writes in it any more.
        give_back = max(index for index, call in enumerate(calls) if call[0].startswith("docker run ")
                        and "--userns host" in call[0])
        self.assertLess(calls.index(down), give_back)

    def test_removes_the_clone_of_a_successful_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        self.pulse("run", "shop", "nightly")
        self.assertFalse(self.clone().exists())
        self.assertIsNone(self.report()["clone"])

    def test_keeps_the_clone_of_a_failed_pulse_until_the_next_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command='test -e leftover && echo stale; touch leftover; echo "exit $PULSE_EXIT"; exit "$PULSE_EXIT"')
        result = self.pulse("run", "shop", "nightly", PULSE_EXIT="3")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual((report["status"], report["exit_code"]), ("failure", 3))
        self.assertIn("exit 3", report["output"])
        self.assertEqual(os.path.realpath(report["clone"]), os.path.realpath(self.clone()))
        self.assertTrue((self.clone() / "leftover").exists())
        # The stack goes even after a failure.
        self.assertIn("down --volumes", "\n".join(self.calls()))

        self.log.write_text("")
        result = self.pulse("run", "shop", "nightly", PULSE_EXIT="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.report()
        self.assertEqual(report["status"], "success")
        self.assertNotIn("stale", report["output"])
        # What the stack of the failed Pulse may still hold goes before its clone.
        down = f"docker compose --project-name pulse_shop_nightly down --volumes --remove-orphans @ {os.path.realpath(self.pulses)}"
        self.assertEqual([call for call in self.calls() if call.startswith("docker compose ")], [down, down])
        self.assertFalse(self.clone().exists())

    def test_skips_a_pulse_on_an_empty_repository(self):
        marker = self.root / "ran"
        for kind in ("github", "local"):
            with self.subTest(kind=kind):
                name = f"shop-{kind}"
                if kind == "github":
                    self.add_github_proto(name)
                else:
                    self.add_local_proto(name)
                self.create_pulsar(proto=name, command=f"touch {marker}")
                self.log.write_text("")
                result = self.pulse("run", name, "nightly")
                self.assertEqual(result.returncode, 0, result.stderr)
                report = self.report()
                self.assertEqual((report["status"], report["reason"]), ("skipped", "empty repository"))
                self.assertIn("empty repository", result.stdout)
                self.assertFalse(marker.exists())
                self.assertFalse(self.clone(f"{name}.nightly").exists())
                self.assertFalse([call for call in self.calls() if call.startswith("docker ")])

    def test_stops_a_pulse_past_its_maximum_duration(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="echo started; sleep 30; echo finished")
        self.set_timeout(0.02)
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual(report["status"], "timeout")
        self.assertLess(report["duration"], 20)
        self.assertIn("started", report["output"])
        self.assertNotIn("finished", report["output"])
        self.assertTrue(self.clone().exists())
        # The enclosure is stopped, with what the command started in it: the client of Docker alone would leave it.
        self.assertIn("docker stop --time 10 nebula-enclosure-shop.nightly", "\n".join(self.calls()))
        self.assertIn("down --volumes", "\n".join(self.calls()))

    def test_keeps_the_last_64_kib_of_the_output(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="head -c 100000 /dev/zero | tr '\\0' a; echo; echo END")
        self.pulse("run", "shop", "nightly")
        output = self.report()["output"]
        self.assertLessEqual(len(output.encode()), 64 * 1024)
        self.assertGreater(len(output), 60 * 1024)
        self.assertTrue(output.endswith("END\n"))

    def test_fails_a_pulse_whose_stack_cannot_be_removed(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        failure = "Cannot connect to the Docker daemon"
        result = self.pulse("run", "shop", "nightly", FAKE_COMPOSE_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual(report["status"], "failure")
        self.assertIn(failure, report["output"])
        self.assertTrue(self.clone().exists())

    def test_fails_a_pulse_of_a_proto_that_no_longer_exists(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        shutil.rmtree(folder)
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual(report["status"], "failure")
        self.assertIn("no Proto named 'shop'", report["output"])

    def test_refuses_to_run_a_pulsar_that_does_not_exist(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        result = self.pulse("run", "shop", "ghost")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Pulsar named 'ghost' in shop", result.stderr)
        self.assertEqual(self.pulse_ids(), [])

    def test_runs_a_pulsar_named_as_its_timer_names_it(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        result = self.pulse("run", "shop.nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.report()["status"], "success")

    def test_purges_the_reports_older_than_90_days(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        reports = self.pulses / "reports"
        reports.mkdir(parents=True)
        now = time.time()
        for pulse_id, days in (("shop.nightly.20260601T030000Z", 91), ("shop.nightly.20260701T030000Z", 89)):
            path = reports / f"{pulse_id}.json"
            path.write_text(json.dumps({"id": pulse_id, "proto": "shop", "pulsar": "nightly", "status": "success",
                                        "started": "2026-06-01T05:00:00+02:00"}))
            os.utime(path, (now - days * 86400, now - days * 86400))
        self.pulse("run", "shop", "nightly")
        ids = self.pulse_ids()
        self.assertEqual(len(ids), 2)
        self.assertIn("shop.nightly.20260701T030000Z", ids)
        self.assertNotIn("shop.nightly.20260601T030000Z", ids)

    # --- pulse run: claude ------------------------------------------------------

    def claude_runs(self):
        """The calls of claude, oldest first."""
        if not self.claude_calls.exists():
            return []
        return [json.loads(line) for line in self.claude_calls.read_text().splitlines()]

    def option(self, args, name):
        """The value given to an option of claude."""
        return args[args.index(name) + 1]

    def denied_tools(self, args):
        """The rules given to --disallowedTools: every argument after it, up to the next option."""
        rules = []
        for arg in args[args.index("--disallowedTools") + 1:]:
            if arg.startswith("-"):
                break
            rules.append(arg)
        return rules

    def test_runs_claude_in_a_fresh_clone_and_reports_its_final_message_and_turns(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        (folder / "README").write_text("not committed\n")
        self.create_claude_pulsar()
        result = self.pulse("run", "shop", "nightly", FAKE_CLAUDE_MESSAGE="Two tests fail: login and logout.",
                            FAKE_CLAUDE_TURNS="7", FAKE_CLAUDE_RUN="cat README > seen.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.report()
        self.assertEqual((report["kind"], report["status"], report["reason"]), ("claude", "success", None))
        self.assertEqual(report["output"], "Two tests fail: login and logout.")
        self.assertEqual(report["turns"], 7)
        [run] = self.claude_runs()
        self.assertEqual(os.path.realpath(run["cwd"]), os.path.realpath(self.clone()))
        self.assertEqual(run["project"], "pulse_shop_nightly")
        # The prompt goes on the input of claude: none of it can be read as an option.
        self.assertEqual(run["prompt"], self.PROMPT)
        self.assertNotIn(self.PROMPT, run["args"])
        self.assertIn("-p", run["args"])
        self.assertEqual(self.option(run["args"], "--output-format"), "json")
        self.assertEqual(self.option(run["args"], "--max-turns"), "50")
        # The default model is the one of the subscription: no --model.
        self.assertNotIn("--model", run["args"])
        self.assertIn(f"gh repo clone {ORG}/shop", "\n".join(self.calls()))
        self.assertFalse(self.clone().exists())

    def test_runs_claude_with_the_model_and_the_turns_of_the_pulsar(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar("--model", "haiku", "--max-turns", "12")
        self.pulse("run", "shop", "nightly")
        [run] = self.claude_runs()
        self.assertEqual(self.option(run["args"], "--model"), "haiku")
        self.assertEqual(self.option(run["args"], "--max-turns"), "12")

    def test_refuses_git_push_and_gh_to_claude(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        self.pulse("run", "shop", "nightly")
        [run] = self.claude_runs()
        rules = self.denied_tools(run["args"])
        for rule in ("Bash(git push)", "Bash(git push *)", "Bash(git * push *)", "Bash(gh)", "Bash(gh *)"):
            self.assertIn(rule, rules)
        # Its system prompt explains the frame, read-only here.
        instructions = self.option(run["args"], "--append-system-prompt")
        self.assertIn(str(self.clone()), instructions)
        self.assertIn("never push", instructions.lower())
        self.assertIn("read-only", instructions)

    def test_tells_claude_it_may_commit_when_its_pulsar_may_modify(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        path = self.pulsars / "shop.json"
        saved = json.loads(path.read_text())
        saved["pulsars"][0]["modify"] = True
        path.write_text(json.dumps(saved))
        self.pulse("run", "shop", "nightly")
        instructions = self.option(self.claude_runs()[0]["args"], "--append-system-prompt")
        self.assertIn("commit", instructions)
        self.assertNotIn("read-only", instructions)

    def test_ends_with_quota_when_claude_hits_the_usage_limit(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        result = self.pulse("run", "shop", "nightly", FAKE_CLAUDE="quota")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual(report["status"], "quota")
        self.assertIn("You've hit your session limit", report["output"])
        self.assertIn("quota", result.stdout)
        # Not run again: once per call, the timer brings the next one.
        self.assertEqual(len(self.claude_runs()), 1)
        self.assertIn("down --volumes", "\n".join(self.calls()))

    def test_fails_a_claude_pulse_stopped_at_its_maximum_of_turns(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar("--max-turns", "12")
        result = self.pulse("run", "shop", "nightly", FAKE_CLAUDE="max-turns", FAKE_CLAUDE_TURNS="13")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual((report["status"], report["turns"]), ("failure", 13))
        self.assertIn("maximum of 12 turns", report["output"])

    def test_fails_a_claude_pulse_on_an_error_of_claude(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        for scenario, message in (("error", "API Error: 500"), ("crash", "Invalid permission rule")):
            with self.subTest(scenario=scenario):
                result = self.pulse("run", "shop", "nightly", FAKE_CLAUDE=scenario)
                self.assertEqual(result.returncode, 1)
                report = self.report()
                self.assertEqual(report["status"], "failure")
                self.assertIn(message, report["output"])
                self.assertTrue(self.clone().exists())

    def test_stops_a_claude_pulse_past_its_maximum_duration(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        self.set_timeout(0.02)
        result = self.pulse("run", "shop", "nightly", FAKE_CLAUDE="hang")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual(report["status"], "timeout")
        self.assertLess(report["duration"], 20)
        self.assertIn("thinking", report["output"])
        self.assertNotIn("finished", report["output"])
        self.assertIn("maximum duration", report["output"])

    def test_fails_a_claude_pulse_when_claude_cannot_run(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        self.claude.unlink()
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        report = self.report()
        self.assertEqual(report["status"], "failure")
        self.assertIn(str(self.claude), report["output"])

    def test_never_lets_a_claude_pulse_touch_the_folder_of_the_proto(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        (folder / "draft.txt").write_text("work in progress\n")
        before = self.snapshot(folder)
        self.create_claude_pulsar()
        self.pulse("run", "shop", "nightly", FAKE_CLAUDE_RUN="echo changed > README; git commit --quiet -am Pulse")
        self.assertEqual(self.snapshot(folder), before)

    def test_reports_no_turns_for_a_shell_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        self.pulse("run", "shop", "nightly")
        self.assertIsNone(self.report()["turns"])
        self.assertEqual(self.claude_runs(), [])

    def test_shows_the_report_of_a_claude_pulse_as_text(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        self.pulse("run", "shop", "nightly", FAKE_CLAUDE_MESSAGE="Nothing to fix.", FAKE_CLAUDE_TURNS="4")
        result = self.pulse("show", self.pulse_ids()[0])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("(claude)", result.stdout)
        self.assertIn("Turns: 4", result.stdout)
        self.assertIn("Nothing to fix.", result.stdout)

    def test_lists_a_claude_pulsar_as_a_table(self):
        self.add_proto("shop")
        self.create_claude_pulsar()
        lines = self.pulsar("list", "shop").stdout.splitlines()
        self.assertEqual(lines[1].split()[:3], ["shop", "nightly", "claude"])

    # --- pulse run: draft pull request (ADR 0018) -------------------------------

    def remote(self, name="shop"):
        return self.root / "remotes" / ORG / name

    def remote_branches(self, name="shop"):
        return self.git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=self.remote(name)).split()

    def remote_head(self, branch, name="shop"):
        return self.git("rev-parse", f"refs/heads/{branch}", cwd=self.remote(name)).strip()

    def remote_file(self, branch, path, name="shop"):
        return self.git("show", f"{branch}:{path}", cwd=self.remote(name))

    def remote_commits(self, branch, name="shop"):
        """The subjects of the commits of the branch on top of main, newest first."""
        return self.git("log", "--format=%s", f"main..{branch}", cwd=self.remote(name)).splitlines()

    def pull_requests(self):
        return json.loads(self.prs.read_text()) if self.prs.exists() else []

    def gh_pr_calls(self):
        return [call for call in self.calls() if call.startswith("gh pr ")]

    def test_commits_what_a_pulse_left_and_opens_a_draft_pull_request(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        main = self.remote_head("main")
        self.create_pulsar("--modify", command="echo changed > README; echo new > added.txt; echo Updated README")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)

        # The fixed branch of the Pulsar, one commit of the runner on top of the default branch.
        self.assertEqual(self.remote_head("main"), main)
        self.assertEqual(sorted(self.remote_branches()), ["main", "pulsar/nightly"])
        report = self.report()
        self.assertEqual(self.remote_commits("pulsar/nightly"), [f"Pulse {report['id']} of the Pulsar nightly"])
        self.assertEqual(self.remote_file("pulsar/nightly", "README"), "changed\n")
        self.assertEqual(self.remote_file("pulsar/nightly", "added.txt"), "new\n")

        [pr] = self.pull_requests()
        self.assertEqual((pr["repo"], pr["head"], pr["base"], pr["draft"]), (f"{ORG}/shop", "pulsar/nightly", "main", True))
        self.assertIn("nightly", pr["title"])
        # Its body holds the report of the Pulse.
        self.assertIn(report["id"], pr["body"])
        self.assertIn("success", pr["body"])
        self.assertIn("Updated README", pr["body"])
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["pull_request"], pr["url"])
        self.assertIn(pr["url"], result.stdout)
        self.assertFalse(self.clone().exists())

    def test_clones_pushes_and_opens_its_pull_request_with_a_token_of_the_repository_of_the_proto_alone(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command='echo "${GH_TOKEN:-none}" > token.txt')
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The command of the Pulse never gets the token of the runner.
        self.assertEqual(self.remote_file("pulsar/nightly", "token.txt"), "none\n")
        # Asked again to push: a Pulse may outlast the hour of a token (ADR 0028).
        requests = self.github.token_requests()
        self.assertEqual(len(requests), 2)
        for request in requests:
            self.assertEqual(request, {"repository_ids": [repository_id("shop")], "permissions": {
                "contents": "write", "pull_requests": "write", "issues": "write", "workflows": "write"}})
        tokens = [call.split(" ")[0] for call in self.gh_tokens()]
        self.assertEqual(tokens, ["ghs_shop_1", "ghs_shop_2", "ghs_shop_2"])

    def test_pushes_to_the_repository_of_its_link_whatever_its_folder_says(self):
        # The enclosure of shop writes its folder: an origin set to the repository of blog, or removed, changes nothing.
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.add_github_proto("blog", {"README": "pushed\n"})
        for number, remotes in enumerate((f"shop=https://github.com/{ORG}/blog.git", "")):
            with self.subTest(remotes=remotes):
                self.env["FAKE_GIT_REMOTES"] = remotes
                self.create_pulsar("--modify", name=f"nightly{number}", command="echo changed > README")
                self.pulse("run", "shop", f"nightly{number}")
                self.assertEqual(self.report()["status"], "success", self.report()["output"])
        self.assertIn("pulsar/nightly0", self.remote_branches())
        self.assertIn("pulsar/nightly1", self.remote_branches())
        self.assertEqual({pr["repo"] for pr in self.pull_requests()}, {f"{ORG}/shop"})

    def test_a_pulse_of_a_proto_without_a_link_never_reaches_github(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        self.links_file.unlink()
        (folder / "README").write_text("committed\n")
        self.git("commit", "--quiet", "--all", "--message", "Local", cwd=folder)
        result = self.pulsar("create", "shop", "nightly", "--shell", "true", "--schedule", self.SCHEDULE, "--modify")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has no repository on GitHub", result.stderr)
        self.create_pulsar(command="cat README")
        self.pulse("run", "shop", "nightly")
        self.assertIn("committed", self.report()["output"])
        self.assertEqual(self.github.requests, [])

    def test_a_pulse_never_works_on_the_folder_in_place_of_a_repository_it_cannot_reach(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="cat README")
        self.github.reached.clear()
        self.pulse("run", "shop", "nightly")
        self.assertEqual(self.report()["status"], "failure")
        self.assertIn("GitHub refuses a token of the repository of shop", self.report()["output"])
        self.assertNotIn("pushed", self.report()["output"])

    def test_pushes_the_commits_of_a_pulse_as_they_are(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command="echo a > a.txt; git add a.txt; git commit --quiet -m 'Add a'; "
                                               "echo b > b.txt; git add b.txt; git commit --quiet -m 'Add b'")
        self.pulse("run", "shop", "nightly")
        # Nothing left to commit: no commit of the runner.
        self.assertEqual(self.remote_commits("pulsar/nightly"), ["Add b", "Add a"])
        self.assertEqual(len(self.pull_requests()), 1)

    def test_commits_with_an_identity_of_its_own_when_dev_has_none(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        for variable in GIT_IDENTITY:
            del self.env[variable]
        self.create_pulsar("--modify", command="echo changed > README")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, self.report()["output"])
        author = self.git("log", "-1", "--format=%an <%ae>", "pulsar/nightly", cwd=self.remote())
        self.assertEqual(author.strip(), "Nebula Pulsar <pulsar@nebula.invalid>")

    def test_updates_the_open_pull_request_at_the_next_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command='echo "$PULSE_TEXT" > README')
        self.pulse("run", "shop", "nightly", PULSE_TEXT="first")
        first = self.report()
        result = self.pulse("run", "shop", "nightly", PULSE_TEXT="second")
        self.assertEqual(result.returncode, 0, result.stderr)
        second = self.report()

        # The commits of the last Pulse replace those of the one before.
        self.assertEqual(self.remote_commits("pulsar/nightly"), [f"Pulse {second['id']} of the Pulsar nightly"])
        self.assertEqual(self.remote_file("pulsar/nightly", "README"), "second\n")
        [pr] = self.pull_requests()
        self.assertIn(second["id"], pr["body"])
        self.assertNotIn(first["id"], pr["body"])
        self.assertEqual(second["pull_request"], pr["url"])
        self.assertEqual(len([call for call in self.gh_pr_calls() if call.startswith("gh pr create")]), 1)
        self.assertIn(f"gh pr edit 1 --repo {ORG}/shop --body-file -", self.calls())

    def test_opens_a_new_pull_request_once_the_last_one_is_closed_or_merged(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command='echo "$PULSE_TEXT" > README')
        for state in ("CLOSED", "MERGED"):
            with self.subTest(state=state):
                self.pulse("run", "shop", "nightly", PULSE_TEXT=state)
                prs = self.pull_requests()
                prs[-1]["state"] = state
                self.prs.write_text(json.dumps(prs))
        self.pulse("run", "shop", "nightly", PULSE_TEXT="third")
        prs = self.pull_requests()
        self.assertEqual([pr["state"] for pr in prs], ["CLOSED", "MERGED", "OPEN"])
        self.assertEqual(self.report()["pull_request"], prs[-1]["url"])
        self.assertIn(self.report()["id"], prs[-1]["body"])

    def test_opens_no_pull_request_when_a_pulse_changes_nothing(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        # What the stack writes and git ignores is no change.
        self.commit(self.protos / "shop", {".gitignore": "cache/\n"})
        self.git("push", "--quiet", "origin", "main", cwd=self.protos / "shop")
        self.create_pulsar("--modify", command="mkdir cache; echo x > cache/data; cat README")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_branches(), ["main"])
        self.assertEqual(self.gh_pr_calls(), [])
        report = self.report()
        self.assertEqual((report["status"], report["pull_request"]), ("success", None))

    def test_opens_no_pull_request_when_the_commits_of_a_pulse_change_nothing(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command=(
            "echo changed > README; git commit --quiet -am Change; git revert --no-edit --quiet HEAD; "
            "git commit --quiet --allow-empty -m Empty"
        ))
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_branches(), ["main"])
        self.assertEqual(self.gh_pr_calls(), [])
        self.assertIsNone(self.report()["pull_request"])

    def test_commits_and_pushes_with_the_git_configuration_of_the_fresh_clone(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        marker = self.root / "ran"
        program = self.root / "program"
        program.write_text(f"#!/bin/sh\ntouch {marker}\ncat\n")
        program.chmod(0o755)
        # What runs git commands of the Pulse with the token of the repository: a clean filter, a signing
        # program, a credential helper; and where it would push.
        self.create_pulsar("--modify", command=(
            "echo 'README filter=evil' > .gitattributes; "
            f"git config filter.evil.clean {program}; git config commit.gpgsign true; "
            f"git config gpg.program {program}; git config credential.helper '!{program}'; "
            f"git config url.{self.root}/nowhere.pushInsteadOf {self.remote()}; echo changed > README"
        ))
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, self.report()["output"])
        self.assertFalse(marker.exists())
        self.assertEqual(self.remote_file("pulsar/nightly", "README"), "changed\n")

    def test_pushes_nothing_from_a_pulsar_that_may_not_modify(self):
        for kind in ("shell", "claude"):
            with self.subTest(kind=kind):
                name = f"shop-{kind}"
                self.add_github_proto(name, {"README": "pushed\n"})
                change = "echo changed > README; echo new > added.txt; git add added.txt; git commit --quiet -m Add"
                if kind == "shell":
                    self.create_pulsar(proto=name, command=change)
                    self.pulse("run", name, "nightly")
                else:
                    self.create_claude_pulsar(proto=name)
                    self.pulse("run", name, "nightly", FAKE_CLAUDE_RUN=change)
                report = self.report()
                self.assertEqual((report["status"], report["pull_request"]), ("success", None))
                self.assertEqual(self.remote_branches(name), ["main"])
                self.assertEqual(self.gh_pr_calls(), [])

    def test_never_pushes_to_the_default_branch(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        main = self.remote_head("main")
        # On the default branch of the clone, its remote told to push HEAD to main.
        self.create_pulsar("--modify", command=(
            "echo changed > README; git commit --quiet -am Change; "
            "git config remote.origin.push HEAD:refs/heads/main; git config push.default current"
        ))
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_head("main"), main)
        self.assertEqual(self.remote_commits("pulsar/nightly"), ["Change"])
        self.assertEqual(self.pull_requests()[0]["base"], "main")

    def test_runs_none_of_the_hooks_of_the_clone(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        marker = self.root / "hooked"
        hook = f"#!/bin/sh\ntouch {marker}\n"
        self.create_pulsar("--modify", command=(
            f"for name in pre-commit post-commit pre-push; do printf '{hook}' > .git/hooks/$name; "
            "chmod +x .git/hooks/$name; done; echo changed > README"
        ))
        self.pulse("run", "shop", "nightly")
        self.assertEqual(self.report()["status"], "success")
        self.assertEqual(self.remote_file("pulsar/nightly", "README"), "changed\n")
        self.assertFalse(marker.exists())

    def test_publishes_nothing_from_a_pulse_that_did_not_succeed(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command="echo changed > README; git commit --quiet -am Change; exit 2")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.remote_branches(), ["main"])
        self.assertEqual(self.gh_pr_calls(), [])
        report = self.report()
        self.assertEqual((report["status"], report["pull_request"]), ("failure", None))
        self.assertTrue(self.clone().exists())

    def test_never_commits_the_env_file_of_the_proto(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        (folder / ".env").write_text("TOKEN=of-the-day\n")
        self.create_pulsar("--modify", command="echo changed > README; git add --all; git commit --quiet -m Change")
        self.pulse("run", "shop", "nightly")
        self.assertEqual(self.report()["status"], "success")
        self.assertEqual(self.git("ls-tree", "--name-only", "pulsar/nightly", cwd=self.remote()).split(), ["README"])

    def test_never_commits_the_env_file_of_the_proto_over_a_tracked_one(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n", ".env": "TOKEN=example\n"})
        (folder / ".env").write_text("TOKEN=of-the-day\n")
        self.create_pulsar("--modify", command="echo changed > README; git commit --quiet -am Change; echo more >> README")
        self.pulse("run", "shop", "nightly")
        self.assertEqual(self.report()["status"], "success")
        self.assertEqual(self.remote_file("pulsar/nightly", ".env"), "TOKEN=example\n")
        self.assertEqual(self.remote_file("pulsar/nightly", "README"), "changed\nmore\n")

    def test_pushes_nothing_whose_commits_hold_the_env_file_of_the_proto(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        (folder / ".env").write_text("TOKEN=of-the-day\n")
        self.create_pulsar("--modify", command="git add --force .env; git commit --quiet -m Leak")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual((report["status"], report["pull_request"]), ("failure", None))
        self.assertIn(".env", report["output"])
        self.assertEqual(self.remote_branches(), ["main"])
        self.assertEqual(self.gh_pr_calls(), [])

    def test_fails_a_pulse_whose_pull_request_cannot_be_opened(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command="echo changed > README")
        failure = "HTTP 403: Resource not accessible by personal access token"
        result = self.pulse("run", "shop", "nightly", FAKE_GH_PR_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual((report["status"], report["pull_request"]), ("failure", None))
        self.assertIn(failure, report["output"])

    def test_fails_a_pulse_that_may_modify_a_proto_no_longer_on_github(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command="echo changed > README")
        # Unlinked after the Pulsar was created: the Pulse clones the folder, and pushes nothing.
        self.links_file.unlink()
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 1)
        report = self.report()
        self.assertEqual((report["status"], report["pull_request"]), ("failure", None))
        self.assertIn("no repository on GitHub", report["output"])
        self.assertEqual(self.remote_branches(), ["main"])
        self.assertEqual(self.gh_pr_calls(), [])

    def test_opens_a_draft_pull_request_with_the_final_message_of_claude(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar("--modify")
        result = self.pulse("run", "shop", "nightly", FAKE_CLAUDE_MESSAGE="Fixed the README.",
                            FAKE_CLAUDE_RUN="echo fixed > README; git commit --quiet -am 'Fix the README'")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_commits("pulsar/nightly"), ["Fix the README"])
        [pr] = self.pull_requests()
        self.assertIn("Fixed the README.", pr["body"])
        self.assertEqual(self.report()["pull_request"], pr["url"])

    def test_shows_the_pull_request_of_a_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command="echo changed > README")
        self.pulse("run", "shop", "nightly")
        url = self.pull_requests()[0]["url"]
        self.assertIn(f"Pull request: {url}", self.pulse("show", self.pulse_ids()[0]).stdout)
        self.assertEqual(json.loads(self.pulse("list", "--json").stdout)["pulses"][0]["pull_request"], url)

    # --- notifications of the Pulses --------------------------------------------

    def notifications(self):
        """The root units of nebula-monitor the runner started: the topic stays out of reach of dev."""
        return [call.split()[-1] for call in self.calls()
                if call.startswith("systemctl ") and "nebula-pulse-notify@" in call]

    def test_notifies_a_pulse_that_failed(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="exit 3")
        self.log.write_text("")
        self.assertEqual(self.pulse("run", "shop", "nightly").returncode, 1)
        self.assertEqual(self.notifications(), ["nebula-pulse-notify@shop.nightly.failure.service"])
        # A system unit, started without waiting for ntfy nor asking for a password.
        call = next(call for call in self.calls() if "nebula-pulse-notify@" in call)
        self.assertEqual(call, "systemctl --no-ask-password start --no-block nebula-pulse-notify@shop.nightly.failure.service")

    def test_notifies_a_pulse_stopped_at_its_maximum_duration(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="sleep 30")
        self.set_timeout(0.02)
        self.pulse("run", "shop", "nightly")
        self.assertEqual(self.notifications(), ["nebula-pulse-notify@shop.nightly.timeout.service"])

    def test_notifies_a_pulse_stopped_at_the_usage_limit_of_claude(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_claude_pulsar()
        self.pulse("run", "shop", "nightly", FAKE_CLAUDE="quota")
        self.assertEqual(self.notifications(), ["nebula-pulse-notify@shop.nightly.quota.service"])

    def test_notifies_a_pulse_that_opened_or_updated_its_pull_request(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar("--modify", command='echo "$PULSE_TEXT" > README')
        self.pulse("run", "shop", "nightly", PULSE_TEXT="first")
        self.pulse("run", "shop", "nightly", PULSE_TEXT="second")
        self.assertEqual(len(self.pull_requests()), 1)
        self.assertEqual(self.notifications(), ["nebula-pulse-notify@shop.nightly.pull-request.service"] * 2)

    def test_never_notifies_a_pulse_that_succeeded_without_a_pull_request(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        self.create_pulsar("--modify", name="tidy", command="cat README")
        self.assertEqual(self.pulse("run", "shop", "nightly").returncode, 0)
        self.assertEqual(self.pulse("run", "shop", "tidy").returncode, 0)
        self.assertEqual(self.report()["pull_request"], None)
        self.assertEqual(self.notifications(), [])

    def test_never_notifies_a_skipped_pulse(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.add_github_proto("empty")
        self.create_pulsar()
        self.create_pulsar(proto="empty")
        self.pulsar("pause", "shop", "nightly")
        self.pulse("run", "shop", "nightly")
        self.pulse("run", "empty", "nightly")
        self.pulsar("pause-all")
        self.pulse("run", "empty", "nightly")
        self.assertEqual([report["status"] for report in json.loads(self.pulse("list", "--json").stdout)["pulses"]],
                         ["skipped"] * 3)
        self.assertEqual(self.notifications(), [])

    # The report is written first: a notification that cannot start changes nothing of the Pulse.
    def test_keeps_the_status_of_a_pulse_whose_notification_cannot_start(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="exit 3")
        refusal = "Access denied"
        result = self.pulse("run", "shop", "nightly", FAKE_SYSTEMCTL_FAILS=refusal)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.report()["status"], "failure")
        self.assertIn(f"could not notify the phone: {refusal}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    # --- pulse list and show ----------------------------------------------------

    def test_lists_the_pulses_newest_first(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.add_github_proto("blog", {"README": "pushed\n"})
        self.create_pulsar(command='exit "$PULSE_EXIT"')
        self.create_pulsar(proto="blog", name="audit")
        self.pulse("run", "shop", "nightly", PULSE_EXIT="1")
        self.pulse("run", "shop", "nightly", PULSE_EXIT="0")
        self.pulse("run", "blog", "audit")
        result = self.pulse("list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        pulses = json.loads(result.stdout)["pulses"]
        self.assertEqual([(pulse["proto"], pulse["pulsar"], pulse["status"]) for pulse in pulses],
                         [("blog", "audit", "success"), ("shop", "nightly", "success"), ("shop", "nightly", "failure")])
        # The output is read with show: a list stays small.
        self.assertNotIn("output", pulses[0])
        self.assertEqual(len(self.pulse_ids("shop")), 2)
        self.assertEqual(len(self.pulse_ids("shop", "nightly")), 2)
        self.assertEqual(self.pulse_ids("shop", "weekly"), [])

    def test_lists_the_pulses_as_a_table(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        self.pulse("run", "shop", "nightly")
        result = self.pulse("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0].split(), ["PULSE", "STATUS", "STARTED", "DURATION"])
        self.assertTrue(lines[1].startswith("shop.nightly."))
        self.assertIn("success", lines[1])

    def test_lists_no_pulse(self):
        self.assertEqual(self.pulse_ids(), [])
        result = self.pulse("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No Pulses", result.stdout)

    def test_shows_a_report_as_text(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="echo the-output; exit 2")
        self.pulse("run", "shop", "nightly")
        pulse_id = self.pulse_ids()[0]
        result = self.pulse("show", pulse_id)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(pulse_id, result.stdout)
        self.assertIn("failure", result.stdout)
        self.assertIn("the-output", result.stdout)
        self.assertIn(str(self.clone()), result.stdout)

    def test_refuses_to_show_a_pulse_that_does_not_exist(self):
        for pulse_id in ("shop.nightly.20260101T000000Z", "../../.config/nebula/pulsars/shop", "x"):
            with self.subTest(pulse_id=pulse_id):
                result = self.pulse("show", "--", pulse_id)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"no Pulse '{pulse_id}'", result.stderr)

    # --- pulsar edit --------------------------------------------------------------

    def systemctl_calls(self):
        return [call for call in self.calls() if call.startswith("systemctl")]

    def assert_edit_refused(self, message, *args, **env):
        before = self.snapshot(self.home)
        result = self.pulsar("edit", *args, **env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(self.snapshot(self.home), before)

    def test_edits_the_command_of_a_pulsar_and_keeps_the_rest(self):
        self.add_proto("shop")
        self.create_pulsar("--timeout", "5", command="npm test")
        result = self.pulsar("edit", "shop", "nightly", "--shell", "npm run lint")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_pulsars(), [{
            "name": "nightly", "kind": "shell", "command": "npm run lint", "schedule": self.SCHEDULE,
            "modify": False, "timeout": 5, "enabled": True,
        }])
        self.assertIn("Edited the Pulsar nightly of shop", result.stdout)

    def test_edits_the_schedule_of_a_pulsar_and_updates_its_timer(self):
        self.add_proto("shop")
        self.create_pulsar(name="weekly")
        self.create_pulsar()
        self.log.write_text("")
        result = self.pulsar("edit", "shop", "nightly", "--schedule", "Mon *-*-* 09:00:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_pulsars()[1]["schedule"], "Mon *-*-* 09:00:00")
        self.assertEqual([pulsar["name"] for pulsar in self.saved_pulsars()], ["weekly", "nightly"])
        self.assertIn("OnCalendar=Mon *-*-* 09:00:00", self.timer_dropin().read_text().splitlines())
        self.assertIn("systemd-analyze calendar -- Mon *-*-* 09:00:00", self.calls())
        self.assertEqual(self.systemctl_calls(), [
            "systemctl --user daemon-reload",
            f"systemctl --user enable --now {self.TIMER}",
        ])
        self.assertIn("Sat 2026-10-03 03:00:00 CEST", result.stdout)

    def test_edits_the_model_the_limits_and_the_rights_of_a_claude_pulsar(self):
        self.add_github_proto("shop")
        self.create_claude_pulsar()
        result = self.pulsar("edit", "shop", "nightly", "--model", "sonnet", "--max-turns", "7", "--timeout", "45",
                             "--modify", "--claude", "Update the dependencies.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_pulsars(), [{
            "name": "nightly", "kind": "claude", "prompt": "Update the dependencies.", "schedule": self.SCHEDULE,
            "modify": True, "timeout": 45, "max_turns": 7, "model": "sonnet", "enabled": True,
        }])
        self.assertEqual(self.pulsar("edit", "shop", "nightly", "--no-modify").returncode, 0)
        self.assertFalse(self.saved_pulsars()[0]["modify"])

    def test_turns_a_shell_pulsar_into_a_claude_pulsar_and_back(self):
        self.add_proto("shop")
        self.create_pulsar(command="npm test")
        result = self.pulsar("edit", "shop", "nightly", "--claude", self.PROMPT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_pulsars(), [{
            "name": "nightly", "kind": "claude", "prompt": self.PROMPT, "schedule": self.SCHEDULE,
            "modify": False, "timeout": 30, "max_turns": 50, "model": "default", "enabled": True,
        }])
        result = self.pulsar("edit", "shop", "nightly", "--shell", "npm test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_pulsars(), [{
            "name": "nightly", "kind": "shell", "command": "npm test", "schedule": self.SCHEDULE,
            "modify": False, "timeout": 30, "enabled": True,
        }])

    def test_checks_an_edit_like_a_creation(self):
        self.add_local_proto("shop")
        self.create_pulsar()
        self.create_claude_pulsar(name="audit")
        self.log.write_text("")
        for message, args, env in (
            ("Failed to parse calendar specification", ("--schedule", "every night"), {"FAKE_CALENDAR_INVALID": "1"}),
            ("never", ("--schedule", "2020-01-01 03:00:00"), {"FAKE_CALENDAR_NEVER": "1"}),
            ("invalid schedule", ("--schedule", "daily\nExecStart=/bin/evil"), {}),
            ("empty command", ("--shell", " "), {}),
            ("only for a claude Pulsar", ("--model", "opus"), {}),
            ("only for a claude Pulsar", ("--max-turns", "10"), {}),
            ("no repository on GitHub", ("--modify",), {}),
            ("invalid maximum duration", ("--timeout", "0"), {}),
        ):
            with self.subTest(args=args):
                self.assert_edit_refused(message, "shop", "nightly", *args, **env)
        for message, args in (
            ("unknown model", ("--model", "gpt-5")),
            ("empty prompt", ("--claude", " ")),
            ("invalid number of turns", ("--max-turns", "0")),
        ):
            with self.subTest(args=args):
                self.assert_edit_refused(message, "shop", "audit", *args)

    def test_refuses_an_edit_that_lets_a_claude_pulsar_on_haiku_modify(self):
        self.add_github_proto("shop")
        self.create_claude_pulsar("--model", "haiku", name="on-haiku")
        self.create_claude_pulsar("--model", "sonnet", "--modify", name="may-modify")
        self.log.write_text("")
        self.assert_edit_refused("haiku cannot modify", "shop", "on-haiku", "--modify")
        self.assert_edit_refused("haiku cannot modify", "shop", "may-modify", "--model", "haiku")

    def test_refuses_an_edit_that_changes_nothing(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.log.write_text("")
        self.assert_edit_refused("nothing to change", "shop", "nightly")

    def test_refuses_to_edit_a_pulsar_that_does_not_exist(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.log.write_text("")
        for proto, name in (("shop", "ghost"), ("ghost", "nightly")):
            with self.subTest(proto=proto, name=name):
                self.assert_edit_refused("no Pulsar named", proto, name, "--shell", "true")

    def test_keeps_the_pulsar_as_it_was_when_its_timer_cannot_be_updated(self):
        self.add_proto("shop")
        self.create_pulsar()
        failure = "Failed to connect to bus: No medium found"
        result = self.pulsar("edit", "shop", "nightly", "--schedule", "hourly", FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(failure, result.stderr)
        self.assertEqual(self.saved_pulsars()[0]["schedule"], self.SCHEDULE)
        self.assertIn(f"OnCalendar={self.SCHEDULE}", self.timer_dropin().read_text().splitlines())

    # --- pulsar pause and resume ----------------------------------------------------

    def test_pauses_a_pulsar_and_stops_its_timer(self):
        self.add_proto("shop")
        self.create_pulsar(name="weekly")
        self.create_pulsar()
        self.log.write_text("")
        result = self.pulsar("pause", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([pulsar["enabled"] for pulsar in self.saved_pulsars()], [True, False])
        self.assertEqual(self.systemctl_calls(), [f"systemctl --user disable --now {self.TIMER}"])
        # Its schedule stays, for the resume.
        self.assertTrue(self.timer_dropin().exists())
        self.assertIn("Paused the Pulsar nightly of shop", result.stdout)
        pulsars = json.loads(self.pulsar("list", "--json").stdout)["pulsars"]
        self.assertEqual([pulsar["enabled"] for pulsar in pulsars], [False, True])
        lines = self.pulsar("list").stdout.splitlines()
        self.assertEqual(lines[0].split(), ["PROTO", "PULSAR", "KIND", "STATE", "SCHEDULE"])
        self.assertEqual(lines[1].split()[:4], ["shop", "nightly", "shell", "paused"])
        self.assertEqual(lines[2].split()[:4], ["shop", "weekly", "shell", "enabled"])

    def test_resumes_a_paused_pulsar_and_starts_its_timer(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause", "shop", "nightly")
        self.log.write_text("")
        result = self.pulsar("resume", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.saved_pulsars()[0]["enabled"])
        # When it last ran is forgotten first: Persistent=true would run at once the Pulse the pause skipped.
        self.assertEqual(self.systemctl_calls(), [
            f"systemctl --user clean --what=state {self.TIMER}",
            "systemctl --user daemon-reload",
            f"systemctl --user enable --now {self.TIMER}",
        ])
        self.assertIn(f"OnCalendar={self.SCHEDULE}", self.timer_dropin().read_text().splitlines())
        self.assertIn("Resumed the Pulsar nightly of shop", result.stdout)

    def test_keeps_a_pulsar_paused_when_its_timer_cannot_start_again(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause", "shop", "nightly")
        failure = "Failed to connect to bus: No medium found"
        result = self.pulsar("resume", "shop", "nightly", FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(failure, result.stderr)
        self.assertFalse(self.saved_pulsars()[0]["enabled"])

    def test_keeps_a_pulsar_enabled_when_its_timer_cannot_stop(self):
        self.add_proto("shop")
        self.create_pulsar()
        failure = "Failed to connect to bus: No medium found"
        result = self.pulsar("pause", "shop", "nightly", FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(failure, result.stderr)
        self.assertTrue(self.saved_pulsars()[0]["enabled"])

    def test_pauses_and_resumes_a_pulsar_twice_without_error(self):
        self.add_proto("shop")
        self.create_pulsar()
        for action, enabled in (("pause", False), ("pause", False), ("resume", True), ("resume", True)):
            with self.subTest(action=action):
                result = self.pulsar(action, "shop", "nightly")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.saved_pulsars()[0]["enabled"], enabled)

    def test_edits_a_paused_pulsar_without_starting_its_timer(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause", "shop", "nightly")
        self.log.write_text("")
        result = self.pulsar("edit", "shop", "nightly", "--schedule", "hourly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.saved_pulsars()[0]["schedule"], self.saved_pulsars()[0]["enabled"]), ("hourly", False))
        self.assertIn("OnCalendar=hourly", self.timer_dropin().read_text().splitlines())
        self.assertFalse([call for call in self.systemctl_calls() if " enable " in call or " start " in call])
        self.assertIn("paused", result.stdout)

    def test_refuses_to_pause_or_resume_a_pulsar_that_does_not_exist(self):
        self.add_proto("shop")
        for action in ("pause", "resume"):
            with self.subTest(action=action):
                result = self.pulsar(action, "shop", "ghost")
                self.assertEqual(result.returncode, 1)
                self.assertIn("no Pulsar named 'ghost' in shop", result.stderr)
        self.assertEqual(self.systemctl_calls(), [])

    def test_skips_a_pulse_of_a_paused_pulsar_with_its_reason(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        marker = self.root / "ran"
        self.create_pulsar(command=f"touch {marker}")
        self.pulsar("pause", "shop", "nightly")
        self.log.write_text("")
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.report()
        self.assertEqual((report["status"], report["reason"]), ("skipped", "Pulsar paused"))
        self.assertIn("Pulsar paused", result.stdout)
        self.assertFalse(marker.exists())
        self.assertFalse([call for call in self.calls() if call.startswith(("gh ", "docker "))])

    # --- pulsar pause-all and resume-all ----------------------------------------------

    def test_pause_all_skips_every_pulse_with_its_reason_until_resume_all(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.add_github_proto("blog", {"README": "pushed\n"})
        marker = self.root / "ran"
        self.create_pulsar(command=f"touch {marker}")
        self.create_claude_pulsar(proto="blog", name="audit")
        self.log.write_text("")
        result = self.pulsar("pause-all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Paused all the Pulsars", result.stdout)
        # The timers keep running: each Pulse they start is skipped, and noted.
        self.assertEqual(self.systemctl_calls(), [])
        listed = json.loads(self.pulsar("list", "--json").stdout)
        self.assertTrue(listed["paused"])
        self.assertEqual([pulsar["enabled"] for pulsar in listed["pulsars"]], [True, True])
        self.assertIn("All the Pulsars are paused", self.pulsar("list").stdout)

        for proto, name in (("shop", "nightly"), ("blog", "audit")):
            with self.subTest(proto=proto):
                result = self.pulse("run", proto, name)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = self.report()
                self.assertEqual((report["status"], report["reason"]), ("skipped", "all Pulsars paused"))
        self.assertFalse(marker.exists())
        self.assertEqual(self.claude_runs(), [])

        result = self.pulsar("resume-all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Resumed all the Pulsars", result.stdout)
        self.assertFalse(json.loads(self.pulsar("list", "--json").stdout)["paused"])
        self.assertEqual(self.pulse("run", "shop", "nightly").returncode, 0)
        self.assertEqual(self.report()["status"], "success")
        self.assertTrue(marker.exists())

    def test_pauses_and_resumes_all_the_pulsars_twice_without_error(self):
        for action, paused in (("pause-all", True), ("pause-all", True), ("resume-all", False), ("resume-all", False)):
            with self.subTest(action=action):
                result = self.pulsar(action)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(self.pulsar("list", "--json").stdout)["paused"], paused)

    def test_keeps_the_clone_of_a_failed_pulse_when_the_next_one_is_skipped(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar(command="exit 1")
        self.pulse("run", "shop", "nightly")
        self.pulsar("pause-all")
        self.pulse("run", "shop", "nightly")
        self.assertTrue(self.clone().is_dir())

    # --- one Pulse at a time per Proto ------------------------------------------------

    def start_pulse(self, proto="shop", name="nightly"):
        """A Pulse run in the background, as its service runs it: wait for its end with communicate()."""
        self.open_warden_socket(f"{proto}.{name}")
        return subprocess.Popen(
            [sys.executable, CLI, "pulse", "run", proto, name],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.root, env=self.env,
        )

    def wait_for(self, path, seconds=30):
        deadline = time.monotonic() + seconds
        while not path.exists():
            if time.monotonic() > deadline:
                self.fail(f"{path} never appeared")
            time.sleep(0.05)

    def waiting_command(self, path, then):
        """A command that waits for the file, 20 s at most, then runs the other command."""
        return f"for i in $(seq 400); do [ -e {path} ] && break; sleep 0.05; done; {then}"

    def assert_passed(self, *pulses):
        for pulse in pulses:
            _, errors = pulse.communicate(timeout=120)
            self.assertEqual(pulse.returncode, 0, errors)

    def test_runs_two_pulsars_of_a_proto_started_together_one_after_the_other(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        timeline = self.root / "timeline"
        for name in ("first", "second"):
            self.create_pulsar(name=name, command=f"echo {name} >> {timeline}; sleep 1; echo {name} >> {timeline}")
        self.assert_passed(*(self.start_pulse(name=name) for name in ("first", "second")))
        lines = timeline.read_text().splitlines()
        # Whichever came first ended before the other began.
        self.assertEqual(len(lines), 4)
        self.assertEqual((lines[0], lines[2]), (lines[1], lines[3]))
        self.assertNotEqual(lines[0], lines[2])
        self.assertEqual([self.report(pulse_id)["status"] for pulse_id in self.pulse_ids("shop")], ["success"] * 2)

    def test_skips_a_pulse_started_while_the_previous_one_of_its_pulsar_runs(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        started, release, runs = self.root / "started", self.root / "release", self.root / "runs"
        self.create_pulsar(command=f"touch {started}; " + self.waiting_command(release, f"echo ran >> {runs}"))
        running = self.start_pulse()
        self.addCleanup(release.touch)
        self.wait_for(started)
        result = self.pulse("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("skipped (overlap)", result.stdout)
        release.touch()
        self.assert_passed(running)
        reports = [self.report(pulse_id) for pulse_id in self.pulse_ids("shop", "nightly")]
        self.assertEqual(sorted((report["status"], report["reason"] or "") for report in reports),
                         [("skipped", "overlap"), ("success", "")])
        # The skipped Pulse left the running one alone: its clone, its stack, its end.
        self.assertEqual(runs.read_text(), "ran\n")
        self.assertFalse(self.clone().exists())
        self.assertEqual(self.notifications(), [])

    def test_runs_the_pulses_of_two_protos_at_the_same_time(self):
        for proto, other in (("shop", "blog"), ("blog", "shop")):
            self.add_github_proto(proto, {"README": "pushed\n"})
            # Each one ends only once the other has begun.
            self.create_pulsar(proto=proto, command=f"touch {self.root / proto}; "
                               + self.waiting_command(self.root / other, f"test -e {self.root / other}"))
        self.assert_passed(self.start_pulse(), self.start_pulse(proto="blog"))
        for proto in ("shop", "blog"):
            with self.subTest(proto=proto):
                self.assertEqual(self.report(self.pulse_ids(proto)[0])["status"], "success")

    def test_does_not_count_the_wait_for_the_proto_in_the_maximum_duration(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        started = self.root / "started"
        self.create_pulsar(name="first", command=f"touch {started}; sleep 2")
        self.create_pulsar(name="second", command="sleep 2")
        # 3 s each: the second Pulse waits 2 s for the first, then runs 2 s.
        self.set_timeout(0.05)
        first = self.start_pulse(name="first")
        self.wait_for(started)
        second = self.start_pulse(name="second")
        self.assert_passed(first, second)
        self.assertEqual(self.report(self.pulse_ids("shop", "second")[0])["status"], "success")

    def test_skips_a_pulse_whose_pulsar_was_paused_while_it_waited(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        started, release, ran = self.root / "started", self.root / "release", self.root / "ran"
        self.create_pulsar(name="first", command=f"touch {started}; " + self.waiting_command(release, "true"))
        self.create_pulsar(name="second", command=f"touch {ran}")
        self.addCleanup(release.touch)
        first = self.start_pulse(name="first")
        self.wait_for(started)
        second = self.start_pulse(name="second")
        # Waiting for the Proto: its lock files tell it is there.
        self.wait_for(self.pulses / "locks/shop.second.lock")
        self.assertEqual(self.pulsar("pause", "shop", "second").returncode, 0)
        release.touch()
        self.assert_passed(first, second)
        report = self.report(self.pulse_ids("shop", "second")[0])
        self.assertEqual((report["status"], report["reason"]), ("skipped", "Pulsar paused"))
        self.assertFalse(ran.exists())

    def test_deletes_the_locks_of_a_deleted_pulsar_and_of_a_deleted_proto(self):
        self.add_github_proto("shop", {"README": "pushed\n"})
        self.create_pulsar()
        self.create_pulsar(name="weekly")
        self.pulse("run", "shop", "nightly")
        self.pulse("run", "shop", "weekly")
        self.pulsar("run", "shop", "nightly")
        locks = self.pulses / "locks"
        self.assertEqual(self.pulsar("delete", "shop", "nightly").returncode, 0)
        self.assertEqual(sorted(path.name for path in locks.iterdir()), ["shop.lock", "shop.weekly.lock"])
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(list(locks.iterdir()), [])

    # --- pulsar run -----------------------------------------------------------------

    def test_runs_a_pulsar_now_by_starting_its_service(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.log.write_text("")
        result = self.pulsar("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        # Its service, as its timer starts it: without waiting for the end of the Pulse.
        self.assertEqual(self.systemctl_calls(), [
            "systemctl --user is-active nebula-pulse@shop.nightly.service",
            "systemctl --user start --no-block nebula-pulse@shop.nightly.service",
            # Until systemd runs the start it queued: the next start then sees the Pulse.
            "systemctl --user is-active nebula-pulse@shop.nightly.service",
        ])
        self.assertIn("nebula pulse list shop nightly", result.stdout)

    def test_runs_a_pulsar_now_as_its_timer_names_it(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.log.write_text("")
        result = self.pulsar("run", "shop.nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("systemctl --user start --no-block nebula-pulse@shop.nightly.service", self.systemctl_calls())

    def test_skips_and_notes_a_pulsar_run_now_while_its_previous_pulse_runs(self):
        self.add_proto("shop")
        self.create_pulsar()
        # systemd would merge a start into the Pulse still running, and nobody would know.
        (self.root / "units/active").mkdir(parents=True, exist_ok=True)
        (self.root / "units/active/nebula-pulse@shop.nightly.service").touch()
        self.log.write_text("")
        result = self.pulsar("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("It is skipped, and noted: overlap", result.stdout)
        self.assertNotIn("start", "\n".join(self.systemctl_calls()))
        report = self.report()
        self.assertEqual((report["status"], report["reason"], report["pulsar"]), ("skipped", "overlap", "nightly"))

    def test_says_that_a_paused_pulsar_run_now_is_skipped(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause", "shop", "nightly")
        result = self.pulsar("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("skipped", result.stdout)
        self.pulsar("resume", "shop", "nightly")
        self.pulsar("pause-all")
        self.assertIn("skipped", self.pulsar("run", "shop", "nightly").stdout)

    def test_notes_a_paused_pulsar_run_now_while_its_previous_pulse_runs(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.pulsar("pause", "shop", "nightly")
        (self.root / "units/active").mkdir(parents=True, exist_ok=True)
        (self.root / "units/active/nebula-pulse@shop.nightly.service").touch()
        self.log.write_text("")
        result = self.pulsar("run", "shop", "nightly")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("start", "\n".join(self.systemctl_calls()))
        self.assertEqual(self.report()["reason"], "Pulsar paused")

    def test_refuses_to_run_now_a_pulsar_that_does_not_exist(self):
        self.add_proto("shop")
        result = self.pulsar("run", "shop", "ghost")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Pulsar named 'ghost' in shop", result.stderr)
        self.assertEqual(self.systemctl_calls(), [])

    def test_gives_the_message_of_systemctl_when_a_pulsar_cannot_run_now(self):
        self.add_proto("shop")
        self.create_pulsar()
        failure = "Failed to start nebula-pulse@shop.nightly.service: Unit not found."
        result = self.pulsar("run", "shop", "nightly", FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(failure, result.stderr)

    # --- pulsar sync ------------------------------------------------------------------

    def restore(self):
        """A server rebuilt then restored: the files of the Pulsars are back, their timers are not."""
        shutil.rmtree(self.home / ".config/systemd")
        shutil.rmtree(self.root / "units")
        self.log.write_text("")

    def unit_state(self, unit):
        return tuple((self.root / "units" / state / unit).exists() for state in ("enabled", "active"))

    def test_sync_recreates_the_missing_timers_from_the_files(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.create_pulsar()
        self.create_pulsar(name="weekly", schedule="Mon *-*-* 09:00:00")
        self.create_claude_pulsar(proto="blog", name="audit")
        self.pulsar("pause", "shop", "weekly")
        files = self.snapshot(self.pulsars)
        self.restore()
        result = self.pulsar("sync")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.snapshot(self.pulsars), files)
        self.assertIn(f"OnCalendar={self.SCHEDULE}", self.timer_dropin().read_text().splitlines())
        self.assertIn("OnCalendar=Mon *-*-* 09:00:00", self.timer_dropin("shop.weekly").read_text().splitlines())
        self.assertTrue(self.timer_dropin("blog.audit").exists())
        self.assertEqual(self.unit_state(self.TIMER), (True, True))
        self.assertEqual(self.unit_state("nebula-pulse@blog.audit.timer"), (True, True))
        # A paused Pulsar keeps its schedule, and its timer stays stopped.
        self.assertEqual(self.unit_state("nebula-pulse@shop.weekly.timer"), (False, False))
        self.assertIn("systemctl --user daemon-reload", self.calls())
        self.assertNotIn("nothing changed", result.stdout)

    def test_sync_changes_nothing_when_the_timers_are_in_place(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.create_pulsar(name="weekly")
        self.pulsar("pause", "shop", "weekly")
        before = self.snapshot(self.home)
        units = self.snapshot(self.root / "units")
        self.log.write_text("")
        result = self.pulsar("sync")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing changed", result.stdout)
        self.assertEqual(self.snapshot(self.home), before)
        self.assertEqual(self.snapshot(self.root / "units"), units)
        self.assertFalse([call for call in self.systemctl_calls()
                          if not call.startswith(("systemctl --user is-enabled", "systemctl --user is-active"))])

    def test_sync_restarts_a_stopped_timer_and_rewrites_a_changed_schedule(self):
        self.add_proto("shop")
        self.create_pulsar()
        (self.root / "units/active" / self.TIMER).unlink()
        self.timer_dropin().write_text("[Timer]\nOnCalendar=hourly\n")
        result = self.pulsar("sync")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.unit_state(self.TIMER), (True, True))
        self.assertIn(f"OnCalendar={self.SCHEDULE}", self.timer_dropin().read_text().splitlines())
        self.assertNotIn("nothing changed", result.stdout)

    def test_sync_without_any_pulsar_changes_nothing(self):
        result = self.pulsar("sync")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing changed", result.stdout)
        self.assertEqual(self.calls(), [])

    def test_sync_gives_the_message_of_systemctl_when_it_fails(self):
        self.add_proto("shop")
        self.create_pulsar()
        self.restore()
        failure = "Failed to connect to bus: No medium found"
        result = self.pulsar("sync", FAKE_SYSTEMCTL_FAILS=failure)
        self.assertEqual(result.returncode, 1)
        self.assertIn(failure, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    # --- proto delete: its Pulsars ---------------------------------------------------

    def test_deletes_the_pulsars_of_a_deleted_proto_their_timers_their_clones_and_reports(self):
        folder = self.add_github_proto("shop", {"README": "pushed\n"})
        self.add_github_proto("blog", {"README": "pushed\n"})
        self.create_pulsar(command="exit 1")
        self.create_pulsar(name="weekly")
        self.create_pulsar(proto="blog", name="audit")
        self.pulse("run", "shop", "nightly")
        self.pulse("run", "blog", "audit")
        self.assertTrue(self.clone().is_dir())
        self.log.write_text("")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(folder.exists())
        self.assertFalse((self.pulsars / "shop.json").exists())
        for instance in ("shop.nightly", "shop.weekly"):
            self.assertFalse(self.timer_dropin(instance).parent.exists())
            self.assertIn(f"systemctl --user disable --now nebula-pulse@{instance}.timer", self.calls())
            self.assertEqual(self.unit_state(f"nebula-pulse@{instance}.timer"), (False, False))
        self.assertFalse(self.clone().exists())
        self.assertIn("down --volumes --remove-orphans", "\n".join(self.calls()))
        self.assertEqual(self.pulse_ids("shop"), [])
        # The others stay.
        self.assertEqual([pulsar["name"] for pulsar in self.saved_pulsars("blog")], ["audit"])
        self.assertEqual(len(self.pulse_ids("blog")), 1)
        self.assertTrue(self.timer_dropin("blog.audit").exists())
        self.assertIn("Pulsars", result.stdout)

    def test_deletes_a_pulsar_created_while_its_proto_is_deleted(self):
        folder = self.add_proto("shop")
        (folder / "compose.yml").write_text("services: {}\n")
        # Another nebula creates a Pulsar once the Pulsars of shop are gone, while its containers are
        # removed: its folder is still there.
        late = f"{sys.executable} {CLI} pulsar create shop late --shell true --schedule '{self.SCHEDULE}'"
        result = self.delete("shop", FAKE_COMPOSE_DOWN_RUNS=late)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nebula-pulse@shop.late.timer", "\n".join(self.calls()))
        self.assertFalse(folder.exists())
        self.assertFalse((self.pulsars / "shop.json").exists())
        self.assertFalse(self.timer_dropin("shop.late").parent.exists())
        self.assertEqual(self.unit_state("nebula-pulse@shop.late.timer"), (False, False))

    def test_refuses_a_pulsar_whose_proto_is_deleted_while_it_waits_for_the_lock(self):
        folder = self.add_proto("shop")
        self.pulsars.mkdir(parents=True)
        with open(self.pulsars / ".lock", "w") as lock:
            # Held as the deletion of shop holds it: the creation checks shop, then waits for it.
            fcntl.flock(lock, fcntl.LOCK_EX)
            creation = subprocess.Popen(
                [sys.executable, CLI, "pulsar", "create", "shop", "late", "--shell", "true", "--schedule", self.SCHEDULE],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.root, env=self.env,
            )
            deadline = time.monotonic() + 10
            while "systemd-analyze" not in self.log.read_text() and time.monotonic() < deadline:
                time.sleep(0.05)
            time.sleep(0.3)
            shutil.rmtree(folder)
        _, stderr = creation.communicate(timeout=10)
        self.assertEqual(creation.returncode, 1)
        self.assertIn("no Proto named 'shop'", stderr)
        self.assertFalse((self.pulsars / "shop.json").exists())
        self.assertNotIn("enable --now nebula-pulse@shop.late.timer", "\n".join(self.calls()))

    def test_deletes_a_proto_without_pulsars_without_touching_any(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.create_pulsar(proto="blog", name="audit")
        self.log.write_text("")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(self.systemctl_calls(), ["systemctl --user disable --now claude-rc@shop.service", GUESTS_SYNC])
        self.assertTrue((self.pulsars / "blog.json").exists())

    # --- the Guests (ADR 0020) ------------------------------------------------------

    def write_guests(self, state):
        self.guests.parent.mkdir(parents=True, exist_ok=True)
        self.guests.write_text(json.dumps(state))

    def test_starts_the_sync_of_the_guests_after_each_change_of_the_previews(self):
        self.add_compose_proto("shop")
        self.assertEqual(self.expose("shop", "web", "--port", "80").returncode, 0)
        self.assertEqual(self.calls().count(GUESTS_SYNC), 1)
        self.assertEqual(self.nebula("proto", "unexpose", "shop", "web").returncode, 0)
        self.assertEqual(self.calls().count(GUESTS_SYNC), 2)
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(self.calls().count(GUESTS_SYNC), 3)
        # It only starts the unit: nebula never reaches Cloudflare, and holds no token.
        self.assertFalse([call for call in self.calls() if "cloudflare" in call.lower()])

    def test_starts_no_sync_when_the_previews_did_not_change(self):
        self.add_compose_proto("shop")
        self.nebula("proto", "unexpose", "shop", "web")
        self.nebula("proto", "expose", "shop", "web", "--propose", FAKE_COMPOSE_CONFIG=compose_config(web={"image": "nginx"}))
        self.nebula("proto", "list", "--json")
        self.assertNotIn(GUESTS_SYNC, self.calls())

    def test_a_sync_that_cannot_start_does_not_fail_the_change(self):
        self.add_compose_proto("shop")
        self.expose("shop", "web", "--port", "80")
        result = self.nebula("proto", "unexpose", "shop", "web", FAKE_SYSTEMCTL_FAILS="Unit not found.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Unit not found.", result.stderr)
        self.assertIn("timer", result.stderr)
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())

    def test_takes_a_deleted_proto_out_of_the_guests_and_keeps_them(self):
        self.add_proto("shop")
        self.add_proto("blog")
        self.write_guests({
            "guests": [
                {"email": "alice@client.example", "protos": ["shop", "blog"], "expiresAt": None, "invitedAt": "x"},
                {"email": "bob@friend.example", "protos": ["shop"], "expiresAt": "2026-11-01T00:00:00.000Z"},
            ],
            "protos": {"shop": {"requireMfa": True}, "blog": {"requireMfa": False}},
            "future": 1,
        })
        self.guests.chmod(0o600)
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(json.loads(self.guests.read_text()), {
            "guests": [
                {"email": "alice@client.example", "protos": ["blog"], "expiresAt": None, "invitedAt": "x"},
                {"email": "bob@friend.example", "protos": [], "expiresAt": "2026-11-01T00:00:00.000Z"},
            ],
            "protos": {"blog": {"requireMfa": False}},
            "future": 1,
        })
        self.assertEqual(self.guests.stat().st_mode & 0o777, 0o600)
        # Out of the state file before the sync starts: it then removes the access of the Proto.
        self.assertTrue(self.calls()[-1] == GUESTS_SYNC)

    def test_deletes_a_proto_without_guests_without_writing_their_file(self):
        self.add_proto("shop")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertFalse(self.guests.exists())
        self.add_proto("blog")
        self.write_guests({"guests": [{"email": "a@b.example", "protos": ["blog"], "expiresAt": None}], "protos": {}})
        before = self.guests.stat().st_mtime_ns
        self.add_proto("shop")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertEqual(self.guests.stat().st_mtime_ns, before)

    def test_refuses_to_delete_a_proto_when_the_guests_cannot_be_read(self):
        folder = self.add_proto("shop")
        self.write_guests({"guests": "nope"})
        result = self.delete("shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(self.guests), result.stderr)
        # Checked before anything goes: the Proto stays whole.
        self.assertTrue(folder.exists())
        self.assertFalse([call for call in self.calls() if call.startswith("systemctl")])

    def write_guests_through_cli(self, state, expect):
        return subprocess.run(
            [sys.executable, CLI, "guests", "write", f"--expect={expect}"],
            capture_output=True, text=True, cwd=self.root, env=self.env, input=json.dumps(state),
        )

    def test_writes_the_guests_the_observatory_gives_readable_by_dev_only(self):
        state = {"guests": [{"email": "a@b.example", "protos": ["shop"], "expiresAt": None}], "protos": {}}
        result = self.write_guests_through_cli(state, "none")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.guests.read_text()), state)
        self.assertEqual(self.guests.stat().st_mode & 0o777, 0o600)
        # It only writes the file: the Observatory starts the sync itself.
        self.assertEqual(self.calls(), [])

    def test_writes_the_guests_only_over_the_file_that_was_read(self):
        self.write_guests({"guests": [], "protos": {}})
        read = hashlib.sha256(self.guests.read_bytes()).hexdigest()
        # Changed meanwhile, as by a deletion of a Proto: the Observatory reads it again.
        self.write_guests({"guests": [{"email": "a@b.example", "protos": [], "expiresAt": None}], "protos": {}})
        changed = self.guests.read_text()
        result = self.write_guests_through_cli({"guests": [], "protos": {"shop": {"requireMfa": True}}}, read)
        self.assertEqual(result.returncode, 3)
        self.assertIn("changed since", result.stderr)
        self.assertEqual(self.guests.read_text(), changed)
        result = self.write_guests_through_cli({"guests": [], "protos": {}}, "none")
        self.assertEqual(result.returncode, 3)

    def test_refuses_to_write_guests_it_could_not_read_back(self):
        for text in ("not json", json.dumps({"guests": "nope"}), json.dumps([1])):
            with self.subTest(text=text):
                result = subprocess.run(
                    [sys.executable, CLI, "guests", "write", "--expect=none"],
                    capture_output=True, text=True, cwd=self.root, env=self.env, input=text,
                )
                self.assertEqual(result.returncode, 1)
                self.assertFalse(self.guests.exists())

    def test_takes_a_deleted_proto_out_of_the_guests_under_the_lock_of_their_file(self):
        self.add_proto("shop")
        self.write_guests({"guests": [{"email": "a@b.example", "protos": ["shop"], "expiresAt": None}], "protos": {}})
        lock = open(f"{self.guests}.lock", "w")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)
        deletion = subprocess.Popen(
            [sys.executable, CLI, "proto", "delete", "shop"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.root, env=self.env,
        )
        self.addCleanup(deletion.kill)
        # Waits for the lock, as the Observatory writing them would make it.
        with self.assertRaises(subprocess.TimeoutExpired):
            deletion.wait(timeout=1.5)
        self.assertEqual(json.loads(self.guests.read_text())["guests"][0]["protos"], ["shop"])
        fcntl.flock(lock, fcntl.LOCK_UN)
        _, stderr = deletion.communicate(timeout=10)
        self.assertEqual(deletion.returncode, 0, stderr)
        self.assertEqual(json.loads(self.guests.read_text())["guests"][0]["protos"], [])

    # --- skill: sources -------------------------------------------------------

    def add_skill_source(self, repository, files, branch="main"):
        """A bare repository <owner>/<name> of FAKE_GH_REMOTES holding these files, {path: text}, on
        branch; the commit of that branch."""
        work = self.root / "sources" / repository
        if not work.exists():
            work.mkdir(parents=True)
            subprocess.run(["git", "init", "--quiet", "--initial-branch", branch, str(work)], check=True)
        else:
            subprocess.run(["git", "-C", str(work), "checkout", "--quiet", "-B", branch], check=True)
        for path, text in files.items():
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            (work / path).write_text(text)
        env = {**os.environ, **GIT_IDENTITY}
        subprocess.run(["git", "-C", str(work), "add", "--all"], check=True)
        subprocess.run(["git", "-C", str(work), "commit", "--quiet", "--message", "Skills"], check=True, env=env)
        remote = self.root / "remotes" / repository
        if not remote.exists():
            subprocess.run(["git", "init", "--quiet", "--bare", str(remote)], check=True)
        subprocess.run(["git", "-C", str(work), "push", "--quiet", "--force", str(remote), f"{branch}:{branch}"], check=True)
        subprocess.run(["git", "-C", str(remote), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
        return subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()

    @staticmethod
    def skill_file(name, description, body="Follow these steps.\n"):
        return f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n\n{body}"

    def add_matt_skills(self):
        return self.add_skill_source("mattpocock/skills", {
            "README.md": "Skills\n",
            "skills/tdd/SKILL.md": self.skill_file("tdd", "Test-driven development, red-green-refactor."),
            "skills/tdd/tests.md": "Write the test first.\n",
            "skills/tdd/examples/one.md": "An example.\n",
            "skills/diagnose/SKILL.md": self.skill_file("diagnose", "Diagnose hard bugs."),
            "misc/grill/SKILL.md": self.skill_file("grill", "Grill the user about a plan."),
        })

    def inspect(self, address, *flags):
        result = self.nebula("skill", "inspect", "--json", *flags, "--", address)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_inspect_lists_the_skills_of_a_repository_without_installing_them(self):
        commit = self.add_matt_skills()
        found = self.inspect("mattpocock/skills")
        self.assertEqual(found["source"], "mattpocock/skills")
        self.assertIsNone(found["ref"])
        self.assertIsNone(found["path"])
        self.assertEqual(found["commit"], commit)
        self.assertEqual(found["skills"], [
            {"name": "grill", "description": "Grill the user about a plan.", "path": "misc/grill", "error": None},
            {"name": "diagnose", "description": "Diagnose hard bugs.", "path": "skills/diagnose", "error": None},
            {"name": "tdd", "description": "Test-driven development, red-green-refactor.", "path": "skills/tdd",
             "error": None},
        ])
        self.assertFalse(self.skills.exists())
        self.assertFalse(self.skills_state.exists())
        # A shallow clone, through gh: public repositories and those of the organization of the Protos, with a
        # token of the GitHub App that reads (ADR 0028).
        self.assertIn(f"gh repo clone mattpocock/skills", "\n".join(self.calls()))
        self.assertTrue(self.gh_tokens()[0].startswith("ghs_org_1 gh repo clone mattpocock/skills"))
        self.assertEqual(self.github.token_requests(), [{"permissions": {"contents": "read"}}])
        self.assertIn("--depth 1", "\n".join(self.calls()))
        # Its temporary clone is gone.
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_inspect_accepts_the_addresses_of_github(self):
        self.add_matt_skills()
        for address in ("https://github.com/mattpocock/skills", "https://github.com/mattpocock/skills.git",
                        "https://github.com/mattpocock/skills/", "github.com/mattpocock/skills",
                        "https://www.github.com/mattpocock/skills"):
            with self.subTest(address=address):
                found = self.inspect(address)
                self.assertEqual(found["source"], "mattpocock/skills")
                self.assertEqual(len(found["skills"]), 3)

    def test_inspect_lists_the_skills_of_a_folder_of_a_repository(self):
        self.add_matt_skills()
        commit = self.add_skill_source("mattpocock/skills", {
            "skills/tdd/SKILL.md": self.skill_file("tdd", "TDD, on its branch."),
        }, branch="next")
        found = self.inspect("https://github.com/mattpocock/skills/tree/next/skills/tdd")
        self.assertEqual((found["ref"], found["path"], found["commit"]), ("next", "skills/tdd", commit))
        self.assertEqual(found["skills"], [{"name": "tdd", "description": "TDD, on its branch.", "path": "skills/tdd",
                                            "error": None}])
        self.assertIn("--branch next", "\n".join(self.calls()))

        found = self.inspect("https://github.com/mattpocock/skills/tree/main/skills")
        self.assertEqual([skill["name"] for skill in found["skills"]], ["diagnose", "tdd"])

    def test_inspect_reads_a_folder_at_a_commit_as_github_links_it(self):
        first = self.add_matt_skills()
        self.add_skill_source("mattpocock/skills", {"skills/tdd/SKILL.md": self.skill_file("tdd", "Changed since.")})
        for ref in (first, first[:7]):
            with self.subTest(ref=ref):
                found = self.inspect(f"https://github.com/mattpocock/skills/tree/{ref}/skills/tdd")
                self.assertEqual(found["commit"], first)
                self.assertEqual(found["skills"][0]["description"], "Test-driven development, red-green-refactor.")
        result = self.nebula("skill", "inspect", "https://github.com/mattpocock/skills/tree/0123456789abcdef/skills")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no commit, branch or tag 0123456789abcdef", result.stderr)

    def test_inspect_explains_a_branch_whose_name_holds_a_slash(self):
        self.add_matt_skills()
        result = self.nebula("skill", "inspect", "https://github.com/mattpocock/skills/tree/release/1.0/skills")
        self.assertEqual(result.returncode, 1)
        self.assertIn("a branch whose name holds a slash", result.stderr)

    def test_inspect_refuses_a_folder_reached_through_a_symbolic_link(self):
        self.add_skill_source("someone/tools", {"real/tdd/SKILL.md": self.skill_file("tdd", "One.")})
        work = self.root / "sources/someone/tools"
        (work / "link").symlink_to(self.home)
        subprocess.run(["git", "-C", str(work), "add", "--all"], check=True)
        subprocess.run(["git", "-C", str(work), "commit", "--quiet", "-m", "Link"], check=True,
                       env={**os.environ, **GIT_IDENTITY})
        subprocess.run(["git", "-C", str(work), "push", "--quiet", str(self.root / "remotes/someone/tools"), "main"],
                       check=True)
        (self.home / "secret/SKILL.md").parent.mkdir(parents=True)
        (self.home / "secret/SKILL.md").write_text(self.skill_file("secret", "Out of the clone."))
        for address in ("https://github.com/someone/tools/tree/main/link/secret", "https://github.com/someone/tools/tree/main/link"):
            with self.subTest(address=address):
                result = self.nebula("skill", "inspect", address)
                self.assertEqual(result.returncode, 1)
                self.assertIn("symbolic link", result.stderr)
        self.assertEqual(self.add_skills("https://github.com/someone/tools/tree/main/link/secret", "secret").returncode, 1)
        self.assertFalse((self.skills / "secret").exists())

    def test_inspect_reads_the_names_and_descriptions_as_yaml_writes_them(self):
        self.add_skill_source("someone/tools", {
            "quoted/SKILL.md": "---\nname: \"quoted\"\ndescription: 'It''s quoted: with a colon.'\n---\nBody\n",
            "folded/SKILL.md": "---\nname: folded\ndescription: >\n  Folded over\n  two lines.\nlicense: MIT\n---\n",
            "literal/SKILL.md": "---\ndescription: |\n  Kept as is.\n---\n",
            "Bad_Name/SKILL.md": "---\nname: Bad_Name\ndescription: Not a name.\n---\n",
            "plain/SKILL.md": "No header at all.\n",
        })
        skills = {skill["path"]: skill for skill in self.inspect("someone/tools")["skills"]}
        self.assertEqual(skills["quoted"]["description"], "It's quoted: with a colon.")
        self.assertEqual(skills["folded"]["description"], "Folded over two lines.")
        # Without a name, the name of its folder.
        self.assertEqual((skills["literal"]["name"], skills["literal"]["description"]), ("literal", "Kept as is."))
        self.assertEqual((skills["plain"]["name"], skills["plain"]["description"]), ("plain", ""))
        self.assertIsNone(skills["plain"]["error"])
        self.assertIn("lowercase letters, digits and dashes", skills["Bad_Name"]["error"])

    def test_inspect_flags_two_skills_of_the_same_name(self):
        self.add_skill_source("someone/tools", {
            "a/tdd/SKILL.md": self.skill_file("tdd", "One."),
            "b/tdd/SKILL.md": self.skill_file("tdd", "Two."),
        })
        skills = self.inspect("someone/tools")["skills"]
        self.assertEqual(len(skills), 2)
        for skill in skills:
            self.assertIn("two Skills are named tdd", skill["error"])

    def test_inspect_prints_the_skills_for_a_terminal(self):
        self.add_matt_skills()
        result = self.nebula("skill", "inspect", "mattpocock/skills")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tdd", result.stdout)
        self.assertIn("Diagnose hard bugs.", result.stdout)

    def test_inspect_refuses_an_invalid_address_without_reaching_github(self):
        for address in ("skills", "a/b/c", "https://gitlab.com/a/b", "owner/..", "-owner/repo",
                        "https://github.com/a/b/tree/main/../secrets", "https://github.com/a/b/blob/main/SKILL.md",
                        "https://github.com/a/b/tree/", "git@github.com:a/b.git", ""):
            with self.subTest(address=address):
                result = self.nebula("skill", "inspect", "--", address)
                self.assertEqual(result.returncode, 1)
                self.assertIn("not an address of GitHub", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_inspect_explains_a_repository_it_cannot_read(self):
        result = self.nebula("skill", "inspect", "someone/private")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read someone/private", result.stderr)
        self.assertIn("does not exist, or the server cannot read it", result.stderr)
        self.assertIn(ORG, result.stderr)
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_inspect_explains_a_branch_that_does_not_exist(self):
        self.add_matt_skills()
        result = self.nebula("skill", "inspect", "https://github.com/mattpocock/skills/tree/nope/skills")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read mattpocock/skills", result.stderr)
        self.assertIn("nope", result.stderr)

    def test_inspect_explains_a_repository_without_skills(self):
        self.add_skill_source("someone/empty", {"README.md": "Nothing here\n"})
        result = self.nebula("skill", "inspect", "someone/empty")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no SKILL.md in someone/empty", result.stderr)

    def test_inspect_explains_a_folder_that_does_not_exist(self):
        self.add_matt_skills()
        result = self.nebula("skill", "inspect", "https://github.com/mattpocock/skills/tree/main/nope")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no folder nope in mattpocock/skills", result.stderr)

    # --- skill add, list, remove: global ----------------------------------------

    def skill_state(self):
        return json.loads(self.skills_state.read_text())["skills"]

    def list_skills(self):
        result = self.nebula("skill", "list", "--global", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return {skill["name"]: skill for skill in json.loads(result.stdout)["skills"]}

    def add_skills(self, address, *names):
        return self.nebula("skill", "add", "--global", *[f"--skill={name}" for name in names], "--", address)

    def test_add_copies_the_chosen_skills_and_writes_what_nebula_knows_of_them(self):
        commit = self.add_matt_skills()
        result = self.add_skills("mattpocock/skills", "tdd", "grill")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tdd", result.stdout)

        tdd = self.skills / "tdd"
        self.assertFalse(tdd.is_symlink())
        self.assertEqual(sorted(str(path.relative_to(tdd)) for path in tdd.rglob("*")),
                         ["SKILL.md", "examples", "examples/one.md", "tests.md"])
        self.assertIn("Test-driven development", (tdd / "SKILL.md").read_text())
        self.assertTrue((self.skills / "grill" / "SKILL.md").is_file())
        self.assertFalse((self.skills / "diagnose").exists())
        # Nothing of the clone comes along.
        self.assertFalse((tdd / ".git").exists())
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

        state = {skill["name"]: skill for skill in self.skill_state()}
        self.assertEqual(sorted(state), ["grill", "tdd"])
        entry = state["tdd"]
        self.assertEqual({key: entry[key] for key in ("level", "proto", "name", "source", "ref", "path", "commit")}, {
            "level": "global", "proto": None, "name": "tdd", "source": "mattpocock/skills", "ref": None,
            "path": "skills/tdd", "commit": commit,
        })
        self.assertRegex(entry["digest"], r"^[0-9a-f]{64}$")
        self.assertRegex(entry["installed"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.skills_state.stat().st_mode & 0o777, 0o600)

    def test_add_keeps_the_ref_of_a_folder_address(self):
        self.add_matt_skills()
        result = self.add_skills("https://github.com/mattpocock/skills/tree/main/skills/tdd", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.skill_state()[0]["ref"], "main")
        self.assertEqual(self.skill_state()[0]["path"], "skills/tdd")

    def test_add_refuses_a_skill_the_source_does_not_hold_and_installs_nothing(self):
        self.add_matt_skills()
        result = self.add_skills("mattpocock/skills", "tdd", "nope")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Skill named nope in mattpocock/skills", result.stderr)
        self.assertFalse((self.skills / "tdd").exists())
        self.assertFalse(self.skills_state.exists())

    def test_add_refuses_a_skill_whose_name_is_flagged(self):
        self.add_skill_source("someone/tools", {"Bad_Name/SKILL.md": "---\nname: Bad_Name\n---\n"})
        result = self.add_skills("someone/tools", "Bad_Name")
        self.assertEqual(result.returncode, 1)
        self.assertIn("lowercase letters, digits and dashes", result.stderr)
        self.assertFalse(self.skills.exists() and any(self.skills.iterdir()))

    def test_add_refuses_a_skill_already_installed_and_keeps_it(self):
        self.add_matt_skills()
        (self.skills / "tdd").mkdir(parents=True)
        (self.skills / "tdd" / "SKILL.md").write_text("Mine\n")
        result = self.add_skills("mattpocock/skills", "grill", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("a global Skill named tdd is already installed", result.stderr)
        self.assertEqual((self.skills / "tdd" / "SKILL.md").read_text(), "Mine\n")
        self.assertFalse((self.skills / "grill").exists())

    def test_add_refuses_the_name_of_a_skill_of_a_proto(self):
        # Claude Code prefers the global Skill: the one of the Proto would never be used.
        self.add_matt_skills()
        folder = self.add_proto("shop")
        (folder / ".claude/skills/tdd").mkdir(parents=True)
        (folder / ".claude/skills/tdd/SKILL.md").write_text("Of the Proto\n")
        result = self.add_skills("mattpocock/skills", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has a Skill named tdd", result.stderr)
        self.assertFalse((self.skills / "tdd").exists())

    def test_add_refuses_a_skill_holding_a_symbolic_link(self):
        self.add_matt_skills()
        work = self.root / "sources/mattpocock/skills"
        (work / "skills/tdd/secrets").symlink_to("/etc")
        subprocess.run(["git", "-C", str(work), "add", "--all"], check=True)
        subprocess.run(["git", "-C", str(work), "commit", "--quiet", "-m", "Link"], check=True,
                       env={**os.environ, **GIT_IDENTITY})
        subprocess.run(["git", "-C", str(work), "push", "--quiet", str(self.root / "remotes/mattpocock/skills"), "main"],
                       check=True)
        result = self.add_skills("mattpocock/skills", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("symbolic link", result.stderr)
        self.assertFalse((self.skills / "tdd").exists())

    def test_add_needs_a_skill_and_a_level(self):
        self.add_matt_skills()
        self.assertNotEqual(self.nebula("skill", "add", "--global", "mattpocock/skills").returncode, 0)
        self.assertNotEqual(self.nebula("skill", "add", "--skill=tdd", "mattpocock/skills").returncode, 0)
        self.assertFalse(self.skills.exists())

    def test_list_shows_the_global_skills_with_their_source_and_commit(self):
        commit = self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "diagnose").returncode, 0)
        listed = self.list_skills()
        self.assertEqual(sorted(listed), ["diagnose", "tdd"])
        tdd = listed["tdd"]
        self.assertEqual({key: tdd[key] for key in ("level", "proto", "status", "source", "path", "commit", "description")}, {
            "level": "global", "proto": None, "status": "tracked", "source": "mattpocock/skills",
            "path": "skills/tdd", "commit": commit, "description": "Test-driven development, red-green-refactor.",
        })
        self.assertIsNotNone(tdd["installed"])

        result = self.nebula("skill", "list", "--global")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("mattpocock/skills", result.stdout)
        self.assertIn(commit[:12], result.stdout)

    def test_list_tells_a_skill_modified_installed_elsewhere_or_missing(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "diagnose", "grill").returncode, 0)
        (self.skills / "tdd" / "tests.md").write_text("Changed in place\n")
        shutil.rmtree(self.skills / "grill")
        (self.skills / "mine").mkdir()
        (self.skills / "mine" / "SKILL.md").write_text(self.skill_file("mine", "Written by Claude."))
        # As npx skills installs them: a link to its own folder.
        elsewhere = self.home / ".agents/skills/linked"
        elsewhere.mkdir(parents=True)
        (elsewhere / "SKILL.md").write_text(self.skill_file("linked", "Linked."))
        (self.skills / "linked").symlink_to(elsewhere)

        listed = self.list_skills()
        self.assertEqual({name: skill["status"] for name, skill in listed.items()}, {
            "tdd": "modified", "diagnose": "tracked", "grill": "missing", "mine": "unmanaged", "linked": "unmanaged",
        })
        self.assertEqual(listed["mine"]["description"], "Written by Claude.")
        self.assertIsNone(listed["mine"]["source"])
        self.assertIsNone(listed["mine"]["commit"])

    def test_list_and_remove_leave_the_folders_that_are_no_skill(self):
        # Claude Code keeps there the Skills it syncs from the claude.ai account: a folder without a
        # SKILL.md of its own, never a Skill.
        synced = self.skills / "synced/account-id"
        (synced / "xlsx").mkdir(parents=True)
        (synced / "xlsx/SKILL.md").write_text(self.skill_file("xlsx", "Spreadsheets."))
        (synced / "manifest.json").write_text("{}")
        self.assertEqual(self.list_skills(), {})
        result = self.nebula("skill", "remove", "--global", "synced")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no global Skill named 'synced'", result.stderr)
        self.assertTrue((synced / "xlsx/SKILL.md").is_file())

    def test_list_with_no_skills(self):
        self.assertEqual(self.list_skills(), {})
        result = self.nebula("skill", "list", "--global")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No global Skills", result.stdout)

    def test_remove_deletes_the_folder_and_the_entry(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        result = self.nebula("skill", "remove", "--global", "--", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.skills / "tdd").exists())
        self.assertTrue((self.skills / "grill").is_dir())
        self.assertEqual([skill["name"] for skill in self.skill_state()], ["grill"])

    def test_remove_deletes_a_skill_installed_elsewhere_and_only_the_link_of_a_linked_one(self):
        (self.skills / "mine").mkdir(parents=True)
        (self.skills / "mine" / "SKILL.md").write_text("Mine\n")
        elsewhere = self.home / ".agents/skills/linked"
        elsewhere.mkdir(parents=True)
        (elsewhere / "SKILL.md").write_text("Linked\n")
        (self.skills / "linked").symlink_to(elsewhere)
        for name in ("mine", "linked"):
            result = self.nebula("skill", "remove", "--global", name)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.skills.iterdir()), [])
        self.assertTrue((elsewhere / "SKILL.md").is_file())

    def test_remove_forgets_the_missing_skills(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        shutil.rmtree(self.skills / "grill")
        self.assertEqual(self.nebula("skill", "remove", "--global", "tdd").returncode, 0)
        self.assertEqual(self.skill_state(), [])
        # A missing one is removed like any other: its entry goes.
        self.assertEqual(self.add_skills("mattpocock/skills", "grill").returncode, 0)
        shutil.rmtree(self.skills / "grill")
        self.assertEqual(self.nebula("skill", "remove", "--global", "grill").returncode, 0)
        self.assertEqual(self.skill_state(), [])

    def test_remove_refuses_an_unknown_or_invalid_name(self):
        for name in ("nope", "../protos", "Bad_Name"):
            with self.subTest(name=name):
                result = self.nebula("skill", "remove", "--global", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"'{name}'", result.stderr)
        self.assertTrue(self.protos.is_dir())

    def test_add_waits_for_another_change_of_the_skills(self):
        self.add_matt_skills()
        self.skills_state.parent.mkdir(parents=True, exist_ok=True)
        lock = open(f"{self.skills_state}.lock", "w")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)
        adding = subprocess.Popen(
            [sys.executable, CLI, "skill", "add", "--global", "--skill=tdd", "mattpocock/skills"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.root, env=self.env,
        )
        self.addCleanup(adding.kill)
        with self.assertRaises(subprocess.TimeoutExpired):
            adding.wait(timeout=1.5)
        self.assertFalse((self.skills / "tdd").exists())
        fcntl.flock(lock, fcntl.LOCK_UN)
        _, stderr = adding.communicate(timeout=10)
        self.assertEqual(adding.returncode, 0, stderr)
        self.assertTrue((self.skills / "tdd" / "SKILL.md").is_file())

    # --- skill add, list, remove: on a Proto ------------------------------------

    def add_repository_proto(self, name):
        """A Proto whose folder is a repository of git, with a first commit."""
        folder = self.protos / name
        folder.mkdir()
        subprocess.run(["git", "init", "--quiet", str(folder)], check=True)
        (folder / "README.md").write_text(f"{name}\n")
        self.commit_proto(folder, "First commit")
        return folder

    @staticmethod
    def commit_proto(folder, message):
        subprocess.run(["git", "-C", str(folder), "add", "--all"], check=True)
        subprocess.run(["git", "-C", str(folder), "commit", "--quiet", "--message", message], check=True,
                       env={**os.environ, **GIT_IDENTITY})

    @staticmethod
    def proto_commits(folder):
        return subprocess.run(["git", "-C", str(folder), "rev-list", "--all"], capture_output=True, text=True,
                              check=True).stdout.split()

    def add_proto_skills(self, proto, address, *names):
        return self.nebula("skill", "add", "--proto", proto, *[f"--skill={name}" for name in names], "--", address)

    def list_proto_skills(self, proto):
        result = self.nebula("skill", "list", "--proto", proto, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return {skill["name"]: skill for skill in json.loads(result.stdout)["skills"]}

    def test_add_on_a_proto_copies_into_its_repository_without_committing(self):
        commit = self.add_matt_skills()
        folder = self.add_repository_proto("shop")
        before = self.proto_commits(folder)
        result = self.add_proto_skills("shop", "mattpocock/skills", "tdd", "grill")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("shop", result.stdout)
        self.assertIn("not committed", result.stdout)

        tdd = folder / ".claude/skills/tdd"
        self.assertFalse(tdd.is_symlink())
        self.assertEqual(sorted(str(path.relative_to(tdd)) for path in tdd.rglob("*")),
                         ["SKILL.md", "examples", "examples/one.md", "tests.md"])
        self.assertTrue((folder / ".claude/skills/grill/SKILL.md").is_file())
        # Nothing global, nothing committed, nothing left in the Proto but the Skills.
        self.assertFalse(self.skills.exists())
        self.assertEqual(self.proto_commits(folder), before)
        self.assertEqual(sorted(path.name for path in (folder / ".claude").iterdir()), ["skills"])
        self.assertEqual(sorted(path.name for path in (folder / ".claude/skills").iterdir()), ["grill", "tdd"])

        state = {skill["name"]: skill for skill in self.skill_state()}
        self.assertEqual({key: state["tdd"][key] for key in ("level", "proto", "name", "source", "ref", "path", "commit")}, {
            "level": "proto", "proto": "shop", "name": "tdd", "source": "mattpocock/skills", "ref": None,
            "path": "skills/tdd", "commit": commit,
        })
        self.assertRegex(state["tdd"]["digest"], r"^[0-9a-f]{64}$")

    def test_list_on_a_proto_tells_whether_each_skill_is_committed(self):
        commit = self.add_matt_skills()
        folder = self.add_repository_proto("shop")
        self.assertEqual(self.add_proto_skills("shop", "mattpocock/skills", "tdd", "grill").returncode, 0)
        listed = self.list_proto_skills("shop")
        self.assertEqual(sorted(listed), ["grill", "tdd"])
        self.assertEqual({key: listed["tdd"][key] for key in ("level", "proto", "status", "source", "commit", "committed")}, {
            "level": "proto", "proto": "shop", "status": "tracked", "source": "mattpocock/skills", "commit": commit,
            "committed": False,
        })

        self.commit_proto(folder, "Skills")
        listed = self.list_proto_skills("shop")
        self.assertEqual({name: skill["committed"] for name, skill in listed.items()}, {"tdd": True, "grill": True})
        # Changed in place since its commit: what the Pulsars see is no longer it.
        (folder / ".claude/skills/tdd/tests.md").write_text("Changed\n")
        listed = self.list_proto_skills("shop")
        self.assertEqual({name: (skill["status"], skill["committed"]) for name, skill in listed.items()}, {
            "tdd": ("modified", False), "grill": ("tracked", True),
        })

        result = self.nebula("skill", "list", "--proto", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)

    def test_list_on_a_proto_shows_its_own_skills_only(self):
        self.add_matt_skills()
        shop = self.add_repository_proto("shop")
        self.add_repository_proto("blog")
        self.assertEqual(self.add_skills("mattpocock/skills", "grill").returncode, 0)
        self.assertEqual(self.add_proto_skills("shop", "mattpocock/skills", "tdd").returncode, 0)
        # Written by Claude in the Proto, and missing since installed: both listed, as the global ones.
        (shop / ".claude/skills/mine").mkdir()
        (shop / ".claude/skills/mine/SKILL.md").write_text(self.skill_file("mine", "Of the shop."))
        self.assertEqual(self.add_proto_skills("shop", "mattpocock/skills", "diagnose").returncode, 0)
        shutil.rmtree(shop / ".claude/skills/diagnose")

        self.assertEqual({name: skill["status"] for name, skill in self.list_proto_skills("shop").items()}, {
            "tdd": "tracked", "mine": "unmanaged", "diagnose": "missing",
        })
        self.assertEqual(self.list_proto_skills("blog"), {})
        self.assertEqual(sorted(self.list_skills()), ["grill"])
        self.assertIsNone(self.list_skills()["grill"]["committed"])

    def test_list_on_a_proto_without_skills(self):
        self.add_repository_proto("shop")
        result = self.nebula("skill", "list", "--proto", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No Skills on shop", result.stdout)

    def test_the_same_skill_may_go_on_several_protos(self):
        self.add_matt_skills()
        for name in ("shop", "blog"):
            self.add_repository_proto(name)
            self.assertEqual(self.add_proto_skills(name, "mattpocock/skills", "tdd").returncode, 0)
        self.assertEqual(sorted((skill["proto"], skill["name"]) for skill in self.skill_state()),
                         [("blog", "tdd"), ("shop", "tdd")])
        result = self.nebula("skill", "remove", "--proto", "shop", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.protos / "shop/.claude/skills/tdd").exists())
        self.assertTrue((self.protos / "blog/.claude/skills/tdd/SKILL.md").is_file())
        self.assertEqual([(skill["proto"], skill["name"]) for skill in self.skill_state()], [("blog", "tdd")])

    def test_add_on_a_proto_refuses_the_name_of_a_global_skill(self):
        # Claude Code prefers the global Skill: the one of the Proto would never be used.
        self.add_matt_skills()
        folder = self.add_repository_proto("shop")
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        result = self.add_proto_skills("shop", "mattpocock/skills", "grill", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("a global Skill named tdd", result.stderr)
        self.assertIn("would never be used", result.stderr)
        self.assertFalse((folder / ".claude").exists())
        self.assertEqual([skill["level"] for skill in self.skill_state()], ["global"])

    def test_add_globally_names_every_proto_holding_the_name(self):
        self.add_matt_skills()
        for name in ("shop", "blog", "wiki"):
            self.add_repository_proto(name)
        self.assertEqual(self.add_proto_skills("shop", "mattpocock/skills", "tdd").returncode, 0)
        # Written in the blog by hand: refused all the same.
        (self.protos / "blog/.claude/skills/tdd").mkdir(parents=True)
        (self.protos / "blog/.claude/skills/tdd/SKILL.md").write_text("Of the blog\n")
        result = self.add_skills("mattpocock/skills", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("blog and shop have a Skill named tdd", result.stderr)
        self.assertNotIn("wiki", result.stderr)
        self.assertFalse((self.skills / "tdd").exists())

    def test_add_on_a_proto_refuses_a_skill_it_already_has(self):
        self.add_matt_skills()
        folder = self.add_repository_proto("shop")
        (folder / ".claude/skills/tdd").mkdir(parents=True)
        (folder / ".claude/skills/tdd/SKILL.md").write_text("Mine\n")
        result = self.add_proto_skills("shop", "mattpocock/skills", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop already has a Skill named tdd", result.stderr)
        self.assertEqual((folder / ".claude/skills/tdd/SKILL.md").read_text(), "Mine\n")

    def test_add_on_a_proto_refuses_an_unknown_proto(self):
        self.add_matt_skills()
        for name in ("nope", "../home", "nursery"):
            with self.subTest(name=name):
                result = self.add_proto_skills(name, "mattpocock/skills", "tdd")
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"no Proto named '{name}'", result.stderr)
        self.assertFalse(self.skills_state.exists())
        # Refused before the source is cloned.
        self.assertNotIn("gh repo clone", "\n".join(self.calls()))

    def test_add_on_a_proto_refuses_a_folder_of_skills_reached_through_a_link(self):
        # A link would lead the Skills of the Proto elsewhere: into the global Skills, for one.
        self.add_matt_skills()
        for link in (".claude", ".claude/skills"):
            with self.subTest(link=link):
                folder = self.add_repository_proto("shop")
                self.skills.mkdir(parents=True, exist_ok=True)
                (folder / link).parent.mkdir(parents=True, exist_ok=True)
                (folder / link).symlink_to(self.skills if link.endswith("skills") else self.home / ".claude")
                result = self.add_proto_skills("shop", "mattpocock/skills", "tdd")
                self.assertEqual(result.returncode, 1)
                self.assertIn("symbolic link", result.stderr)
                self.assertEqual(list(self.skills.iterdir()), [])
                self.assertEqual(self.nebula("skill", "remove", "--proto", "shop", "tdd").returncode, 1)
                shutil.rmtree(folder)

    def test_remove_on_a_proto_deletes_a_skill_installed_elsewhere(self):
        folder = self.add_repository_proto("shop")
        (folder / ".claude/skills/mine").mkdir(parents=True)
        (folder / ".claude/skills/mine/SKILL.md").write_text("Mine\n")
        result = self.nebula("skill", "remove", "--proto", "shop", "mine")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Removed the Skill mine of shop", result.stdout)
        self.assertFalse((folder / ".claude/skills/mine").exists())
        result = self.nebula("skill", "remove", "--proto", "shop", "mine")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Skill named 'mine' on shop", result.stderr)

    def test_a_level_is_global_or_a_proto(self):
        self.add_matt_skills()
        self.add_repository_proto("shop")
        result = self.nebula("skill", "add", "--global", "--proto", "shop", "--skill=tdd", "mattpocock/skills")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotEqual(self.nebula("skill", "list", "--json").returncode, 0)
        self.assertFalse(self.skills_state.exists())

    def test_deleting_a_proto_forgets_its_skills(self):
        self.add_matt_skills()
        self.add_repository_proto("shop")
        self.add_repository_proto("blog")
        self.assertEqual(self.add_skills("mattpocock/skills", "grill").returncode, 0)
        for name in ("shop", "blog"):
            self.assertEqual(self.add_proto_skills(name, "mattpocock/skills", "tdd").returncode, 0)
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted((skill["level"], skill["proto"], skill["name"]) for skill in self.skill_state()),
                         [("global", None, "grill"), ("proto", "blog", "tdd")])
        self.assertEqual(self.skills_state.stat().st_mode & 0o777, 0o600)

    def test_deleting_a_proto_without_skills_does_not_write_their_file(self):
        self.add_repository_proto("shop")
        self.assertEqual(self.delete("shop").returncode, 0)
        self.assertFalse(self.skills_state.exists())

    def test_refuses_to_delete_a_proto_when_the_skills_cannot_be_read(self):
        folder = self.add_repository_proto("shop")
        self.skills_state.parent.mkdir(parents=True, exist_ok=True)
        self.skills_state.write_text("{nope")
        result = self.delete("shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read the Skills", result.stderr)
        self.assertTrue(folder.is_dir())

    # --- skill update, and the check of newer commits -------------------------

    def update_skills(self, *args):
        return self.nebula("skill", "update", *args)

    def change_matt_skills(self):
        """A new commit of the source: tdd changes, grill does not."""
        return self.add_skill_source("mattpocock/skills", {
            "skills/tdd/SKILL.md": self.skill_file("tdd", "Test-driven development, newer."),
            "skills/tdd/new.md": "A new page.\n",
        })

    def test_update_moves_a_skill_to_the_current_commit_of_its_source(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        before = {skill["name"]: skill for skill in self.skill_state()}
        newer = self.change_matt_skills()

        result = self.update_skills("--global", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Updated the Skill tdd", result.stdout)
        self.assertIn(newer[:12], result.stdout)
        tdd = self.skills / "tdd"
        self.assertIn("newer", (tdd / "SKILL.md").read_text())
        self.assertEqual((tdd / "new.md").read_text(), "A new page.\n")
        self.assertTrue((tdd / "examples/one.md").is_file())
        self.assertEqual(list((self.root / "tmp").iterdir()), [])
        # Nothing of the old copy is left beside the Skills.
        self.assertEqual(sorted(path.name for path in self.skills.parent.iterdir()), ["skills"])
        self.assertEqual(sorted(path.name for path in self.skills.iterdir()), ["grill", "tdd"])

        after = {skill["name"]: skill for skill in self.skill_state()}
        self.assertEqual(after["tdd"]["commit"], newer)
        self.assertNotEqual(after["tdd"]["digest"], before["tdd"]["digest"])
        self.assertEqual(after["grill"], before["grill"])
        self.assertEqual(self.list_skills()["tdd"]["status"], "tracked")

    def test_update_does_nothing_when_already_up_to_date(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        state = self.skills_state.read_text()
        result = self.update_skills("--global", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tdd is already up to date", result.stdout)
        self.assertEqual(self.skills_state.read_text(), state)

    def test_update_refuses_a_skill_modified_in_place_unless_forced(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        newer = self.change_matt_skills()
        (self.skills / "tdd/tests.md").write_text("Changed in place\n")

        result = self.update_skills("--global", "tdd")
        self.assertEqual(result.returncode, 4)
        self.assertIn("tdd was modified in place since it was installed", result.stderr)
        self.assertIn("--force", result.stderr)
        self.assertEqual((self.skills / "tdd/tests.md").read_text(), "Changed in place\n")
        self.assertNotEqual(self.skill_state()[0]["commit"], newer)

        result = self.update_skills("--global", "--force", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.skills / "tdd/tests.md").read_text(), "Write the test first.\n")
        self.assertEqual(self.skill_state()[0]["commit"], newer)
        self.assertEqual(self.list_skills()["tdd"]["status"], "tracked")

    def test_update_forced_restores_a_skill_modified_at_the_same_commit(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        (self.skills / "tdd/tests.md").write_text("Changed in place\n")
        self.assertEqual(self.update_skills("--global", "tdd").returncode, 4)
        result = self.update_skills("--global", "--force", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.skills / "tdd/tests.md").read_text(), "Write the test first.\n")
        self.assertEqual(self.list_skills()["tdd"]["status"], "tracked")

    def test_update_of_a_source_moves_each_of_its_skills_at_the_level(self):
        self.add_matt_skills()
        self.add_skill_source("someone/tools", {"lint/SKILL.md": self.skill_file("lint", "Lint.")})
        self.add_repository_proto("shop")
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        self.assertEqual(self.add_skills("someone/tools", "lint").returncode, 0)
        self.assertEqual(self.add_proto_skills("shop", "mattpocock/skills", "diagnose").returncode, 0)
        newer = self.change_matt_skills()
        self.add_skill_source("someone/tools", {"lint/SKILL.md": self.skill_file("lint", "Lint, newer.")})

        result = self.update_skills("--global", "--source", "https://github.com/mattpocock/skills")
        self.assertEqual(result.returncode, 0, result.stderr)
        state = {(skill["proto"], skill["name"]): skill["commit"] for skill in self.skill_state()}
        self.assertEqual(state[(None, "tdd")], newer)
        self.assertEqual(state[(None, "grill")], newer)
        self.assertNotEqual(state[(None, "lint")], newer)
        self.assertNotEqual(state[("shop", "diagnose")], newer)
        self.assertNotIn("newer", (self.skills / "lint/SKILL.md").read_text())
        # One clone for the whole source.
        self.assertEqual(len([call for call in self.calls() if call.startswith("gh repo clone mattpocock/skills")]), 3)

    def test_update_of_a_source_refuses_all_when_one_was_modified_in_place(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        newer = self.change_matt_skills()
        (self.skills / "grill/SKILL.md").write_text("Mine now\n")
        result = self.update_skills("--global", "--source", "mattpocock/skills")
        self.assertEqual(result.returncode, 4)
        self.assertIn("grill was modified in place", result.stderr)
        self.assertNotIn(newer, [skill["commit"] for skill in self.skill_state()])
        self.assertNotIn("newer", (self.skills / "tdd/SKILL.md").read_text())

    def test_update_of_a_source_without_skills_at_the_level(self):
        self.add_matt_skills()
        result = self.update_skills("--global", "--source", "mattpocock/skills")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no global Skill installed from mattpocock/skills", result.stderr)

    def test_update_forgets_the_skills_whose_folder_is_gone(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill", "diagnose").returncode, 0)
        newer = self.change_matt_skills()
        shutil.rmtree(self.skills / "grill")
        result = self.update_skills("--global", "--source", "mattpocock/skills")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({skill["name"]: skill["commit"] for skill in self.skill_state()}, {"tdd": newer, "diagnose": newer})

    def test_update_of_a_source_copies_all_or_none_when_a_source_no_longer_holds_one(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        state = self.skills_state.read_text()
        work = self.root / "sources/mattpocock/skills"
        subprocess.run(["git", "-C", str(work), "rm", "--quiet", "-r", "misc/grill"], check=True)
        self.change_matt_skills()
        result = self.update_skills("--global", "--source", "mattpocock/skills")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no longer holds grill", result.stderr)
        self.assertNotIn("newer", (self.skills / "tdd/SKILL.md").read_text())
        self.assertEqual(self.skills_state.read_text(), state)

    def test_update_puts_the_old_copies_back_when_one_cannot_be_swapped(self):
        # The second Skill cannot be moved: its folder is read-only, as a file system may refuse.
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        state = self.skills_state.read_text()
        self.change_matt_skills()
        self.add_skill_source("mattpocock/skills", {"misc/grill/SKILL.md": self.skill_file("grill", "Grill, newer.")})
        swap = self.root / "swap.py"
        swap.write_text(textwrap.dedent(f"""\
            import os, runpy, sys
            rename = os.rename
            def failing(source, destination):
                if str(source).endswith("/new/grill"):
                    raise PermissionError(13, "Permission denied")
                return rename(source, destination)
            os.rename = failing
            sys.argv = [{str(CLI)!r}] + sys.argv[1:]
            runpy.run_path({str(CLI)!r}, run_name="__main__")
        """))
        result = subprocess.run([sys.executable, str(swap), "skill", "update", "--global", "--source", "mattpocock/skills"],
                                capture_output=True, text=True, cwd=self.root, env=self.env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("No Skill was updated", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("newer", (self.skills / "tdd/SKILL.md").read_text())
        self.assertNotIn("newer", (self.skills / "grill/SKILL.md").read_text())
        self.assertEqual(self.skills_state.read_text(), state)
        self.assertEqual(sorted(path.name for path in self.skills.parent.iterdir()), ["skills"])
        self.assertEqual(self.list_skills()["grill"]["status"], "tracked")

    def test_update_refuses_a_skill_installed_outside_of_nebula(self):
        (self.skills / "mine").mkdir(parents=True)
        (self.skills / "mine/SKILL.md").write_text(self.skill_file("mine", "Written by Claude."))
        result = self.update_skills("--global", "mine")
        self.assertEqual(result.returncode, 1)
        self.assertIn("mine was installed outside of nebula", result.stderr)
        self.assertNotIn("gh ", "\n".join(self.calls()))

    def test_update_refuses_an_unknown_or_missing_skill_and_forgets_the_missing_one(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        result = self.update_skills("--global", "nope")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no global Skill named 'nope'", result.stderr)
        shutil.rmtree(self.skills / "grill")
        result = self.update_skills("--global", "grill")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the folder of grill is gone", result.stderr)
        self.assertEqual([skill["name"] for skill in self.skill_state()], ["tdd"])

    def test_update_refuses_a_skill_its_source_no_longer_holds(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        work = self.root / "sources/mattpocock/skills"
        subprocess.run(["git", "-C", str(work), "rm", "--quiet", "-r", "skills/tdd"], check=True)
        self.add_skill_source("mattpocock/skills", {})
        result = self.update_skills("--global", "tdd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("mattpocock/skills no longer holds tdd in skills/tdd", result.stderr)
        self.assertTrue((self.skills / "tdd/SKILL.md").is_file())

    def test_update_keeps_the_ref_it_was_installed_from(self):
        self.add_matt_skills()
        self.add_skill_source("mattpocock/skills", {"skills/tdd/SKILL.md": self.skill_file("tdd", "Of v1.")}, branch="v1")
        self.assertEqual(self.add_skills("https://github.com/mattpocock/skills/tree/v1/skills/tdd", "tdd").returncode, 0)
        self.add_skill_source("mattpocock/skills", {"skills/tdd/SKILL.md": self.skill_file("tdd", "Of v1, newer.")},
                              branch="v1")
        self.change_matt_skills()
        result = self.update_skills("--global", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Of v1, newer.", (self.skills / "tdd/SKILL.md").read_text())

    def test_update_on_a_proto_writes_into_its_repository_without_committing(self):
        self.add_matt_skills()
        folder = self.add_repository_proto("shop")
        self.assertEqual(self.add_proto_skills("shop", "mattpocock/skills", "tdd").returncode, 0)
        self.commit_proto(folder, "Skills")
        before = self.proto_commits(folder)
        newer = self.change_matt_skills()
        result = self.update_skills("--proto", "shop", "tdd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)
        self.assertIn("newer", (folder / ".claude/skills/tdd/SKILL.md").read_text())
        self.assertEqual(self.proto_commits(folder), before)
        listed = self.list_proto_skills("shop")["tdd"]
        self.assertEqual((listed["status"], listed["commit"], listed["committed"]), ("tracked", newer, False))
        # A global update leaves the Proto alone.
        self.assertEqual(self.update_skills("--global", "tdd").returncode, 1)

    def test_update_needs_a_skill_or_a_source_and_a_level(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        self.assertNotEqual(self.update_skills("--global").returncode, 0)
        self.assertNotEqual(self.update_skills("tdd").returncode, 0)
        self.assertNotEqual(self.update_skills("--global", "--source", "mattpocock/skills", "tdd").returncode, 0)

    def test_list_checks_the_newer_commits_only_on_demand(self):
        commit = self.add_matt_skills()
        self.add_skill_source("someone/tools", {"lint/SKILL.md": self.skill_file("lint", "Lint.")})
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd", "grill").returncode, 0)
        self.assertEqual(self.add_skills("someone/tools", "lint").returncode, 0)
        (self.skills / "mine").mkdir()
        (self.skills / "mine/SKILL.md").write_text(self.skill_file("mine", "Mine."))
        newer = self.change_matt_skills()

        self.assertEqual({skill["latest"] for skill in self.list_skills().values()}, {None})
        self.assertNotIn("gh api", "\n".join(self.calls()))

        result = self.nebula("skill", "list", "--global", "--check", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = {skill["name"]: skill for skill in json.loads(result.stdout)["skills"]}
        self.assertEqual(listed["tdd"]["latest"], newer)
        self.assertEqual(listed["grill"]["latest"], newer)
        self.assertEqual(listed["tdd"]["commit"], commit)
        self.assertEqual(listed["lint"]["latest"], listed["lint"]["commit"])
        self.assertIsNone(listed["mine"]["latest"])
        self.assertIsNone(listed["tdd"]["latest_error"])
        # Once per source, through the API of GitHub: nothing is cloned.
        api_calls = [call for call in self.calls() if call.startswith("gh api")]
        self.assertEqual(len(api_calls), 2)
        self.assertIn("repos/mattpocock/skills/commits/HEAD", api_calls[0] + api_calls[1])

        result = self.nebula("skill", "list", "--global", "--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("newer", result.stdout)

    def test_list_check_tells_a_source_it_cannot_read(self):
        self.add_matt_skills()
        self.assertEqual(self.add_skills("mattpocock/skills", "tdd").returncode, 0)
        shutil.rmtree(self.root / "remotes/mattpocock/skills")
        result = self.nebula("skill", "list", "--global", "--check", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        tdd = json.loads(result.stdout)["skills"][0]
        self.assertIsNone(tdd["latest"])
        self.assertIn("Not Found", tdd["latest_error"])

    def test_list_check_on_a_proto_reads_the_ref_of_each_skill(self):
        self.add_matt_skills()
        self.add_skill_source("mattpocock/skills", {"skills/tdd/SKILL.md": self.skill_file("tdd", "Of v1.")}, branch="v1")
        self.add_repository_proto("shop")
        self.assertEqual(self.add_proto_skills("shop", "https://github.com/mattpocock/skills/tree/v1/skills/tdd",
                                               "tdd").returncode, 0)
        self.change_matt_skills()
        result = self.nebula("skill", "list", "--proto", "shop", "--check", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        tdd = json.loads(result.stdout)["skills"][0]
        self.assertEqual(tdd["latest"], tdd["commit"])
        self.assertIn("repos/mattpocock/skills/commits/v1", "\n".join(self.calls()))

    # --- config: CLAUDE.md and settings.json ------------------------------------

    def show_config(self, *level):
        result = self.nebula("config", "show", *level)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def write_config(self, what, level, expect, text):
        return subprocess.run(
            [sys.executable, CLI, "config", "write", what, *level, f"--expect={expect}"],
            capture_output=True, text=True, cwd=self.root, env=self.env, input=text,
        )

    @staticmethod
    def sha256(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_config_show_without_files(self):
        shown = self.show_config("--global")
        self.assertEqual(shown, {
            "level": "global",
            "proto": None,
            "claude_md": {"path": str(self.home / ".claude/CLAUDE.md"), "sha256": "none", "text": "", "committed": None},
            "settings": {"path": str(self.home / ".claude/settings.json"), "sha256": "none", "text": "", "error": None,
                         "committed": None},
            "managed": {"permissions.defaultMode": "auto"},
        })

    def test_config_show_reads_the_global_files_with_their_digest(self):
        (self.home / ".claude").mkdir()
        settings = self.home / ".claude/settings.json"
        settings.write_text('{"permissions": {"defaultMode": "auto"}, "model": "opus"}\n')
        claude_md = self.home / ".claude/CLAUDE.md"
        claude_md.write_text("# Rules\n")
        shown = self.show_config("--global")
        self.assertEqual(shown["settings"]["text"], settings.read_text())
        self.assertEqual(shown["settings"]["sha256"], self.sha256(settings))
        self.assertEqual(shown["claude_md"], {"path": str(claude_md), "sha256": self.sha256(claude_md),
                                              "text": "# Rules\n", "committed": None})

    def test_config_show_tells_settings_that_are_no_json_object(self):
        (self.home / ".claude").mkdir()
        (self.home / ".claude/settings.json").write_text("[1, 2]\n")
        self.assertIn("JSON object", self.show_config("--global")["settings"]["error"])
        (self.home / ".claude/settings.json").write_text("{nope\n")
        settings = self.show_config("--global")["settings"]
        self.assertEqual(settings["text"], "{nope\n")
        self.assertIsNotNone(settings["error"])

    def test_config_write_settings_merges_what_ansible_enforces(self):
        result = self.write_config("settings", ["--global"], "none", '{"model": "opus", "effortLevel": "high"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        settings = self.home / ".claude/settings.json"
        self.assertEqual(json.loads(settings.read_text()), {
            "model": "opus", "effortLevel": "high", "permissions": {"defaultMode": "auto"},
        })
        self.assertEqual(settings.stat().st_mode & 0o777, 0o600)
        self.assertIn(str(settings), result.stdout)
        self.assertEqual(self.show_config("--global")["settings"]["sha256"], self.sha256(settings))

    def test_config_write_settings_keeps_the_other_permissions(self):
        text = json.dumps({"permissions": {"defaultMode": "auto", "allow": ["Bash(npm test)"]}, "env": {"A": "1"}})
        self.assertEqual(self.write_config("settings", ["--global"], "none", text).returncode, 0)
        self.assertEqual(json.loads((self.home / ".claude/settings.json").read_text()),
                         {"permissions": {"defaultMode": "auto", "allow": ["Bash(npm test)"]}, "env": {"A": "1"}})

    def test_config_write_settings_refuses_to_change_the_default_mode(self):
        (self.home / ".claude").mkdir()
        settings = self.home / ".claude/settings.json"
        settings.write_text('{"permissions": {"defaultMode": "auto"}}\n')
        for text in ('{"permissions": {"defaultMode": "default"}}', '{"permissions": "all"}'):
            with self.subTest(text=text):
                result = self.write_config("settings", ["--global"], self.sha256(settings), text)
                self.assertEqual(result.returncode, 1)
                self.assertIn("permissions.defaultMode", result.stderr)
                self.assertIn("Ansible", result.stderr)
                self.assertEqual(settings.read_text(), '{"permissions": {"defaultMode": "auto"}}\n')

    def test_config_write_settings_refuses_what_is_no_json_object(self):
        for text in ("{nope", "[1, 2]", '"opus"', ""):
            with self.subTest(text=text):
                result = self.write_config("settings", ["--global"], "none", text)
                self.assertEqual(result.returncode, 1)
                self.assertIn("JSON object", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse((self.home / ".claude/settings.json").exists())

    def test_config_write_refuses_a_file_changed_since_it_was_read(self):
        (self.home / ".claude").mkdir()
        settings = self.home / ".claude/settings.json"
        settings.write_text('{"model": "haiku"}\n')
        read = self.sha256(settings)
        settings.write_text('{"model": "sonnet"}\n')
        for expect in (read, "none"):
            with self.subTest(expect=expect):
                result = self.write_config("settings", ["--global"], expect, '{"model": "opus"}')
                self.assertEqual(result.returncode, 3)
                self.assertIn("changed since it was read", result.stderr)
                self.assertEqual(settings.read_text(), '{"model": "sonnet"}\n')
        result = self.write_config("claude-md", ["--global"], read, "# New\n")
        self.assertEqual(result.returncode, 3)
        self.assertFalse((self.home / ".claude/CLAUDE.md").exists())

    def test_config_write_claude_md_replaces_it_as_given(self):
        result = self.write_config("claude-md", ["--global"], "none", "# Rules\n\nAnswer in French.\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        claude_md = self.home / ".claude/CLAUDE.md"
        self.assertEqual(claude_md.read_text(), "# Rules\n\nAnswer in French.\n")
        result = self.write_config("claude-md", ["--global"], self.sha256(claude_md), "")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(claude_md.read_text(), "")

    def test_config_write_refuses_a_file_reached_through_a_link(self):
        (self.home / ".claude").mkdir()
        target = self.root / "elsewhere.md"
        target.write_text("# Elsewhere\n")
        (self.home / ".claude/CLAUDE.md").symlink_to(target)
        result = self.write_config("claude-md", ["--global"], self.sha256(target), "# New\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("symbolic link", result.stderr)
        self.assertEqual(target.read_text(), "# Elsewhere\n")

    def test_config_of_a_proto_is_written_in_its_repository_without_committing(self):
        folder = self.add_repository_proto("shop")
        before = self.proto_commits(folder)
        shown = self.show_config("--proto", "shop")
        self.assertEqual((shown["level"], shown["proto"]), ("proto", "shop"))
        self.assertEqual(shown["settings"]["path"], str(folder / ".claude/settings.json"))
        self.assertEqual(shown["claude_md"]["path"], str(folder / "CLAUDE.md"))
        self.assertEqual(shown["managed"], {"permissions.defaultMode": "auto"})

        result = self.write_config("settings", ["--proto", "shop"], "none", '{"model": "sonnet"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)
        # Nothing of Ansible goes into a Proto: its settings stay its own.
        self.assertEqual(json.loads((folder / ".claude/settings.json").read_text()), {"model": "sonnet"})
        self.assertEqual(self.write_config("claude-md", ["--proto", "shop"], "none", "# Shop\n").returncode, 0)
        self.assertEqual((folder / "CLAUDE.md").read_text(), "# Shop\n")
        self.assertEqual(self.proto_commits(folder), before)
        self.assertFalse((self.home / ".claude").exists())

        shown = self.show_config("--proto", "shop")
        self.assertEqual((shown["settings"]["committed"], shown["claude_md"]["committed"]), (False, False))
        self.commit_proto(folder, "Configuration")
        shown = self.show_config("--proto", "shop")
        self.assertEqual((shown["settings"]["committed"], shown["claude_md"]["committed"]), (True, True))

    def test_config_of_a_proto_never_sets_the_default_mode(self):
        folder = self.add_repository_proto("shop")
        for mode in ("auto", "bypassPermissions"):
            with self.subTest(mode=mode):
                result = self.write_config("settings", ["--proto", "shop"], "none",
                                           json.dumps({"permissions": {"defaultMode": mode}}))
                self.assertEqual(result.returncode, 1)
                self.assertIn("permissions.defaultMode", result.stderr)
                self.assertFalse((folder / ".claude/settings.json").exists())

    def test_config_of_a_proto_keeps_a_default_mode_written_before(self):
        folder = self.add_repository_proto("shop")
        (folder / ".claude").mkdir()
        settings = folder / ".claude/settings.json"
        settings.write_text('{"permissions": {"defaultMode": "plan"}}\n')
        result = self.write_config("settings", ["--proto", "shop"], self.sha256(settings),
                                   '{"permissions": {"defaultMode": "plan"}, "model": "opus"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.write_config("settings", ["--proto", "shop"], self.sha256(settings), '{"model": "opus"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(settings.read_text()), {"model": "opus"})

    def test_config_refuses_an_unknown_proto_or_a_folder_reached_through_a_link(self):
        for name in ("nope", "nursery"):
            with self.subTest(name=name):
                result = self.nebula("config", "show", "--proto", name)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("Traceback", result.stderr)
        folder = self.add_repository_proto("shop")
        (folder / ".claude").symlink_to(self.home)
        result = self.write_config("settings", ["--proto", "shop"], "none", '{"model": "opus"}')
        self.assertEqual(result.returncode, 1)
        self.assertIn("symbolic link", result.stderr)
        self.assertFalse((self.home / "settings.json").exists())

    def test_config_write_refuses_clearly_a_folder_it_cannot_write(self):
        # Run by another user than dev: neither the state folder of nebula nor ~/.claude can be written.
        for folder in (self.home / ".config", self.home / ".claude"):
            with self.subTest(folder=folder.name):
                folder.mkdir(exist_ok=True)
                folder.chmod(0o500)
                self.addCleanup(folder.chmod, 0o700)
                result = self.write_config("settings", ["--global"], "none", '{"model": "opus"}')
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("Traceback", result.stderr)
                self.assertIn("nebula: error: cannot write", result.stderr)
                self.assertIn("Permission denied", result.stderr)
                folder.chmod(0o700)

    def test_config_needs_a_level_and_what_to_write(self):
        for args in (("config", "show"), ("config", "write", "settings", "--expect=none"),
                     ("config", "write", "--global", "--expect=none"),
                     ("config", "write", "settings", "--global")):
            with self.subTest(args=args):
                self.assertEqual(self.nebula(*args).returncode, 2)

    # --- config: the MCP servers and their tokens (ADR 0022) -------------------

    def show_mcp(self, *level):
        result = self.nebula("config", "mcp", "show", *level)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def set_mcp(self, name, level, expect, server, tokens=None, new=False):
        payload = {"server": server, **({} if tokens is None else {"tokens": tokens})}
        return subprocess.run(
            [sys.executable, CLI, "config", "mcp", "set", *level, f"--expect={expect}", *(["--new"] if new else []), "--", name],
            capture_output=True, text=True, cwd=self.root, env=self.env, input=json.dumps(payload),
        )

    def remove_mcp(self, name, level, expect):
        return self.nebula("config", "mcp", "remove", *level, f"--expect={expect}", "--", name)

    def tokens_text(self, proto=None):
        path = self.mcp_tokens if proto is None else self.mcp_proto_tokens / f"{proto}.env"
        return path.read_text() if path.exists() else ""

    GITHUB = {"type": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"],
              "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": "${NEBULA_MCP_GITHUB}"}}
    LINEAR = {"type": "http", "url": "https://mcp.linear.app/mcp",
              "headers": {"Authorization": "Bearer ${NEBULA_MCP_LINEAR}"}}

    def test_mcp_show_without_servers(self):
        self.assertEqual(self.show_mcp("--global"), {
            "level": "global", "proto": None, "path": str(self.home / ".claude.json"), "sha256": "none",
            "error": None, "committed": None, "servers": [], "tokens_file": str(self.mcp_tokens),
        })

    def test_mcp_set_writes_only_the_servers_of_claude_json_and_the_token_apart(self):
        (self.home / ".claude.json").write_text(json.dumps({"numStartups": 3, "projects": {"/x": {}}}))
        (self.home / ".claude.json").chmod(0o600)
        result = self.set_mcp("github", ["--global"], "none", self.GITHUB, {"NEBULA_MCP_GITHUB": "ghp_secret 1\"$x\\"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("ghp_secret", result.stdout + result.stderr)
        self.assertIn("restart", result.stdout)
        claude = self.claude_config()
        self.assertEqual(claude, {"numStartups": 3, "projects": {"/x": {}}, "mcpServers": {"github": self.GITHUB}})
        self.assertNotIn("ghp_secret", (self.home / ".claude.json").read_text())
        self.assertEqual((self.home / ".claude.json").stat().st_mode & 0o777, 0o600)
        # A file of environment of systemd, readable by dev alone: the value comes back as given.
        self.assertEqual(self.mcp_tokens.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.mcp_tokens.parent.stat().st_mode & 0o777, 0o700)
        self.assertIn('NEBULA_MCP_GITHUB="ghp_secret 1\\"\\$x\\\\"', self.tokens_text())

        shown = self.show_mcp("--global")
        self.assertNotIn("ghp_secret", json.dumps(shown))
        self.assertEqual(shown["sha256"], hashlib.sha256(
            json.dumps({"github": self.GITHUB}, sort_keys=True).encode()).hexdigest())
        self.assertEqual(shown["servers"], [{
            "name": "github", "config": self.GITHUB,
            "variables": [{"name": "NEBULA_MCP_GITHUB", "token": True, "present": True}], "missing": False,
        }])

    def test_mcp_show_tells_a_missing_token(self):
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": {
            "linear": self.LINEAR,
            "local": {"command": "${HOME}/bin/mcp", "args": ["${PORT:-8080}", "${NOPE_UNSET}"]},
        }}))
        servers = {server["name"]: server for server in self.show_mcp("--global")["servers"]}
        self.assertEqual(servers["linear"]["variables"], [{"name": "NEBULA_MCP_LINEAR", "token": True, "present": False}])
        self.assertTrue(servers["linear"]["missing"])
        # A variable of the environment is present; one with a default is never missing.
        self.assertEqual(servers["local"]["variables"], [{"name": "HOME", "token": False, "present": True},
                                                         {"name": "NOPE_UNSET", "token": False, "present": False}])
        self.assertTrue(servers["local"]["missing"])

    def test_mcp_set_replaces_keeps_and_removes_tokens(self):
        self.assertEqual(self.set_mcp("linear", ["--global"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "one"}).returncode, 0)
        digest = self.show_mcp("--global")["sha256"]
        # Without tokens, the one in place stays.
        changed = {**self.LINEAR, "url": "https://mcp.linear.app/sse", "type": "sse"}
        self.assertEqual(self.set_mcp("linear", ["--global"], digest, changed).returncode, 0)
        self.assertIn('NEBULA_MCP_LINEAR="one"', self.tokens_text())
        digest = self.show_mcp("--global")["sha256"]
        self.assertEqual(self.set_mcp("linear", ["--global"], digest, changed, {"NEBULA_MCP_LINEAR": "two"}).returncode, 0)
        self.assertNotIn("one", self.tokens_text())
        self.assertIn('NEBULA_MCP_LINEAR="two"', self.tokens_text())
        digest = self.show_mcp("--global")["sha256"]
        self.assertEqual(self.set_mcp("linear", ["--global"], digest, changed, {"NEBULA_MCP_LINEAR": None}).returncode, 0)
        self.assertNotIn("NEBULA_MCP_LINEAR", self.tokens_text())
        self.assertTrue(self.show_mcp("--global")["servers"][0]["missing"])

    def test_mcp_set_forgets_a_token_no_server_references_any_more(self):
        self.assertEqual(self.set_mcp("linear", ["--global"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "one"}).returncode, 0)
        renamed = {**self.LINEAR, "headers": {"Authorization": "Bearer ${NEBULA_MCP_LINEAR_2}"}}
        result = self.set_mcp("linear", ["--global"], self.show_mcp("--global")["sha256"], renamed,
                              {"NEBULA_MCP_LINEAR_2": "two"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("NEBULA_MCP_LINEAR=", self.tokens_text())
        self.assertIn('NEBULA_MCP_LINEAR_2="two"', self.tokens_text())

    def test_mcp_set_refuses_tokens_it_cannot_keep_apart(self):
        cases = (
            ({"GITHUB_TOKEN": "x"}, "NEBULA_MCP_"),
            ({"NEBULA_MCP_OTHER": "x"}, "not referenced"),
            ({"NEBULA_MCP_GITHUB": "a\nb"}, "new line"),
            ({"NEBULA_MCP_GITHUB": ""}, "empty"),
            ({"NEBULA_MCP_GITHUB": 3}, "string"),
        )
        for tokens, message in cases:
            with self.subTest(tokens=tokens):
                result = self.set_mcp("github", ["--global"], "none", self.GITHUB, tokens)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse((self.home / ".claude.json").exists())
                self.assertFalse(self.mcp_tokens.exists())

    def test_mcp_set_refuses_an_invalid_server(self):
        cases = (
            ("bad name", self.GITHUB, "name"),
            ("github", {"type": "stdio", "command": ""}, "command"),
            ("github", {"type": "stdio", "command": "npx", "args": "-y"}, "args"),
            ("github", {"type": "stdio", "command": "npx", "env": {"A": 1}}, "env"),
            ("github", {"type": "http", "url": "ftp://x"}, "url"),
            ("github", {"type": "http", "url": "https://x", "headers": ["a"]}, "headers"),
            ("github", {"type": "ws", "url": "https://x"}, "type"),
            ("github", [1], "JSON object"),
        )
        for name, server, message in cases:
            with self.subTest(name=name, server=server):
                result = self.set_mcp(name, ["--global"], "none", server)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertFalse((self.home / ".claude.json").exists())
        result = subprocess.run([sys.executable, CLI, "config", "mcp", "set", "--global", "--expect=none", "--", "x"],
                                capture_output=True, text=True, cwd=self.root, env=self.env, input="{nope")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)

    def test_mcp_set_refuses_servers_changed_since_they_were_read(self):
        self.assertEqual(self.set_mcp("github", ["--global"], "none", self.GITHUB).returncode, 0)
        read = self.show_mcp("--global")["sha256"]
        # A change of the rest of ~/.claude.json, as Claude makes all the time, is no change of the servers.
        claude = self.claude_config()
        claude["numStartups"] = 9
        (self.home / ".claude.json").write_text(json.dumps(claude))
        self.assertEqual(self.show_mcp("--global")["sha256"], read)
        claude["mcpServers"]["other"] = self.LINEAR
        (self.home / ".claude.json").write_text(json.dumps(claude))
        for expect in (read, "none"):
            with self.subTest(expect=expect):
                result = self.set_mcp("github", ["--global"], expect, self.GITHUB, {"NEBULA_MCP_GITHUB": "x"})
                self.assertEqual(result.returncode, 3)
                self.assertIn("changed since", result.stderr)
                self.assertFalse(self.mcp_tokens.exists())
        result = self.remove_mcp("github", ["--global"], read)
        self.assertEqual(result.returncode, 3)
        self.assertIn("github", self.claude_config()["mcpServers"])

    def test_mcp_remove_removes_the_server_and_its_tokens(self):
        self.assertEqual(self.set_mcp("github", ["--global"], "none", self.GITHUB, {"NEBULA_MCP_GITHUB": "x"}).returncode, 0)
        self.assertEqual(self.set_mcp("linear", ["--global"], self.show_mcp("--global")["sha256"], self.LINEAR,
                                      {"NEBULA_MCP_LINEAR": "y"}).returncode, 0)
        result = self.remove_mcp("github", ["--global"], self.show_mcp("--global")["sha256"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.claude_config()["mcpServers"]), ["linear"])
        self.assertNotIn("NEBULA_MCP_GITHUB", self.tokens_text())
        self.assertIn("NEBULA_MCP_LINEAR", self.tokens_text())
        result = self.remove_mcp("nope", ["--global"], self.show_mcp("--global")["sha256"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("no MCP server named 'nope'", result.stderr)

    def test_mcp_of_a_proto_is_written_in_its_repository_without_committing(self):
        folder = self.add_repository_proto("shop")
        before = self.proto_commits(folder)
        shown = self.show_mcp("--proto", "shop")
        self.assertEqual((shown["level"], shown["path"], shown["committed"]), ("proto", str(folder / ".mcp.json"), False))
        result = self.set_mcp("linear", ["--proto", "shop"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "secret"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)
        mcp = folder / ".mcp.json"
        # Only the reference goes into the repository: it can be committed.
        self.assertEqual(json.loads(mcp.read_text()), {"mcpServers": {"linear": self.LINEAR}})
        self.assertNotIn("secret", mcp.read_text())
        # Its token goes to the tokens file of the Proto, never to the global one, that every enclosure gets.
        self.assertIn('NEBULA_MCP_LINEAR="secret"', self.tokens_text("shop"))
        self.assertNotIn("NEBULA_MCP_LINEAR", self.tokens_text())
        self.assertEqual(self.proto_commits(folder), before)
        self.assertFalse((self.home / ".claude.json").exists())
        self.assertNotIn("secret", (folder / ".claude/settings.local.json").read_text())
        shown = self.show_mcp("--proto", "shop")
        self.assertEqual(shown["sha256"], self.sha256(mcp))
        self.assertFalse(shown["committed"])
        self.commit_proto(folder, "MCP")
        self.assertTrue(self.show_mcp("--proto", "shop")["committed"])

        # Each level keeps its own tokens: the global one of the same name stays when the server of the Proto goes.
        self.assertEqual(self.set_mcp("linear", ["--global"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "global"}).returncode, 0)
        self.assertIn('NEBULA_MCP_LINEAR="secret"', self.tokens_text("shop"))
        self.assertEqual(self.remove_mcp("linear", ["--proto", "shop"], self.sha256(mcp)).returncode, 0)
        self.assertEqual(json.loads(mcp.read_text()), {"mcpServers": {}})
        self.assertNotIn("NEBULA_MCP_LINEAR", self.tokens_text("shop"))
        self.assertIn('NEBULA_MCP_LINEAR="global"', self.tokens_text())

    def test_mcp_tokens_of_a_proto_are_its_own_readable_by_dev_alone(self):
        self.add_repository_proto("shop")
        self.add_repository_proto("blog")
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "shop"}).returncode, 0)
        self.assertEqual(self.set_mcp("linear", ["--proto", "blog"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "blog"}).returncode, 0)
        path = self.mcp_proto_tokens / "shop.env"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertIn('NEBULA_MCP_LINEAR="shop"', self.tokens_text("shop"))
        self.assertIn('NEBULA_MCP_LINEAR="blog"', self.tokens_text("blog"))
        self.assertFalse(self.mcp_tokens.exists())
        shown = self.show_mcp("--proto", "shop")
        self.assertEqual(shown["tokens_file"], str(path))
        self.assertFalse(shown["servers"][0]["missing"])

    def test_mcp_of_a_proto_finds_a_global_token_its_enclosure_gets_too(self):
        self.add_repository_proto("shop")
        self.assertEqual(self.set_mcp("linear", ["--global"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "x"}).returncode, 0)
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], "none", self.LINEAR).returncode, 0)
        self.assertFalse(self.show_mcp("--proto", "shop")["servers"][0]["missing"])
        # A global server never finds the token of a Proto: the Nursery has the global tokens alone.
        self.assertEqual(self.remove_mcp("linear", ["--global"], self.show_mcp("--global")["sha256"]).returncode, 0)
        self.assertTrue(self.show_mcp("--proto", "shop")["servers"][0]["missing"])
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], self.sha256(self.protos / "shop/.mcp.json"), self.LINEAR,
                                      {"NEBULA_MCP_LINEAR": "y"}).returncode, 0)
        self.assertEqual(self.set_mcp("linear", ["--global"], self.show_mcp("--global")["sha256"], self.LINEAR).returncode, 0)
        self.assertTrue(self.show_mcp("--global")["servers"][0]["missing"])

    def test_mcp_set_new_refuses_a_server_that_exists(self):
        self.assertEqual(self.set_mcp("github", ["--global"], "none", self.GITHUB, new=True).returncode, 0)
        result = self.set_mcp("github", ["--global"], self.show_mcp("--global")["sha256"], self.LINEAR,
                              {"NEBULA_MCP_LINEAR": "x"}, new=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("already", result.stderr)
        self.assertEqual(self.claude_config()["mcpServers"], {"github": self.GITHUB})
        self.assertFalse(self.mcp_tokens.exists())

    def test_mcp_of_a_proto_is_approved_for_its_session_and_no_longer_once_removed(self):
        folder = self.add_repository_proto("shop")
        local = folder / ".claude/settings.local.json"
        local.parent.mkdir()
        local.write_text(json.dumps({"enabledMcpjsonServers": ["other"], "model": "opus"}))
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], "none", self.LINEAR).returncode, 0)
        # Claude Code loads a server of a .mcp.json once approved in an untracked settings.local.json of a
        # trusted folder: its session, headless, cannot ask.
        self.assertEqual(json.loads(local.read_text()), {"enabledMcpjsonServers": ["other", "linear"], "model": "opus"})
        mcp = folder / ".mcp.json"
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], self.sha256(mcp), self.LINEAR).returncode, 0)
        self.assertEqual(json.loads(local.read_text())["enabledMcpjsonServers"], ["other", "linear"])
        # Untracked for good, without touching a file of the repository: git never offers to commit it.
        ignored = subprocess.run(["git", "-C", str(folder), "check-ignore", "--quiet", ".claude/settings.local.json"])
        self.assertEqual(ignored.returncode, 0)
        self.assertEqual(subprocess.run(["git", "-C", str(folder), "status", "--porcelain", "--", ".claude"],
                                        capture_output=True, text=True).stdout, "")
        self.assertEqual(self.remove_mcp("linear", ["--proto", "shop"], self.sha256(mcp)).returncode, 0)
        self.assertEqual(json.loads(local.read_text())["enabledMcpjsonServers"], ["other"])
        exclude = (folder / ".git/info/exclude").read_text().splitlines()
        self.assertEqual(exclude.count("/.claude/settings.local.json"), 1)

    def test_mcp_of_a_proto_refuses_settings_local_it_cannot_read(self):
        folder = self.add_repository_proto("shop")
        (folder / ".claude").mkdir()
        (folder / ".claude/settings.local.json").write_text("{nope")
        result = self.set_mcp("linear", ["--proto", "shop"], "none", self.LINEAR)
        self.assertEqual(result.returncode, 1)
        self.assertIn("settings.local.json", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((folder / ".mcp.json").exists())

    def test_mcp_of_a_proto_keeps_the_rest_of_its_file_and_tells_one_unreadable(self):
        folder = self.add_repository_proto("shop")
        mcp = folder / ".mcp.json"
        mcp.write_text('{"mcpServers": {}, "other": 1}\n')
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], self.sha256(mcp), self.LINEAR).returncode, 0)
        self.assertEqual(json.loads(mcp.read_text()), {"mcpServers": {"linear": self.LINEAR}, "other": 1})
        mcp.write_text("{nope")
        shown = self.show_mcp("--proto", "shop")
        self.assertIsNotNone(shown["error"])
        self.assertEqual(shown["servers"], [])
        result = self.set_mcp("linear", ["--proto", "shop"], self.sha256(mcp), self.LINEAR)
        self.assertEqual(result.returncode, 1)
        self.assertIn("JSON", result.stderr)
        self.assertEqual(mcp.read_text(), "{nope")

    def test_mcp_refuses_a_file_reached_through_a_link(self):
        target = self.root / "elsewhere.json"
        target.write_text("{}")
        (self.home / ".claude.json").symlink_to(target)
        self.assertIn("symbolic link", self.nebula("config", "mcp", "show", "--global").stderr)
        result = self.set_mcp("github", ["--global"], "none", self.GITHUB)
        self.assertEqual(result.returncode, 1)
        self.assertIn("symbolic link", result.stderr)
        self.assertEqual(target.read_text(), "{}")

    def test_deleting_a_proto_forgets_its_tokens(self):
        folder = self.add_repository_proto("shop")
        self.assertEqual(self.set_mcp("linear", ["--proto", "shop"], "none", self.LINEAR, {"NEBULA_MCP_LINEAR": "x"}).returncode, 0)
        self.assertEqual(self.set_mcp("github", ["--global"], "none", self.GITHUB, {"NEBULA_MCP_GITHUB": "y"}).returncode, 0)
        result = self.delete("shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(folder.exists())
        # A Proto of the same name created later never finds them.
        self.assertFalse((self.mcp_proto_tokens / "shop.env").exists())
        self.assertIn("NEBULA_MCP_GITHUB", self.tokens_text())

    def test_mcp_needs_a_level_a_name_and_what_it_expects(self):
        for args in (("config", "mcp", "show"), ("config", "mcp", "set", "--global", "--", "x"),
                     ("config", "mcp", "remove", "--expect=none", "--", "x"),
                     ("config", "mcp", "remove", "--global", "--expect=none")):
            with self.subTest(args=args):
                self.assertEqual(self.nebula(*args).returncode, 2)

    # --- config plugin ---------------------------------------------------------

    MARKETPLACES = {
        "mattpocock/skills": {"name": "mattpocock", "plugins": {
            "mattpocock-skills": {"description": "Skills of Matt", "version": "1.3.0", "skills": ["tdd", "grilling"]},
        }},
        "acme/tools": {"name": "acme", "plugins": {
            "lint": {"description": "Lints", "version": "0.1.0", "skills": []},
        }},
    }

    def plugin(self, *args):
        return self.nebula("config", "plugin", *args, FAKE_CLAUDE_MARKETPLACES=json.dumps(self.MARKETPLACES))

    def show_plugins(self, *level):
        result = self.plugin("show", *level)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def plugin_calls(self):
        if not self.claude_calls.exists():
            return []
        calls = [json.loads(line) for line in self.claude_calls.read_text().splitlines()]
        return [call for call in calls if call["args"][:1] == ["plugin"]]

    def changing_calls(self):
        """The calls of claude plugin that change something: never the lists."""
        return [call["args"] for call in self.plugin_calls() if "list" not in call["args"]]

    def test_plugin_show_without_plugins(self):
        self.assertEqual(self.show_plugins("--global"), {
            "level": "global", "proto": None, "settings": str(self.home / ".claude/settings.json"), "committed": None,
            "error": None, "marketplaces": [], "plugins": [], "available": [],
        })

    def test_plugin_marketplace_add_runs_claude_from_the_home_of_dev_over_https(self):
        result = self.plugin("marketplace", "add", "--global", "--", "https://github.com/mattpocock/skills")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("restart", result.stdout)
        call = self.plugin_calls()[0]
        self.assertEqual(call["args"], ["plugin", "marketplace", "add", "--scope=user", "--", "mattpocock/skills"])
        self.assertEqual(call["cwd"], str(self.home.resolve()))
        # No SSH key on the server: git clones GitHub over HTTPS, with a token of the GitHub App that reads, asked
        self.assertIn(["url.https://github.com/.insteadOf", "git@github.com:"], call["git_config"])
        # by its credential helper of nebula alone (ADR 0028), for a single repository: none is in its environment.
        helpers = [value for key, value in call["git_config"] if key == "credential.https://github.com.helper"]
        self.assertEqual(helpers[0], "")
        self.assertTrue(helpers[1].endswith(" github credential"), helpers)
        self.assertIn(["credential.https://github.com.useHttpPath", "true"], call["git_config"])
        self.assertIsNone(call["gh_token"])
        self.assertEqual(self.github.token_requests(), [])
        shown = self.show_plugins("--global")
        self.assertEqual(shown["marketplaces"], [{
            "name": "mattpocock", "source": {"source": "github", "repo": "mattpocock/skills"},
            "repository": "mattpocock/skills", "ref": None,
        }])
        self.assertEqual(shown["available"], [{
            "id": "mattpocock-skills@mattpocock", "name": "mattpocock-skills", "marketplace": "mattpocock",
            "description": "Skills of Matt", "version": "1.3.0", "skills": ["grilling", "tdd"], "duplicates": [],
        }])

    def test_plugin_marketplace_add_pins_a_ref(self):
        for address, ref in (("mattpocock/skills", "v1.3.0"), ("https://github.com/acme/tools/tree/main", None)):
            with self.subTest(address=address):
                args = ["marketplace", "add", "--global", *([f"--ref={ref}"] if ref else []), "--", address]
                self.assertEqual(self.plugin(*args).returncode, 0)
        self.assertEqual(self.changing_calls(), [
            ["plugin", "marketplace", "add", "--scope=user", "--", "mattpocock/skills#v1.3.0"],
            ["plugin", "marketplace", "add", "--scope=user", "--", "acme/tools#main"],
        ])
        self.assertEqual([(entry["name"], entry["ref"]) for entry in self.show_plugins("--global")["marketplaces"]],
                         [("acme", "main"), ("mattpocock", "v1.3.0")])

    def test_plugin_marketplace_add_refuses_what_is_no_repository_of_github(self):
        for args, message in (
            (["--", "not an address"], "not an address of GitHub"),
            (["--", "https://github.com/acme/tools/tree/main/plugins"], "a whole repository"),
            (["--ref=v1", "--", "https://github.com/acme/tools/tree/main"], "give the ref once"),
            (["--ref=-x", "--", "acme/tools"], "invalid ref"),
            (["--ref=a b", "--", "acme/tools"], "invalid ref"),
        ):
            with self.subTest(args=args):
                result = self.plugin("marketplace", "add", "--global", *args)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
        self.assertEqual(self.plugin_calls(), [])

    def test_plugin_install_globally_tells_its_skills_already_copied(self):
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        (self.skills / "tdd").mkdir(parents=True)
        (self.skills / "tdd/SKILL.md").write_text("---\nname: tdd\n---\n")
        self.assertEqual(self.show_plugins("--global")["available"][0]["duplicates"], ["tdd"])
        result = self.plugin("install", "--global", "--", "mattpocock-skills@mattpocock")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("restart", result.stdout)
        self.assertEqual(self.changing_calls()[-1], ["plugin", "install", "--scope=user", "--", "mattpocock-skills@mattpocock"])
        shown = self.show_plugins("--global")
        self.assertEqual(shown["plugins"], [{
            "id": "mattpocock-skills@mattpocock", "name": "mattpocock-skills", "marketplace": "mattpocock",
            "version": "1.3.0", "available_version": "1.3.0", "enabled": True, "skills": ["grilling", "tdd"],
            "duplicates": ["tdd"],
        }])
        self.assertEqual(shown["available"], [])

    def marketplace_catalog(self, name="mattpocock"):
        """The marketplace.json of the clone of a marketplace on the server, as claude plugin keeps it."""
        return self.home / ".claude/plugins/marketplaces" / name / ".claude-plugin/marketplace.json"

    def test_plugin_show_gives_the_version_its_marketplace_offers(self):
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        self.plugin("install", "--global", "--", "mattpocock-skills@mattpocock")
        # The marketplace was cloned again since (claude plugin marketplace update): it offers 1.3.1.
        path = self.marketplace_catalog()
        catalog = json.loads(path.read_text())
        catalog["plugins"][0]["version"] = "1.3.1"
        path.write_text(json.dumps(catalog))
        plugin = self.show_plugins("--global")["plugins"][0]
        self.assertEqual((plugin["version"], plugin["available_version"]), ("1.3.0", "1.3.1"))
        # Nothing reached GitHub to tell it: the clone on the server is read as it is.
        self.assertEqual([call["args"][1:3] for call in self.plugin_calls()][-2:], [["list", "--json"], ["marketplace", "list"]])

    def test_plugin_show_reads_the_version_of_its_plugin_json_when_the_marketplace_gives_none(self):
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        self.plugin("install", "--global", "--", "mattpocock-skills@mattpocock")
        path = self.marketplace_catalog()
        catalog = json.loads(path.read_text())
        del catalog["plugins"][0]["version"]
        path.write_text(json.dumps(catalog))
        manifest = path.parent.parent / "plugins/mattpocock-skills/.claude-plugin/plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "mattpocock-skills", "version": "2.0.0"}))
        self.assertEqual(self.show_plugins("--global")["plugins"][0]["available_version"], "2.0.0")

    def test_plugin_show_gives_no_available_version_when_unknown(self):
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        self.plugin("install", "--global", "--", "mattpocock-skills@mattpocock")
        path = self.marketplace_catalog()
        for broken in (json.dumps({"name": "mattpocock", "plugins": [{"name": "mattpocock-skills", "source": "./plugins/mattpocock-skills"}]}),
                       json.dumps({"name": "mattpocock", "plugins": [{"name": "mattpocock-skills", "source": "../../elsewhere"}]}),
                       "not json", None):
            with self.subTest(catalog=broken):
                if broken is None:
                    path.unlink()
                else:
                    path.write_text(broken)
                self.assertIsNone(self.show_plugins("--global")["plugins"][0]["available_version"])

    def test_plugin_global_tells_its_skills_copied_on_a_proto(self):
        folder = self.add_proto("shop")
        (folder / ".claude/skills/grilling").mkdir(parents=True)
        (folder / ".claude/skills/grilling/SKILL.md").write_text("---\nname: grilling\n---\n")
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        self.assertEqual(self.show_plugins("--global")["available"][0]["duplicates"], ["grilling"])

    def test_plugin_enable_disable_update_and_uninstall_at_its_scope(self):
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        self.plugin("install", "--global", "--", "mattpocock-skills@mattpocock")
        for action, enabled in (("disable", False), ("enable", True), ("update", True)):
            with self.subTest(action=action):
                result = self.plugin(action, "--global", "--", "mattpocock-skills@mattpocock")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.changing_calls()[-1], ["plugin", action, "--scope=user", "--", "mattpocock-skills@mattpocock"])
                self.assertEqual(self.show_plugins("--global")["plugins"][0]["enabled"], enabled)
        self.assertEqual(self.plugin("uninstall", "--global", "--", "mattpocock-skills@mattpocock").returncode, 0)
        self.assertEqual(self.changing_calls()[-1], ["plugin", "uninstall", "--scope=user", "--", "mattpocock-skills@mattpocock"])
        self.assertEqual(self.show_plugins("--global")["plugins"], [])

    def test_plugin_of_a_proto_runs_in_its_folder_at_the_project_scope_without_committing(self):
        folder = self.add_proto("shop")
        subprocess.run(["git", "init", "--quiet", str(folder)], check=True)
        self.add_proto("blog")
        (self.skills / "grilling").mkdir(parents=True)
        (self.skills / "grilling/SKILL.md").write_text("---\nname: grilling\n---\n")
        (folder / ".claude/skills/tdd").mkdir(parents=True)
        (folder / ".claude/skills/tdd/SKILL.md").write_text("---\nname: tdd\n---\n")
        for args in (["marketplace", "add", "--proto=shop", "--", "mattpocock/skills"],
                     ["install", "--proto=shop", "--", "mattpocock-skills@mattpocock"]):
            result = self.plugin(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("not committed", result.stdout)
        self.assertEqual(self.changing_calls(), [
            ["plugin", "marketplace", "add", "--scope=project", "--", "mattpocock/skills"],
            ["plugin", "install", "--scope=project", "--", "mattpocock-skills@mattpocock"],
        ])
        self.assertEqual({call["cwd"] for call in self.plugin_calls()}, {str(folder.resolve())})
        settings = json.loads((folder / ".claude/settings.json").read_text())
        self.assertEqual(settings["enabledPlugins"], {"mattpocock-skills@mattpocock": True})
        status = subprocess.run(["git", "-C", str(folder), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(status.strip(), "?? .claude/")
        shown = self.show_plugins("--proto=shop")
        self.assertEqual((shown["level"], shown["proto"], shown["committed"]), ("proto", "shop", False))
        self.assertEqual(shown["settings"], str(folder / ".claude/settings.json"))
        self.assertEqual([entry["name"] for entry in shown["marketplaces"]], ["mattpocock"])
        # The global Skills and those of the Proto: both seen by its session, beside those of the plugin.
        self.assertEqual(shown["plugins"][0]["duplicates"], ["grilling", "tdd"])
        # Neither the global level nor another Proto has it.
        self.assertEqual(self.show_plugins("--global")["plugins"], [])
        self.assertEqual(self.show_plugins("--global")["marketplaces"], [])
        self.assertEqual(self.show_plugins("--proto=blog")["plugins"], [])
        self.assertEqual(self.plugin("disable", "--proto=shop", "--", "mattpocock-skills@mattpocock").returncode, 0)
        self.assertEqual(self.changing_calls()[-1], ["plugin", "disable", "--scope=project", "--", "mattpocock-skills@mattpocock"])

    def test_plugin_marketplace_remove(self):
        self.plugin("marketplace", "add", "--global", "--", "mattpocock/skills")
        self.plugin("install", "--global", "--", "mattpocock-skills@mattpocock")
        result = self.plugin("marketplace", "remove", "--global", "--", "mattpocock")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.changing_calls()[-1], ["plugin", "marketplace", "remove", "--", "mattpocock"])
        shown = self.show_plugins("--global")
        self.assertEqual((shown["marketplaces"], shown["plugins"]), ([], []))

    def test_plugin_refuses_names_claude_would_misread_without_running_it(self):
        for action, name in (("install", "mattpocock-skills"), ("install", "-x@y"), ("enable", "a@b c"),
                             ("uninstall", "a@b;rm -rf ~"), ("update", "a@"), ("marketplace remove", "-all"),
                             ("marketplace remove", "a/b")):
            with self.subTest(action=action, name=name):
                result = self.plugin(*action.split(), "--global", "--", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn("invalid", result.stderr)
        self.assertEqual(self.plugin_calls(), [])

    def test_plugin_tells_why_claude_failed(self):
        result = self.nebula("config", "plugin", "install", "--global", "--", "nothing@nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not found in any configured marketplace", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        result = self.nebula("config", "plugin", "show", "--global", FAKE_CLAUDE_PLUGIN_FAILS="Claude is down")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Claude is down", json.loads(result.stdout)["error"])

    def test_plugin_refuses_a_settings_file_reached_through_a_link(self):
        folder = self.add_proto("shop")
        (self.root / "elsewhere").mkdir()
        (folder / ".claude").symlink_to(self.root / "elsewhere")
        result = self.plugin("install", "--proto=shop", "--", "mattpocock-skills@mattpocock")
        self.assertEqual(result.returncode, 1)
        self.assertIn("symbolic link", result.stderr)
        self.assertEqual(self.plugin_calls(), [])
        self.assertEqual(self.plugin("show", "--proto=nothing").returncode, 1)

    # --- the routes of Traefik (ADR 0031) -------------------------------------------

    def preview_labels(self, subdomain, proto="shop", port=80):
        return {"traefik.enable": "true", "traefik.docker.network": f"proto-{proto}",
                f"traefik.http.routers.{subdomain}.rule": f"Host(`{subdomain}.{DOMAIN}`)",
                f"traefik.http.routers.{subdomain}.service": subdomain,
                f"traefik.http.services.{subdomain}.loadbalancer.server.port": str(port)}

    def test_refuses_a_route_of_traefik_that_is_not_that_of_a_preview(self):
        self.add_compose_proto("shop")
        router = "traefik.http.routers.x"
        refused = {
            "the Observatory": {f"{router}.rule": f"Host(`nebula.{DOMAIN}`)", f"{router}.entrypoints": "websecure"},
            "the code-server of another Proto": {f"{router}.rule": f"Host(`code.{DOMAIN}`) && PathPrefix(`/blog/`)"},
            "the entry point of the Devices": {**self.preview_labels("shop"),
                                               "traefik.http.routers.shop.entrypoints": "websecure"},
            "a middleware": {**self.preview_labels("shop"), "traefik.http.routers.shop.middlewares": "strip@docker"},
            "a reserved subdomain": self.preview_labels("code"),
            "the network of another Proto": {**self.preview_labels("shop"), "traefik.docker.network": "proto-blog"},
            "a key in capitals": {"Traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"},
            "labels as a list": [f"{router}.rule=Host(`nebula.{DOMAIN}`)"],
        }
        for case, labels in refused.items():
            with self.subTest(case=case):
                self.log.write_text("")
                result = self.start_with(web={"image": "nginx", "labels": labels})
                self.assert_launch_refused(
                    result, "\n  web: labels: declares a route of Traefik that is not that of a Preview (",
                    "remove the labels traefik.*: nebula proto expose serves a service as a Preview")
                self.assertNotIn("Privileged Proto", result.stderr)

    def test_lets_the_labels_of_a_preview_through(self):
        self.add_compose_proto("shop")
        for labels in (self.preview_labels("shop"), self.preview_labels("shop-api", port=8000), {"org.acme.team": "web"},
                       [f"{key}={value}" for key, value in self.preview_labels("store").items()]):
            with self.subTest(labels=labels):
                result = self.start_with(web={"image": "nginx", "labels": labels})
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_refuses_the_subdomain_of_another_proto_in_a_route_of_traefik(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.expose("blog", "api", "--port", "8000", "--subdomain", "blog-api")
        for subdomain, owner in (("blog", "the name of the Proto blog, kept for its first Preview"),
                                 ("blog-api", f"the subdomain of a Preview of blog: blog-api.{DOMAIN}")):
            with self.subTest(subdomain=subdomain):
                self.log.write_text("")
                result = self.start_with(web={"image": "nginx", "labels": self.preview_labels(subdomain)})
                self.assert_launch_refused(result, f"web: labels: routes {subdomain}.{DOMAIN}, {owner}; ")

    def test_refuses_to_expose_a_proto_with_a_route_of_traefik_and_writes_activity(self):
        self.add_compose_proto("shop")
        self.open_activity()
        labels = {"traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"}
        result = self.expose("shop", "web", "--port", "80",
                             config=self.guarded_config(web={"image": "nginx", "labels": labels}))
        self.assert_launch_refused(result, "web: labels: declares a route of Traefik")
        self.assertFalse((self.protos / "shop" / "compose.override.yml").exists())
        entries = self.activity_entries()
        self.assertEqual([(entry["action"], entry["service"], entry["result"]) for entry in entries],
                         [("expose", "web", "failed")])
        self.assertIn("web: labels: declares a route of Traefik", entries[0]["error"])

    def test_refuses_a_route_of_traefik_to_a_privileged_proto_too(self):
        self.add_compose_proto("shop")
        self.privileged("grant", "shop")
        labels = {"traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"}
        result = self.start_with(web={"image": "nginx", "privileged": True, "labels": labels})
        self.assert_launch_refused(result, "web: labels: declares a route of Traefik")
        self.assertNotIn("web: privileged", result.stderr)
        self.assertNotIn("nebula privileged request", result.stderr)
        result = self.start_with(web={"image": "nginx", "privileged": True, "labels": self.preview_labels("shop")})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_migrate_reports_a_route_of_traefik(self):
        lab = self.add_compose_proto("lab")
        (lab / "fake-compose.json").write_text(self.guarded_config(
            "lab", web={"image": "nginx", "labels": {"traefik.http.routers.x.rule": f"Host(`nebula.{DOMAIN}`)"}}))
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        start = lines.index("The guard would refuse the compose file of lab at its next launch by nebula; fix each line:")
        self.assertEqual(lines[start + 1].split(": ")[:2], ["  web", "labels"])

    def test_plugin_needs_a_level_and_a_name(self):
        for args in (("config", "plugin", "show"), ("config", "plugin", "install", "--", "a@b"),
                     ("config", "plugin", "install", "--global"), ("config", "plugin", "marketplace", "add", "--global")):
            with self.subTest(args=args):
                self.assertEqual(self.nebula(*args).returncode, 2)

    # --- the Privileged Protos (ADR 0030) ------------------------------------------

    def privileged(self, *args, **env):
        return self.nebula("privileged", *args, **env)

    def privileged_state(self):
        result = self.privileged("list", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def privileged_entries(self):
        db = sqlite3.connect(self.activity)
        rows = db.execute("SELECT action, proto, service, origin, result, error, reason FROM activity ORDER BY id").fetchall()
        db.close()
        return rows

    def test_privileged_request_notes_the_proto_its_reason_and_its_origin(self):
        self.add_compose_proto("shop")
        self.open_activity()
        result = self.privileged("request", "shop", "--reason", "it runs Docker in Docker")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Observatory", result.stdout)
        state = self.privileged_state()
        self.assertEqual(state["privileged"], [])
        [request] = state["requests"]
        self.assertEqual({key: request[key] for key in ("proto", "reason", "origin")},
                         {"proto": "shop", "reason": "it runs Docker in Docker", "origin": "cli"})
        self.assertRegex(request["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        # Asked from a terminal: nebula writes it in Activity itself, with its reason.
        self.assertEqual(self.privileged_entries(),
                         [("privileged-request", "shop", None, "cli", "succeeded", None, "it runs Docker in Docker")])
        # A new request replaces the one before.
        self.privileged("request", "--origin=nursery", "--reason=the host network", "--", "shop")
        [request] = self.privileged_state()["requests"]
        self.assertEqual((request["reason"], request["origin"]), ("the host network", "nursery"))
        # The warden writes what an enclosure asks for itself.
        self.assertEqual(len(self.privileged_entries()), 1)

    def test_privileged_request_refuses_an_unknown_proto_a_reason_it_cannot_keep_and_a_privileged_proto(self):
        self.add_compose_proto("shop")
        self.open_activity()
        for args, says in ((("request", "blog", "--reason", "why"), "no Proto named 'blog'"),
                           (("request", "shop", "--reason", "  "), "give the reason"),
                           (("request", "shop", "--reason", "x" * 501), "500 characters"),
                           (("request", "shop", "--reason", "two\nlines"), "one line")):
            with self.subTest(args=args):
                result = self.privileged(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(says, result.stderr)
        self.assertEqual(self.privileged_state()["requests"], [])
        self.assertEqual(self.privileged("request", "shop").returncode, 2)
        self.privileged("grant", "shop")
        result = self.privileged("request", "shop", "--reason", "why")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop is already a Privileged Proto", result.stderr)
        self.assertEqual([entry[:5] for entry in self.privileged_entries()][-1],
                         ("privileged-request", "shop", None, "cli", "failed"))

    def test_privileged_approve_makes_the_proto_privileged_and_deny_drops_the_request(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.privileged("request", "shop", "--reason", "Docker in Docker")
        self.privileged("request", "blog", "--reason", "the host network")
        self.open_activity()
        self.assertEqual(self.privileged("approve", "shop").returncode, 0)
        self.assertEqual(self.privileged("deny", "blog").returncode, 0)
        state = self.privileged_state()
        self.assertEqual(state["requests"], [])
        [privileged] = state["privileged"]
        self.assertEqual((privileged["proto"], privileged["reason"]), ("shop", "Docker in Docker"))
        self.assertEqual(self.privileged_entries(), [
            ("privileged-approve", "shop", None, "cli", "succeeded", None, "Docker in Docker"),
            ("privileged-deny", "blog", None, "cli", "succeeded", None, "the host network"),
        ])
        for verb in ("approve", "deny"):
            with self.subTest(verb=verb):
                result = self.privileged(verb, "blog")
                self.assertEqual(result.returncode, 1)
                self.assertIn("no request to make blog a Privileged Proto", result.stderr)

    def test_privileged_grant_without_a_request_and_revoke_removes_the_containers_it_made(self):
        self.add_compose_proto("shop")
        self.privileged("request", "shop", "--reason", "Docker in Docker")
        self.assertEqual(self.privileged("grant", "shop").returncode, 0)
        state = self.privileged_state()
        self.assertEqual(([entry["proto"] for entry in state["privileged"]], state["requests"]), (["shop"], []))
        self.assertIn("already a Privileged Proto", self.privileged("grant", "shop").stderr)
        self.log.write_text("")
        result = self.privileged("revoke", "shop", FAKE_CONTAINERS="c1\nc2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.privileged_state()["privileged"], [])
        calls = [call.split(" @ ")[0] for call in self.calls()]
        self.assertIn("docker container ls --all --quiet --filter label=com.docker.compose.project=shop", calls)
        self.assertIn("docker container rm --force c1 c2", calls)
        self.assertIn("start it again", result.stdout)
        result = self.privileged("revoke", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop is not a Privileged Proto", result.stderr)

    def test_privileged_revoke_says_so_when_it_cannot_remove_the_containers(self):
        self.add_compose_proto("shop")
        self.privileged("grant", "shop")
        result = self.privileged("revoke", "shop", FAKE_CONTAINERS="c1", FAKE_DOCKER_RM_FAILS="the daemon is down")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the daemon is down", result.stderr)
        # Revoked all the same: no new container gets the rights of a Privileged Proto.
        self.assertEqual(self.privileged_state()["privileged"], [])

    def test_privileged_actions_of_the_observatory_or_of_an_enclosure_are_not_written_twice(self):
        self.add_compose_proto("shop")
        self.open_activity()
        for origin in ("observatory", "session", "nursery"):
            self.privileged("request", f"--origin={origin}", "--reason", "why", "--", "shop")
        self.privileged("grant", "--origin=observatory", "--", "shop")
        self.privileged("revoke", "--origin=observatory", "--", "shop")
        self.assertEqual(self.privileged_entries(), [])

    def test_privileged_list_prints_the_privileged_protos_and_the_requests(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.assertIn("No Privileged Proto", self.privileged("list").stdout)
        self.privileged("grant", "shop")
        self.privileged("request", "blog", "--origin=session", "--reason", "the host network")
        output = self.privileged("list").stdout
        self.assertIn("shop", output)
        self.assertIn("blog, asked by session", output)
        self.assertIn("the host network", output)

    def test_proto_list_and_show_tell_whether_a_proto_is_privileged_and_its_request(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.privileged("grant", "shop")
        self.privileged("request", "blog", "--origin=nursery", "--reason", "the host network")
        protos = {proto["name"]: proto for proto in json.loads(self.nebula("proto", "list", "--json").stdout)["protos"]}
        self.assertEqual((protos["shop"]["privileged"], protos["shop"]["privileged_request"]), (True, None))
        self.assertEqual(protos["blog"]["privileged"], False)
        self.assertEqual({key: protos["blog"]["privileged_request"][key] for key in ("reason", "origin")},
                         {"reason": "the host network", "origin": "nursery"})
        shown = json.loads(self.nebula("proto", "show", "shop", "--json").stdout)
        self.assertTrue(shown["privileged"])
        self.assertIn("Privileged Proto", self.nebula("proto", "show", "shop").stdout)

    def test_the_guard_lets_a_privileged_proto_launch_its_compose_file_until_revoked(self):
        self.add_compose_proto("shop")
        privileged = {"image": "docker:dind", "privileged": True,
                      "volumes": [self.bind("/var/run/docker.sock", "/var/run/docker.sock")]}
        refused = self.start_with(web=privileged)
        self.assert_launch_refused(refused, "web: privileged: ")
        self.assertIn("nebula privileged request shop --reason", refused.stderr)
        self.privileged("grant", "shop")
        socket = self.runtime / "nebula-warden" / "shop" / "docker.sock"
        self.log.write_text("")
        result = self.start_with(web=privileged)
        self.assertEqual(result.returncode, 0, result.stderr)
        # Through the warden, which runs out of userns-remap what Docker refuses in it (ADR 0030).
        self.assertTrue([call for call in self.raw_calls() if " up " in call and call.endswith(f" via unix://{socket}")],
                        self.raw_calls())
        self.privileged("revoke", "shop")
        self.log.write_text("")
        self.assert_launch_refused(self.start_with(web=privileged), "web: privileged: ")

    def test_a_privileged_proto_is_never_launched_without_the_warden(self):
        self.add_compose_proto("shop", warden=False)
        self.privileged("grant", "shop")
        result = self.start_with(web={"image": "docker:dind", "privileged": True})
        self.assertEqual(result.returncode, 1)
        self.assertIn("is nebula-warden running", result.stderr)
        self.assertEqual([call for call in self.compose_calls() if " up " in call], [])

    def test_the_guard_keeps_a_privileged_proto_to_its_own_project(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.privileged("grant", "shop")
        result = self.start_with(name="blog", web={"image": "nginx"})
        self.assertEqual(result.returncode, COMPOSE_REFUSED_STATUS)
        self.assertIn("names the project after the Proto blog", result.stderr)

    def test_migrate_reports_no_compose_file_of_a_privileged_proto(self):
        lab = self.add_compose_proto("lab")
        (lab / "fake-compose.json").write_text(self.guarded_config("lab", web={"image": "nginx", "privileged": True}))
        self.privileged("grant", "lab")
        result = self.migrate()
        self.assertIn("The guard would refuse no compose file of a Proto", result.stdout)

    def test_a_deleted_proto_leaves_no_privilege_to_a_proto_of_its_name(self):
        self.add_compose_proto("shop")
        self.add_compose_proto("blog")
        self.privileged("grant", "shop")
        self.privileged("request", "blog", "--reason", "why")
        self.assertEqual(self.nebula("proto", "delete", "shop").returncode, 0)
        self.assertEqual(self.nebula("proto", "delete", "blog").returncode, 0)
        self.assertEqual(self.privileged_state(), {"privileged": [], "requests": []})
        # Left behind by hand: a new Proto of that name starts without it.
        self.privileged_file.write_text(json.dumps({"privileged": {"demo": {"since": "2026-01-01T00:00:00Z", "reason": None}},
                                               "requests": {}}))
        self.assertEqual(self.nebula("proto", "create", "--local", "demo").returncode, 0)
        self.assertEqual(self.privileged_state()["privileged"], [])

    def test_privileged_refuses_a_state_file_it_cannot_read(self):
        self.add_compose_proto("shop")
        self.privileged_file.parent.mkdir(parents=True, exist_ok=True)
        self.privileged_file.write_text("[]")
        result = self.privileged("grant", "shop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read the Privileged Protos", result.stderr)

    # --- configuration --------------------------------------------------------

    def test_fails_clearly_without_its_configuration(self):
        result = self.nebula("proto", "list", NEBULA_CONFIG=str(self.root / "missing.conf"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing.conf", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    # --- proto env: the variables of a Proto ------------------------------------

    def proto_env(self, *args, input=None, **env):
        return subprocess.run([sys.executable, CLI, "proto", "env", *args], capture_output=True, text=True, cwd=self.root,
                              env={**self.env, **env}, input=input)

    def env_shown(self, proto="shop"):
        result = self.proto_env("show", proto, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def reveal(self, name, proto="shop"):
        result = self.proto_env("reveal", proto, name)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout[:-1]

    def env_entries(self):
        db = sqlite3.connect(self.activity)
        rows = db.execute("SELECT action, proto, origin, result, error, variable FROM activity ORDER BY id").fetchall()
        db.close()
        return rows

    ENV_TEXT = textwrap.dedent("""\
        # The database
        DATABASE_URL=postgres://app@db:5432/app  # its address
        export API_KEY='sk $ secret'
        GREETING="hello \\"world\\" \\$HOME"

        EMPTY=
        DATABASE_URL=postgres://app@db:5432/other
    """)

    def test_env_show_lists_the_names_of_the_variables_never_a_value(self):
        folder = self.add_proto("shop")
        (folder / ".env").write_text(self.ENV_TEXT)
        result = self.proto_env("show", "shop", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        shown = json.loads(result.stdout)
        self.assertEqual(shown["proto"], "shop")
        self.assertEqual(shown["path"], str(folder / ".env"))
        self.assertEqual(shown["sha256"], self.sha256(folder / ".env"))
        self.assertEqual(shown["variables"], [{"name": "DATABASE_URL", "empty": False}, {"name": "API_KEY", "empty": False},
                                              {"name": "GREETING", "empty": False}, {"name": "EMPTY", "empty": True}])
        self.assertRegex(shown["changed"], r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
        self.assertFalse(shown["restart_needed"])
        for value in ("postgres", "secret", "world"):
            self.assertNotIn(value, result.stdout)
        # Read through a throwaway container without network, the folder alone mounted.
        self.assertIn("--network none", " ".join(call for call in self.calls() if call.startswith("docker run")))
        result = self.proto_env("show", "shop")
        self.assertEqual(result.stdout, "DATABASE_URL\nAPI_KEY\nGREETING\nEMPTY (empty)\n")

    def test_env_show_without_an_env(self):
        self.add_proto("shop")
        self.assertEqual(self.env_shown(), {"proto": "shop", "path": str(self.protos / "shop/.env"), "sha256": "none",
                                            "variables": [], "changed": None, "restart_needed": False})
        self.assertEqual(self.proto_env("show", "shop").stdout, f"shop has no variable in {self.protos / 'shop/.env'}\n")
        result = self.proto_env("show", "nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'nowhere'", result.stderr)

    def test_env_reveal_prints_one_value_as_docker_compose_reads_it(self):
        folder = self.add_proto("shop")
        (folder / ".env").write_text(self.ENV_TEXT)
        self.assertEqual(self.reveal("DATABASE_URL"), "postgres://app@db:5432/other")
        self.assertEqual(self.reveal("API_KEY"), "sk $ secret")
        self.assertEqual(self.reveal("GREETING"), 'hello "world" $HOME')
        self.assertEqual(self.reveal("EMPTY"), "")
        result = self.proto_env("reveal", "shop", "API_KEY", "--json")
        self.assertEqual(json.loads(result.stdout), {"name": "API_KEY", "value": "sk $ secret"})
        result = self.proto_env("reveal", "shop", "MISSING")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has no variable MISSING", result.stderr)

    def test_env_set_writes_the_value_read_on_stdin_through_a_container_and_keeps_the_other_lines(self):
        self.open_activity()
        folder = self.add_proto("shop")
        result = self.proto_env("set", "shop", "SECRET_KEY", "--expect", "none", input="first value\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Set SECRET_KEY", result.stdout)
        self.assertIn("nebula proto restart shop", result.stdout)
        env = folder / ".env"
        self.assertEqual(env.read_text(), "SECRET_KEY='first value'\n")
        # A new .env is readable by the owner of the folder and its group alone; kept out of git.
        self.assertEqual(env.stat().st_mode & 0o777, 0o660)
        self.assertEqual((folder / ".git/info/exclude").read_text(), "/.env\n")
        env.write_text("# keep me\nA=1\nSECRET_KEY=old\nB=2\nSECRET_KEY=older\n")
        env.chmod(0o640)
        for value in ("plain-value_1.2", "with space", "it's $HOME \\ \"quoted\"", "", "café #1"):
            with self.subTest(value=value):
                result = self.proto_env("set", "shop", "SECRET_KEY", "--expect", self.sha256(env), input=value)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.reveal("SECRET_KEY"), value)
                lines = env.read_text().splitlines()
                self.assertEqual([lines[0], lines[1], lines[3]], ["# keep me", "A=1", "B=2"])
                self.assertEqual(len(lines), 4)
        # An existing .env keeps its mode, and is excluded from git once.
        self.assertEqual(env.stat().st_mode & 0o777, 0o640)
        self.assertEqual((folder / ".git/info/exclude").read_text(), "/.env\n")
        # The value never reaches an argument of a process, nor Activity: the name alone.
        for call in self.raw_calls():
            self.assertNotIn("first value", call)
            self.assertNotIn("with space", call)
        entries = self.env_entries()
        self.assertEqual(entries[0], ("env-set", "shop", "cli", "succeeded", None, "SECRET_KEY"))
        self.assertEqual(len(entries), 6)
        self.assertNotIn("first value", json.dumps(entries))

    def test_env_set_masks_its_value_in_a_failure(self):
        self.open_activity()
        self.add_proto("shop")
        result = self.proto_env("set", "shop", "SECRET_KEY", "--expect", "none", input="sk-very-secret\n",
                                FAKE_DOCKER_RUN_FAILS="docker: invalid input sk-very-secret")
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid input ***", result.stderr)
        self.assertNotIn("sk-very-secret", result.stderr + result.stdout + json.dumps(self.env_entries()))
        self.assertEqual(self.env_entries()[0][:4], ("env-set", "shop", "cli", "failed"))

    def test_env_set_refuses_an_env_changed_since_it_was_read(self):
        self.open_activity()
        folder = self.add_proto("shop")
        env = folder / ".env"
        env.write_text("A=1\n")
        read = self.sha256(env)
        env.write_text("A=2\n")
        for expect in (read, "none"):
            with self.subTest(expect=expect):
                result = self.proto_env("set", "shop", "A", "--expect", expect, input="3")
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("changed since it was read", result.stderr)
                self.assertEqual(env.read_text(), "A=2\n")
        result = self.proto_env("remove", "shop", "A", "--expect", "none")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(self.env_entries()[0][:4], ("env-set", "shop", "cli", "failed"))
        self.assertEqual(self.env_entries()[0][5], "A")

    def test_env_set_refuses_a_change_of_the_env_made_while_it_writes(self):
        # The session writes the .env between the read of nebula and its write: the container checks it again.
        folder = self.add_proto("shop")
        env = folder / ".env"
        env.write_text("A=1\n")
        fake_run = self.root / "bin/fake-docker-run"
        real = fake_run.read_text()
        fake_run.write_text(real.replace("if host:\n", f"if host and any('cat >' in a for a in args):\n"
                                                        f"    open({str(env)!r}, 'a').write('B=2\\n')\n"
                                                        "if host:\n", 1))
        result = self.proto_env("set", "shop", "A", "--expect", self.sha256(env), input="3")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(env.read_text(), "A=1\nB=2\n")

    def test_env_generate_sets_a_random_value_it_never_prints(self):
        self.open_activity()
        folder = self.add_proto("shop")
        result = self.proto_env("generate", "shop", "DB_PASSWORD", "--expect", "none")
        self.assertEqual(result.returncode, 0, result.stderr)
        value = self.reveal("DB_PASSWORD")
        self.assertRegex(value, r"^[A-Za-z0-9]{32}$")
        self.assertNotIn(value, result.stdout + result.stderr)
        self.assertNotIn(value, "\n".join(self.raw_calls()))
        env = folder / ".env"
        result = self.proto_env("generate", "shop", "DB_PASSWORD", "--expect", self.sha256(env), "--length", "20")
        self.assertEqual(result.returncode, 0, result.stderr)
        second = self.reveal("DB_PASSWORD")
        self.assertRegex(second, r"^[A-Za-z0-9]{20}$")
        self.assertEqual(env.read_text(), f"DB_PASSWORD={second}\n")
        for length in ("8", "500", "many"):
            with self.subTest(length=length):
                self.assertEqual(self.proto_env("generate", "shop", "X", "--expect", "none", "--length", length).returncode, 2)
        self.assertEqual([entry[:4] + entry[5:] for entry in self.env_entries()],
                         [("env-generate", "shop", "cli", "succeeded", "DB_PASSWORD")] * 2)

    def test_env_remove_removes_every_line_of_the_variable(self):
        self.open_activity()
        folder = self.add_proto("shop")
        env = folder / ".env"
        env.write_text("A=1\nB=2\nA=3\n")
        result = self.proto_env("remove", "shop", "A", "--expect", self.sha256(env), "--origin", "eyepiece")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(env.read_text(), "B=2\n")
        result = self.proto_env("remove", "shop", "A", "--expect", self.sha256(env))
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has no variable A", result.stderr)
        self.assertEqual([entry[:4] for entry in self.env_entries()],
                         [("env-remove", "shop", "eyepiece", "succeeded"), ("env-remove", "shop", "cli", "failed")])

    def test_env_leaves_activity_to_the_observatory_when_it_asks(self):
        self.open_activity()
        self.add_proto("shop")
        result = self.proto_env("set", "shop", "A", "--expect", "none", "--origin", "observatory", input="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.env_entries(), [])

    def test_env_refuses_a_bad_name_a_value_of_several_lines_and_a_link(self):
        folder = self.add_proto("shop")
        for name in ("1A", "A-B", "A B", "-A"):
            with self.subTest(name=name):
                result = self.proto_env("set", "shop", "--expect", "none", "--", name, input="1") if name.startswith("-") \
                    else self.proto_env("set", "shop", name, "--expect", "none", input="1")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("invalid name of variable", result.stderr)
        result = self.proto_env("set", "shop", "A", "--expect", "none", input="one\ntwo\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no line break", result.stderr)
        self.assertFalse((folder / ".env").exists())
        (self.root / "elsewhere").write_text("A=1\n")
        (folder / ".env").symlink_to(self.root / "elsewhere")
        for result in (self.proto_env("show", "shop"), self.proto_env("set", "shop", "A", "--expect", "any", input="2")):
            self.assertEqual(result.returncode, 1)
            self.assertIn("symbolic link", result.stderr)
        self.assertEqual((self.root / "elsewhere").read_text(), "A=1\n")

    def test_env_tells_when_running_containers_started_before_its_last_change(self):
        folder = self.add_compose_proto("shop")
        (folder / ".env").write_text("A=1\n")
        self.env.update(FAKE_RUNNING="web", FAKE_STARTED_AT="2020-01-01T00:00:00.5Z")
        self.assertTrue(self.env_shown()["restart_needed"])
        self.assertIn("nebula proto restart shop", self.proto_env("show", "shop").stdout)
        self.env["FAKE_STARTED_AT"] = "2999-01-01T00:00:00Z"
        self.assertFalse(self.env_shown()["restart_needed"])
        self.env["FAKE_RUNNING"] = ""
        self.env["FAKE_STARTED_AT"] = "2020-01-01T00:00:00Z"
        self.assertFalse(self.env_shown()["restart_needed"])


    # --- chart: the Charts of a Proto (ADR 0034) -----------------------------------

    CHART = json.dumps({"type": "excalidraw", "version": 2, "source": "nebula", "elements": [
        {"id": "box", "type": "rectangle", "x": 10, "y": 20, "width": 100, "height": 50}],
        "appState": {"viewBackgroundColor": "#ffffff"}, "files": {}}, indent=2) + "\n"

    def chart(self, *args, input=None, **env):
        return subprocess.run([sys.executable, CLI, "chart", *args], capture_output=True, text=True, cwd=self.root,
                              env={**self.env, **env}, input=input)

    def charts_listed(self, proto="shop"):
        result = self.chart("list", proto, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def chart_entries(self):
        db = sqlite3.connect(self.activity)
        rows = db.execute("SELECT action, proto, origin, result, error, chart FROM activity ORDER BY id").fetchall()
        db.close()
        return rows

    def test_chart_write_creates_a_chart_through_a_container_then_lists_and_shows_it(self):
        self.open_activity()
        folder = self.add_proto("shop")
        subprocess.run(["git", "init", "--quiet", str(folder)], check=True)
        self.assertEqual(self.charts_listed(), {"proto": "shop", "folder": str(folder / ".nebula/charts"),
                                                "max_size": 5 * 2**20, "charts": []})
        self.assertEqual(self.chart("list", "shop").stdout, f"shop has no Chart in {folder / '.nebula/charts'}\n")
        result = self.chart("write", "shop", "architecture", "--expect", "none", input=self.CHART)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)
        path = folder / ".nebula/charts/architecture.excalidraw"
        self.assertEqual(path.read_text(), self.CHART)
        # Written through a throwaway container without network, the folder alone mounted, its folders made.
        writes = [call for call in self.calls() if call.startswith("docker run")]
        self.assertEqual(len(writes), 1)
        self.assertIn("--network none", writes[0])
        self.assertIn(f"--volume {folder}:{folder}", writes[0])
        self.assertTrue((folder / ".nebula").is_dir())
        self.assertEqual(path.stat().st_mode & 0o777, 0o660)
        # Never kept out of git, never committed.
        self.assertFalse((folder / ".git/info/exclude").exists() and
                         "charts" in (folder / ".git/info/exclude").read_text())
        log = subprocess.run(["git", "-C", str(folder), "log"], capture_output=True, text=True)
        self.assertNotEqual(log.returncode, 0)
        status = subprocess.run(["git", "-C", str(folder), "status", "--porcelain", "--untracked-files=all"],
                                capture_output=True, text=True, check=True)
        self.assertIn("?? .nebula/charts/architecture.excalidraw", status.stdout)
        # Listed and shown, read without a container.
        before = len(self.calls())
        self.assertEqual(self.charts_listed()["charts"], [
            {"name": "architecture", "sha256": self.sha256(path), "size": len(self.CHART.encode()),
             "status": "readable", "error": None, "line": None}])
        self.assertEqual(self.chart("list", "shop").stdout, f"architecture ({len(self.CHART.encode())} bytes)\n")
        shown = self.chart("show", "shop", "architecture", "--json")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(json.loads(shown.stdout), {
            "proto": "shop", "name": "architecture", "path": str(path), "sha256": self.sha256(path),
            "size": len(self.CHART.encode()), "max_size": 5 * 2**20, "status": "readable", "content": self.CHART})
        self.assertEqual(self.chart("show", "shop", "architecture").stdout, self.CHART)
        self.assertEqual(len(self.calls()), before)
        # Replaced when unchanged since read: Activity notes the creation alone, never an ordinary write.
        changed = self.CHART.replace("100", "200")
        result = self.chart("write", "shop", "architecture", "--expect", self.sha256(path), input=changed)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_text(), changed)
        self.assertEqual(self.chart_entries(), [("chart-create", "shop", "cli", "succeeded", None, "architecture")])
        # Its content never reaches an argument of a process.
        self.assertNotIn("rectangle", "\n".join(self.raw_calls()))

    def test_chart_write_refuses_a_chart_changed_since_it_was_read_or_while_it_writes(self):
        self.open_activity()
        folder = self.add_proto("shop")
        self.assertEqual(self.chart("write", "shop", "flow", "--expect", "none", input=self.CHART).returncode, 0)
        path = folder / ".nebula/charts/flow.excalidraw"
        read = self.sha256(path)
        session = self.CHART.replace("box", "drawn-by-the-session")
        path.write_text(session)
        result = self.chart("write", "shop", "flow", "--expect", read, input=self.CHART)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("changed since it was read", result.stderr)
        self.assertEqual(path.read_text(), session)
        # The session writes it between the read of nebula and its write: the container checks it again.
        fake_run = self.root / "bin/fake-docker-run"
        real = fake_run.read_text()
        fake_run.write_text(real.replace("if host:\n", f"if host and any('cat >' in a for a in args):\n"
                                                        f"    open({str(path)!r}, 'a').write(' ')\n"
                                                        "if host:\n", 1))
        result = self.chart("write", "shop", "flow", "--expect", self.sha256(path), input=self.CHART)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(path.read_text(), session + " ")
        self.assertEqual([entry[:4] + entry[5:] for entry in self.chart_entries()],
                         [("chart-create", "shop", "cli", "succeeded", "flow"),
                          ("chart-write", "shop", "cli", "failed", "flow"),
                          ("chart-write", "shop", "cli", "failed", "flow")])

    def test_chart_write_refuses_a_taken_name_a_bad_name_bad_content_and_a_link(self):
        self.open_activity()
        folder = self.add_proto("shop")
        self.assertEqual(self.chart("write", "shop", "flow", "--expect", "none", input=self.CHART).returncode, 0)
        path = folder / ".nebula/charts/flow.excalidraw"
        result = self.chart("write", "shop", "flow", "--expect", "none", input=self.CHART)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("shop has a Chart named 'flow' already: choose another name", result.stderr)
        self.assertEqual(path.read_text(), self.CHART)
        for name in ("Flow", "a_b", "-flow", "flow-", "x" * 64, "a.b"):
            with self.subTest(name=name):
                result = self.chart("write", "shop", "--expect", "none", "--", name, input=self.CHART)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"invalid name of Chart '{name}'", result.stderr)
                result = self.chart("show", "shop", "--", name)
                self.assertIn("invalid name of Chart", result.stderr)
        for content, says in (("not json", "invalid JSON"), ('{"type": "other"}', '"type": "excalidraw"'),
                              ('{"type": "excalidraw", "elements": {}}', "elements")):
            with self.subTest(content=content):
                result = self.chart("write", "shop", "other", "--expect", "none", input=content)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("is no Chart", result.stderr)
                self.assertIn(says, result.stderr)
        self.assertFalse((folder / ".nebula/charts/other.excalidraw").exists())
        result = self.chart("write", "nowhere", "flow", "--expect", "none", input=self.CHART)
        self.assertIn("no Proto named 'nowhere'", result.stderr)
        result = self.chart("show", "shop", "missing")
        self.assertEqual(result.returncode, 1)
        self.assertIn("shop has no Chart named 'missing'", result.stderr)
        # A link, the Chart or one of its folders, is refused: its target stays as it is.
        (self.root / "elsewhere.excalidraw").write_text(self.CHART)
        (folder / ".nebula/charts/linked.excalidraw").symlink_to(self.root / "elsewhere.excalidraw")
        for result in (self.chart("show", "shop", "linked"),
                       self.chart("write", "shop", "linked", "--expect", self.sha256(path), input="{}")):
            self.assertEqual(result.returncode, 1)
            self.assertIn("symbolic link", result.stderr)
        # Neither a pipe nor a folder is read, without waiting on a writer: opened, then checked, in one step.
        os.mkfifo(folder / ".nebula/charts/piped.excalidraw")
        (folder / ".nebula/charts/folder.excalidraw").mkdir()
        for name in ("piped", "folder"):
            with self.subTest(name=name):
                result = self.chart("show", "shop", name)
                self.assertEqual(result.returncode, 1)
                self.assertIn("is not a file", result.stderr)
        result = self.chart("write", "shop", "flow", "--expect", "3f2a", input=self.CHART)
        self.assertEqual(result.returncode, 1)
        self.assertIn("--expect 3f2a is no SHA-256 nor none", result.stderr)
        self.assertEqual(path.read_text(), self.CHART)
        listed = {chart["name"]: chart for chart in self.charts_listed()["charts"]}
        self.assertEqual(listed["linked"]["status"], "unreadable")
        self.assertIn("symbolic link", listed["linked"]["error"])
        self.assertEqual((self.root / "elsewhere.excalidraw").read_text(), self.CHART)
        other = self.add_proto("blog")
        (self.root / "charts-elsewhere").mkdir()
        (other / ".nebula").mkdir()
        (other / ".nebula/charts").symlink_to(self.root / "charts-elsewhere")
        for result in (self.chart("list", "blog"),
                       self.chart("write", "blog", "flow", "--expect", "none", input=self.CHART)):
            self.assertEqual(result.returncode, 1)
            self.assertIn("is not a plain folder", result.stderr)
        self.assertEqual(list((self.root / "charts-elsewhere").iterdir()), [])
        # The container refuses a link made between the checks of nebula and its write too.
        third = self.add_proto("shop2")
        (third / ".nebula").symlink_to(self.root / "charts-elsewhere")
        result = subprocess.run(["sh", "-ec", self.cli_script("WRITE_PROTO_FILE_SCRIPT"), "sh", str(third),
                                 ".nebula/charts/flow.excalidraw", "any", ""], input=self.CHART, capture_output=True,
                                text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("is not a plain folder", result.stderr)
        self.assertEqual(list((self.root / "charts-elsewhere").iterdir()), [])

    def cli_script(self, name):
        """A script of the CLI, run on the host as the throwaway container would."""
        namespace = {}
        source = pathlib.Path(CLI).read_text()
        start = source.index("PROTO_FILE_FOLDER_SCRIPT = ")
        end = source.index("@contextlib.contextmanager\ndef proto_files_lock")
        exec(source[start:end], namespace)
        return namespace[name]

    def test_chart_unreadable_is_listed_with_its_reason_never_shown_nor_replaced(self):
        self.open_activity()
        folder = self.add_proto("shop")
        charts = folder / ".nebula/charts"
        charts.mkdir(parents=True)
        conflicted = "{\n<<<<<<< HEAD\n  \"type\": \"excalidraw\"\n=======\n  \"type\": \"other\"\n>>>>>>> theirs\n}\n"
        (charts / "merged.excalidraw").write_text(conflicted)
        (charts / "broken.excalidraw").write_text('{\n  "type": "excalidraw",\n  "elements": [\n}\n')
        (charts / "fine.excalidraw").write_text(self.CHART)
        (charts / "Not-A-Name.excalidraw").write_text(self.CHART)
        (charts / "notes.txt").write_text("ignored")
        listed = self.charts_listed()["charts"]
        self.assertEqual([chart["name"] for chart in listed], ["broken", "fine", "merged"])
        broken, fine, merged = listed
        self.assertEqual((broken["status"], broken["line"]), ("unreadable", 4))
        self.assertIn("invalid JSON", broken["error"])
        self.assertEqual((merged["status"], merged["line"]), ("unreadable", 2))
        self.assertIn("conflict markers", merged["error"])
        self.assertEqual(fine["status"], "readable")
        self.assertIn("merged (", self.chart("list", "shop").stdout)
        self.assertIn("unreadable: it holds conflict markers of git", self.chart("list", "shop").stdout)
        result = self.chart("show", "shop", "merged", "--json")
        self.assertEqual(result.returncode, 8, result.stderr)
        self.assertIn("line 2", result.stderr)
        self.assertIn("repair it", result.stderr)
        shown = json.loads(result.stdout)
        self.assertEqual((shown["status"], shown["line"], shown["sha256"]),
                         ("unreadable", 2, self.sha256(charts / "merged.excalidraw")))
        self.assertNotIn("content", shown)
        self.assertEqual(self.chart("show", "shop", "broken").returncode, 8)
        # Never replaced, even with its SHA-256.
        result = self.chart("write", "shop", "merged", "--expect", self.sha256(charts / "merged.excalidraw"),
                            input=self.CHART)
        self.assertEqual(result.returncode, 8, result.stderr)
        self.assertEqual((charts / "merged.excalidraw").read_text(), conflicted)
        self.assertEqual(self.chart_entries()[0][:4], ("chart-write", "shop", "cli", "failed"))

    def test_chart_write_refuses_a_chart_above_the_ceiling_and_tells_it(self):
        self.open_activity()
        folder = self.add_proto("shop")
        with open(self.env["NEBULA_CONFIG"], "a") as config:
            config.write(f"chart_max_bytes = {len(self.CHART.encode()) + 10}\n")
        self.assertEqual(self.charts_listed()["max_size"], len(self.CHART.encode()) + 10)
        self.assertEqual(self.chart("write", "shop", "flow", "--expect", "none", input=self.CHART).returncode, 0)
        path = folder / ".nebula/charts/flow.excalidraw"
        shown = json.loads(self.chart("show", "shop", "flow", "--json").stdout)
        self.assertEqual(shown["max_size"], len(self.CHART.encode()) + 10)
        # An image makes it heavier than the ceiling: refused, with the ceiling, and the file stays as it was.
        heavy = json.loads(self.CHART)
        heavy["files"] = {"image": {"id": "image", "mimeType": "image/png", "dataURL": "data:image/png;base64,"
                                    + "A" * 64}}
        heavy = json.dumps(heavy)
        for expect, name in ((self.sha256(path), "flow"), ("none", "other")):
            with self.subTest(name=name):
                result = self.chart("write", "shop", name, "--expect", expect, input=heavy)
                self.assertEqual(result.returncode, 9, result.stderr)
                self.assertIn(f"above the ceiling of {len(self.CHART.encode()) + 10} B", result.stderr)
                self.assertIn("nebula_chart_max_mb", result.stderr)
        self.assertEqual(path.read_text(), self.CHART)
        self.assertFalse((folder / ".nebula/charts/other.excalidraw").exists())
        self.assertEqual([entry[:4] + entry[5:] for entry in self.chart_entries()],
                         [("chart-create", "shop", "cli", "succeeded", "flow"),
                          ("chart-write", "shop", "cli", "failed", "flow"),
                          ("chart-create", "shop", "cli", "failed", "other")])
        # Its size counts in bytes of UTF-8, not in characters.
        accented = json.loads(self.CHART)
        accented["elements"][0]["id"] = "é" * 10
        accented = json.dumps(accented, ensure_ascii=False, indent=2) + "\n"
        self.assertLessEqual(len(accented), len(self.CHART) + 10)
        self.assertGreater(len(accented.encode()), len(self.CHART.encode()) + 10)
        self.assertEqual(self.chart("write", "shop", "flow", "--expect", self.sha256(path), input=accented).returncode, 9)

    def test_chart_ceiling_defaults_to_five_megabytes(self):
        folder = self.add_proto("shop")
        heavy = json.loads(self.CHART)
        heavy["files"] = {"image": {"id": "image", "mimeType": "image/png", "dataURL": "A" * (5 * 2**20)}}
        result = self.chart("write", "shop", "flow", "--expect", "none", input=json.dumps(heavy))
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertIn("above the ceiling of 5.0 MiB", result.stderr)
        self.assertFalse((folder / ".nebula/charts/flow.excalidraw").exists())

    def test_chart_leaves_activity_to_the_observatory_when_it_asks(self):
        self.open_activity()
        self.add_proto("shop")
        result = self.chart("write", "shop", "flow", "--expect", "none", "--origin", "observatory", input=self.CHART)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.chart("write", "shop", "flow", "--expect", "none", "--origin", "observatory", input=self.CHART)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.chart_entries(), [])

    def rename_entries(self):
        db = sqlite3.connect(self.activity)
        rows = db.execute("SELECT action, proto, origin, result, chart, renamed FROM activity ORDER BY id").fetchall()
        db.close()
        return rows

    def test_chart_rename_and_remove_go_through_a_container_with_expect_and_are_in_activity(self):
        self.open_activity()
        folder = self.add_proto("shop")
        subprocess.run(["git", "init", "--quiet", str(folder)], check=True)
        self.assertEqual(self.chart("write", "shop", "flow", "--expect", "none", "--origin", "observatory",
                                    input=self.CHART).returncode, 0)
        charts = folder / ".nebula/charts"
        path = charts / "flow.excalidraw"
        path.chmod(0o640)
        read = self.sha256(path)
        before = len([call for call in self.calls() if call.startswith("docker run")])
        result = self.chart("rename", "shop", "flow", "architecture", "--expect", read)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)
        self.assertFalse(path.exists())
        renamed = charts / "architecture.excalidraw"
        self.assertEqual(renamed.read_text(), self.CHART)
        self.assertEqual(renamed.stat().st_mode & 0o777, 0o640)
        writes = [call for call in self.calls() if call.startswith("docker run")][before:]
        self.assertEqual(len(writes), 1)
        self.assertIn("--network none", writes[0])
        self.assertIn(f"--volume {folder}:{folder}", writes[0])
        self.assertEqual([chart["name"] for chart in self.charts_listed()["charts"]], ["architecture"])
        result = self.chart("remove", "shop", "architecture", "--expect", read)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not committed", result.stdout)
        self.assertFalse(renamed.exists())
        self.assertEqual(self.charts_listed()["charts"], [])
        # Never kept out of git, never committed.
        self.assertFalse((folder / ".git/info/exclude").exists() and
                         "charts" in (folder / ".git/info/exclude").read_text())
        self.assertNotEqual(subprocess.run(["git", "-C", str(folder), "log"], capture_output=True).returncode, 0)
        self.assertEqual(self.rename_entries(), [("chart-rename", "shop", "cli", "succeeded", "flow", "architecture"),
                                                 ("chart-remove", "shop", "cli", "succeeded", "architecture", None)])

    def test_chart_rename_and_remove_refuse_a_changed_chart_a_taken_name_a_bad_name_and_a_link(self):
        self.open_activity()
        folder = self.add_proto("shop")
        for name in ("flow", "taken"):
            self.assertEqual(self.chart("write", "shop", name, "--expect", "none", "--origin", "observatory",
                                        input=self.CHART).returncode, 0)
        charts = folder / ".nebula/charts"
        path = charts / "flow.excalidraw"
        read = self.sha256(path)
        # Changed since read, by the session maybe: exit status 3, nothing renamed nor removed.
        session = self.CHART.replace("box", "drawn-by-the-session")
        path.write_text(session)
        for result in (self.chart("rename", "shop", "flow", "other", "--expect", read),
                       self.chart("remove", "shop", "flow", "--expect", read)):
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("changed since it was read", result.stderr)
        self.assertEqual(path.read_text(), session)
        self.assertFalse((charts / "other.excalidraw").exists())
        # Changed between the read of nebula and the container: the container checks it again.
        fake_run = self.root / "bin/fake-docker-run"
        real = fake_run.read_text()
        fake_run.write_text(real.replace("if host:\n", f"if host:\n    open({str(path)!r}, 'a').write(' ')\n", 1))
        for args in (("rename", "shop", "flow", "other"), ("remove", "shop", "flow")):
            result = self.chart(*args, "--expect", self.sha256(path))
            self.assertEqual(result.returncode, 3, result.stderr)
        fake_run.write_text(real)
        self.assertEqual(path.read_text(), session + "  ")
        self.assertFalse((charts / "other.excalidraw").exists())
        read = self.sha256(path)
        # A name taken is never replaced, even when it appears after the checks of nebula.
        result = self.chart("rename", "shop", "flow", "taken", "--expect", read)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("shop has a Chart named 'taken' already", result.stderr)
        result = subprocess.run(["sh", "-ec", self.cli_script("RENAME_PROTO_FILE_SCRIPT"), "sh", str(folder),
                                 ".nebula/charts/flow.excalidraw", read, ".nebula/charts/taken.excalidraw"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertEqual((charts / "taken.excalidraw").read_text(), self.CHART)
        self.assertEqual(path.read_text(), session + "  ")
        result = self.chart("rename", "shop", "flow", "flow", "--expect", read)
        self.assertEqual(result.returncode, 1)
        self.assertIn("named so already", result.stderr)
        for name in ("Flow", "a_b", "-x", "x" * 64):
            with self.subTest(name=name):
                result = self.chart("rename", "shop", "--expect", read, "--", "flow", name)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"invalid name of Chart '{name}'", result.stderr)
                result = self.chart("remove", "shop", "--expect", read, "--", name)
                self.assertIn(f"invalid name of Chart '{name}'", result.stderr)
        for result in (self.chart("remove", "shop", "missing", "--expect", read),
                       self.chart("rename", "shop", "missing", "other", "--expect", read)):
            self.assertEqual(result.returncode, 1)
            self.assertIn("shop has no Chart named 'missing'", result.stderr)
        result = self.chart("remove", "shop", "flow", "--expect", "none")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is no SHA-256", result.stderr)
        # A link, the Chart, the new name or a folder of theirs, is refused: its target stays as it is.
        (self.root / "elsewhere.excalidraw").write_text(self.CHART)
        (charts / "linked.excalidraw").symlink_to(self.root / "elsewhere.excalidraw")
        elsewhere = self.sha256(self.root / "elsewhere.excalidraw")
        for result in (self.chart("remove", "shop", "linked", "--expect", elsewhere),
                       self.chart("rename", "shop", "linked", "other", "--expect", elsewhere),
                       self.chart("rename", "shop", "flow", "linked", "--expect", read)):
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("symbolic link", result.stderr)
        self.assertTrue((charts / "linked.excalidraw").is_symlink())
        self.assertEqual((self.root / "elsewhere.excalidraw").read_text(), self.CHART)
        for script in ("REMOVE_PROTO_FILE_SCRIPT", "RENAME_PROTO_FILE_SCRIPT"):
            with self.subTest(script=script):
                result = subprocess.run(["sh", "-ec", self.cli_script(script), "sh", str(folder),
                                         ".nebula/charts/linked.excalidraw", elsewhere,
                                         ".nebula/charts/other.excalidraw"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("not a plain file", result.stderr)
        self.assertTrue((charts / "linked.excalidraw").is_symlink())
        self.assertEqual(path.read_text(), session + "  ")
        self.assertEqual({entry[:4] for entry in self.rename_entries()},
                         {("chart-rename", "shop", "cli", "failed"), ("chart-remove", "shop", "cli", "failed")})

    def test_chart_rename_keeps_a_write_of_the_session_made_while_it_renames(self):
        self.open_activity()
        folder = self.add_proto("shop")
        charts = folder / ".nebula/charts"
        fake_run = self.root / "bin/fake-docker-run"
        real = fake_run.read_text()
        step = 'mv "$file" "$moved"\n'
        # The session writes the Chart once the new name is reserved, before it moves: in place, or replacing it.
        writes = {"in place": "printf ' ' >> \"$file\"\n",
                  "replaced": "cp \"$file\" \"$file.s\"; printf ' ' >> \"$file.s\"; mv \"$file.s\" \"$file\"\n"}
        for index, (how, write) in enumerate(writes.items()):
            with self.subTest(how=how):
                name, new_name = f"flow{index}", f"renamed{index}"
                self.assertEqual(self.chart("write", "shop", name, "--expect", "none", "--origin", "observatory",
                                            input=self.CHART).returncode, 0)
                fake_run.write_text(real.replace("if host:\n", f"args = [a.replace({step!r}, {write + step!r}) "
                                                                "for a in args]\nif host:\n", 1))
                result = self.chart("rename", "shop", name, new_name, "--expect",
                                    self.sha256(charts / f"{name}.excalidraw"))
                fake_run.write_text(real)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("changed while it was renamed", result.stderr)
                self.assertIn("nothing is lost", result.stderr)
                self.assertFalse((charts / f"{name}.excalidraw").exists())
                self.assertEqual((charts / f"{new_name}.excalidraw").read_text(), self.CHART + " ")
                self.assertEqual(sorted(path.name for path in charts.iterdir() if name in path.name), [])
        self.assertEqual({entry[:4] for entry in self.rename_entries()}, {("chart-rename", "shop", "cli", "failed")})

    def test_chart_rename_and_remove_an_unreadable_chart_its_content_as_it_is(self):
        self.open_activity()
        folder = self.add_proto("shop")
        charts = folder / ".nebula/charts"
        charts.mkdir(parents=True)
        conflicted = "{\n<<<<<<< HEAD\n}\n"
        (charts / "merged.excalidraw").write_text(conflicted)
        read = self.sha256(charts / "merged.excalidraw")
        result = self.chart("rename", "shop", "merged", "broken", "--expect", read, "--origin", "observatory")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((charts / "broken.excalidraw").read_text(), conflicted)
        result = self.chart("remove", "shop", "broken", "--expect", read, "--origin", "observatory")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(charts.iterdir()), [])
        # The Observatory writes its own actions in Activity.
        self.assertEqual(self.rename_entries(), [])

    # --- proto blueprint: the Blueprint of a Proto (ADR 0033) -------------------

    def blueprint(self, *args, **env):
        return self.nebula("proto", "blueprint", *args, **env)

    def blueprint_shown(self, proto="shop", **env):
        result = self.blueprint("show", proto, "--json", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def blueprint_check(self, text, proto="shop", **env):
        (self.protos / proto / "nebula.blueprint.yml").write_text(textwrap.dedent(text))
        return self.blueprint_shown(proto, **env)["check"]

    BLUEPRINT_TEXT = textwrap.dedent("""\
        # The Blueprint of shop
        version: 1
        env:
          - name: DATABASE_URL   # where the database is
            description: |
              The address of the database.
              # Not a comment: a line of the description.
            default: "postgres://app@db:5432/app"
          - name: SECRET_KEY
            generate: true
          - name: STRIPE_KEY
            description: The key of the test mode of Stripe
        mcp_tokens:
        - name: NEBULA_MCP_GITHUB
          description: >
            A token of GitHub
            in read only.
        previews:
          - service: web
            port: 3000
            subdomain: shop
          - service: api
        pulsars:
          - name: nightly
            kind: shell
            schedule: '*-*-* 03:00:00'
            command: npm test
          - name: audit
            kind: claude
            schedule: daily
            prompt: |-
              Audit the dependencies.

              Then say: done.
        memory_max: 4G
        privileged:
          reason: It runs a container on the network of the server
    """)

    def test_blueprint_show_reads_a_valid_blueprint_as_its_check(self):
        folder = self.add_proto("shop")
        (folder / "nebula.blueprint.yml").write_text(self.BLUEPRINT_TEXT)
        shown = self.blueprint_shown()
        self.assertEqual(shown["proto"], "shop")
        self.assertEqual(shown["path"], str(folder / "nebula.blueprint.yml"))
        self.assertEqual(shown["sha256"], self.sha256(folder / "nebula.blueprint.yml"))
        self.assertEqual(shown["check"], {
            "valid": True, "version": 1, "newer": False, "errors": [], "ignored": [],
            "blueprint": {
                "version": 1,
                "env": [
                    {"name": "DATABASE_URL", "mode": "default", "default": "postgres://app@db:5432/app",
                     "description": "The address of the database.\n# Not a comment: a line of the description.\n"},
                    {"name": "SECRET_KEY", "description": None, "mode": "generate", "default": None},
                    {"name": "STRIPE_KEY", "description": "The key of the test mode of Stripe", "mode": "provide",
                     "default": None},
                ],
                "mcp_tokens": [{"name": "NEBULA_MCP_GITHUB", "description": "A token of GitHub in read only.\n"}],
                "previews": [{"service": "web", "port": 3000, "subdomain": "shop"},
                             {"service": "api", "port": None, "subdomain": None}],
                "pulsars": [
                    {"name": "nightly", "kind": "shell", "schedule": "*-*-* 03:00:00", "command": "npm test"},
                    {"name": "audit", "kind": "claude", "schedule": "daily",
                     "prompt": "Audit the dependencies.\n\nThen say: done."},
                ],
                "memory_max": "4G",
                "privileged": {"reason": "It runs a container on the network of the server"},
            },
        })
        # Read through a throwaway container without network.
        self.assertIn("--network none", " ".join(call for call in self.calls() if call.startswith("docker run")))
        result = self.blueprint("show", "shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"{folder / 'nebula.blueprint.yml'}: valid\n"
                                        "3 variables, 1 MCP tokens, 2 Previews, 2 Pulsars\n")

    def test_blueprint_show_without_a_blueprint(self):
        self.add_proto("shop")
        self.assertEqual(self.blueprint_shown(), {"proto": "shop", "path": str(self.protos / "shop/nebula.blueprint.yml"),
                                                  "sha256": "none", "check": None, "unexported": []})
        self.assertIn("shop has no Blueprint", self.blueprint("show", "shop").stdout)
        result = self.blueprint("show", "nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'nowhere'", result.stderr)

    def test_blueprint_check_reports_each_error_with_its_line(self):
        self.add_proto("shop")
        cases = {
            # YAML nebula does not read: the first error alone, the Blueprint null.
            "version: 1\nenv:\n\t- name: A\n": [(3, None, "a tab indents this line")],
            "version: 1\nenv: [A, B]\n": [(2, None, "no list nor mapping between [ ] or { }")],
            "version: 1\nenv:\n  - name: &a A\n": [(3, None, "no anchor (&), alias (*) nor tag (!)")],
            "version: 1\nmemory_max: '4G\n": [(2, None, "a single quote is not closed")],
            "version: 1\nversion: 2\n": [(2, None, "the key version is given twice")],
            "version: 1\nenv:\n  - name: A\n   description: B\n": [(4, None, "unexpected indentation")],
            "version: 1\nenv: A: B\n": [(2, None, "a value holds ': '")],
            "- version: 1\n": [(1, None, "a Blueprint is a mapping of keys")],
            "# nothing\n": [(None, None, "a Blueprint is a mapping of keys")],
            # Its version.
            "env: []\n": [(None, "version", "a Blueprint starts with its version")],
            "version: one\n": [(1, "version", "version is a whole number")],
            "version: 0\n": [(1, "version", "version is a whole number")],
            # Its entries.
            "version: 1\nenv: A\n": [(2, "env", "env is a list")],
            "version: 1\nenv:\n  - A\n": [(3, "env[0]", "each item of env is a mapping")],
            "version: 1\nenv:\n  - description: no name\n": [(3, "env[0].name", "env[0] needs its name")],
            "version: 1\nenv:\n  - name: 1A\n": [(3, "env[0].name", "invalid name of variable '1A'")],
            "version: 1\nenv:\n  - name: A\n    generate: yes\n": [(4, "env[0].generate", "generate is true or false")],
            "version: 1\nenv:\n  - name: A\n    generate: true\n    default: x\n":
                [(5, "env[0].default", "either generated or given a default")],
            "version: 1\nenv:\n  - name: A\n    default: |\n      two\n      lines\n": [(4, "env[0].default", "default is one line")],
            "version: 1\nenv:\n  - name: A\n  - name: A\n": [(4, "env[1].name", "the variable A is given twice")],
            "version: 1\nmcp_tokens:\n  - name: GITHUB_TOKEN\n": [(3, "mcp_tokens[0].name", "invalid name of MCP token")],
            "version: 1\npreviews:\n  - port: 80\n": [(3, "previews[0].service", "previews[0] needs its service")],
            "version: 1\npreviews:\n  - service: web\n    port: 70000\n": [(4, "previews[0].port", "between 1 and 65535")],
            "version: 1\npreviews:\n  - service: web\n    subdomain: Shop_1\n": [(4, "previews[0].subdomain", "invalid subdomain")],
            "version: 1\npreviews:\n  - service: web\n    subdomain: a\n  - service: api\n    subdomain: a\n":
                [(6, "previews[1].subdomain", "the subdomain a is given twice")],
            "version: 1\npulsars:\n  - name: nightly\n    kind: cron\n    schedule: daily\n":
                [(4, "pulsars[0].kind", "kind is shell (a command) or claude (a prompt)")],
            "version: 1\npulsars:\n  - name: nightly\n    kind: shell\n    schedule: daily\n":
                [(3, "pulsars[0].command", "pulsars[0] needs its command")],
            "version: 1\npulsars:\n  - name: nightly\n    kind: claude\n    schedule: daily\n    prompt: Go\n    command: ls\n":
                [(7, "pulsars[0].command", "a claude Pulsar has a prompt, not a command")],
            "version: 1\nmemory_max: 50%\n": [(2, "memory_max", "a size, not a share")],
            "version: 1\nmemory_max: 100M\n": [(2, "memory_max", "too little for a Proto")],
            "version: 1\nmemory_max: lots\n": [(2, "memory_max", "lots is not a size of memory")],
            "version: 1\nprivileged: please\n": [(2, "privileged", "privileged is a mapping")],
            "version: 1\nprivileged:\n  reason: ''\n": [(3, "privileged.reason", "reason is empty")],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                check = self.blueprint_check(text)
                self.assertFalse(check["valid"])
                self.assertIsNone(check["blueprint"])
                self.assertEqual([(error["line"], error["key"]) for error in check["errors"]],
                                 [(line, key) for line, key, _ in expected])
                for error, (_, _, message) in zip(check["errors"], expected):
                    self.assertIn(message, error["message"])
        result = self.blueprint("show", "shop")
        self.assertIn("invalid", result.stdout)
        self.assertIn("error: line 3: reason is empty", result.stdout)

    def test_blueprint_check_ignores_and_reports_the_keys_it_does_not_know(self):
        self.add_proto("shop")
        check = self.blueprint_check("""\
            version: 1
            guests:
              - someone@example.com
            env:
              - name: A
                secret: true
            previews:
              - service: web
                public: true
            privileged:
              reason: Docker in Docker
              grant: true
        """)
        self.assertTrue(check["valid"])
        self.assertEqual(check["ignored"], [{"line": 2, "key": "guests"}, {"line": 6, "key": "env[0].secret"},
                                            {"line": 9, "key": "previews[0].public"},
                                            {"line": 12, "key": "privileged.grant"}])
        self.assertEqual(check["blueprint"]["env"], [{"name": "A", "description": None, "mode": "provide", "default": None}])
        self.assertEqual(check["blueprint"]["privileged"], {"reason": "Docker in Docker"})
        self.assertIn("ignored: line 2: guests, a key nebula does not know", self.blueprint("show", "shop").stdout)

    def test_blueprint_check_reads_what_it_knows_of_a_newer_version(self):
        self.add_proto("shop")
        check = self.blueprint_check("""\
            version: 3
            env:
              - name: A
                generate: true
                length: 64
            volumes:
              - data
        """)
        self.assertTrue(check["valid"])
        self.assertTrue(check["newer"])
        self.assertEqual(check["version"], 3)
        self.assertEqual(check["ignored"], [{"line": 5, "key": "env[0].length"}, {"line": 6, "key": "volumes"}])
        self.assertEqual(check["blueprint"]["env"], [{"name": "A", "description": None, "mode": "generate", "default": None}])
        self.assertIn("newer than nebula reads", self.blueprint("show", "shop").stdout)

    def test_blueprint_check_refuses_a_preview_of_a_service_the_compose_file_does_not_have(self):
        self.add_compose_proto("shop")
        text = "version: 1\npreviews:\n  - service: web\n  - service: admin-panel\n"
        check = self.blueprint_check(text, FAKE_COMPOSE_CONFIG=compose_config(web={"image": "nginx"}, db={"image": "pg"}))
        self.assertFalse(check["valid"])
        self.assertEqual(check["errors"], [{"line": 4, "key": "previews[1].service",
                                            "message": "no service admin-panel in the compose file of the Proto: its "
                                                       "services are db, web"}])
        # Without a compose file Docker Compose reads, the services are not checked.
        self.add_proto("bare")
        self.assertTrue(self.blueprint_check(text, proto="bare")["valid"])

    def export(self, *args, proto="shop", expect="none", **env):
        return self.blueprint("export", proto, "--expect", expect, *args, **env)

    def test_blueprint_export_writes_the_state_of_the_proto_never_a_value_never_committed(self):
        self.open_activity()
        folder = self.add_compose_proto("shop")
        self.assertEqual(self.expose("shop", "web", "--port", "3000", "--subdomain", "shop-web").returncode, 0)
        self.create_pulsar(name="nightly", command="npm test")
        result = self.pulsar("create", "shop", "audit", "--claude", "Audit it.\nThen say: done.\n", "--schedule", "daily")
        self.assertEqual(result.returncode, 0, result.stderr)
        (folder / ".env").write_text("DATABASE_URL=postgres://hidden-db\nAPI_KEY='sk hidden-key'\n")
        self.mcp_proto_tokens.mkdir(parents=True)
        (self.mcp_proto_tokens / "shop.env").write_text('NEBULA_MCP_GITHUB="ghp_hidden"\n')
        self.limits_file.write_text(json.dumps({"memory": {"shop": 4 * 2**30}}))
        self.log.write_text("")
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Exported the Blueprint of shop to {folder / 'nebula.blueprint.yml'}, not committed", result.stdout)
        text = (folder / "nebula.blueprint.yml").read_text()
        self.assertEqual(text, textwrap.dedent("""\
            # The Blueprint of shop: what another Nebula needs to install it, read once at its installation,
            # after a review (ADR 0033). Never a value of a secret: give them at the installation.
            version: 1
            env:
              - name: DATABASE_URL
              - name: API_KEY
            mcp_tokens:
              - name: NEBULA_MCP_GITHUB
            previews:
              - service: web
                port: 3000
                subdomain: shop-web
            pulsars:
              - name: audit
                kind: claude
                schedule: daily
                prompt: |
                  Audit it.
                  Then say: done.
              - name: nightly
                kind: shell
                schedule: "*-*-* 03:00:00"
                command: "npm test"
            memory_max: "4G"
        """))
        for value in ("hidden", "ghp_"):
            self.assertNotIn(value, text + result.stdout)
        # It reads back as what it exported, every variable to provide.
        check = self.blueprint_shown(FAKE_COMPOSE_CONFIG=compose_config(web={"image": "nginx"}))["check"]
        self.assertTrue(check["valid"], check["errors"])
        self.assertEqual([variable["mode"] for variable in check["blueprint"]["env"]], ["provide", "provide"])
        self.assertEqual(check["blueprint"]["pulsars"][0]["prompt"], "Audit it.\nThen say: done.\n")
        # Written through a throwaway container, by the owner of the folder, mode 660, never committed nor kept out of
        # git: its author commits it.
        self.assertIn("--network none", " ".join(call for call in self.calls() if call.startswith("docker run")))
        self.assertEqual((folder / "nebula.blueprint.yml").stat().st_mode & 0o777, 0o660)
        self.assertNotIn("nebula.blueprint.yml", (folder / ".git/info/exclude").read_text())
        self.assertFalse([call for call in self.calls() if call.startswith("git")])
        self.assertEqual([(entry["action"], entry["proto"], entry["origin"], entry["result"]) for entry in self.activity_entries()],
                         [("blueprint-export", "shop", "cli", "succeeded")])

    def test_blueprint_export_names_the_pulsars_whose_settings_it_does_not_carry(self):
        self.add_compose_proto("shop")
        self.create_pulsar(name="nightly", command="npm test")
        result = self.pulsar("create", "shop", "audit", "--claude", "Audit it.", "--schedule", "daily", "--model", "sonnet",
                             "--max-turns", "10", "--timeout", "60")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.pulsar("create", "shop", "lint", "--shell", "npm run lint", "--schedule", "daily", "--timeout", "5")
        self.assertEqual(result.returncode, 0, result.stderr)
        unexported = [{"pulsar": "audit", "settings": ["model", "max_turns", "timeout"]},
                      {"pulsar": "lint", "settings": ["timeout"]}]
        # Told before the export, by show, and by the export itself.
        self.assertEqual(self.blueprint_shown()["unexported"], unexported)
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("The Blueprint does not carry these settings of its Pulsars, which get their default at an "
                      "installation: audit (model, max_turns, timeout), lint (timeout)", result.stdout)
        self.assertNotIn("nightly", result.stdout.split("settings of its Pulsars")[1])
        self.assertEqual(self.blueprint_shown()["unexported"], unexported)

    def test_blueprint_export_of_a_bare_proto(self):
        self.open_activity()
        folder = self.add_proto("shop")
        result = self.export("--origin", "observatory")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((folder / "nebula.blueprint.yml").read_text().endswith(
            "version: 1\nenv: []\nmcp_tokens: []\npreviews: []\npulsars: []\n"))
        self.assertEqual(self.blueprint_shown()["check"]["blueprint"], {
            "version": 1, "env": [], "mcp_tokens": [], "previews": [], "pulsars": [], "memory_max": None,
            "privileged": None})
        # The Observatory writes its own actions in Activity.
        self.assertEqual(self.activity_entries(), [])

    def test_blueprint_export_replaces_only_the_blueprint_it_read(self):
        self.open_activity()
        folder = self.add_proto("shop")
        blueprint = folder / "nebula.blueprint.yml"
        blueprint.write_text("version: 1\n")
        read = self.sha256(blueprint)
        blueprint.write_text("version: 1\nenv: []\n")
        for expect in (read, "none"):
            with self.subTest(expect=expect):
                result = self.export(expect=expect)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("changed since it was read", result.stderr)
                self.assertEqual(blueprint.read_text(), "version: 1\nenv: []\n")
        blueprint.chmod(0o644)
        result = self.export(expect=self.sha256(blueprint))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pulsars: []", blueprint.read_text())
        # An existing Blueprint keeps its mode.
        self.assertEqual(blueprint.stat().st_mode & 0o777, 0o644)
        self.assertEqual([entry["result"] for entry in self.activity_entries()], ["failed", "failed", "succeeded"])
        result = self.export(proto="nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'nowhere'", result.stderr)

    def test_blueprint_export_reads_back_every_prompt_and_command_as_it_is(self):
        folder = self.add_proto("shop")
        texts = {
            "indented": "  starts with spaces\nthen a line",
            "blanks": "ends with blank lines\n\n\n",
            "quotes": "say \"yes\" and 'no' # not a comment: really",
            "unicode": "café: ünïcode — ok",
            "tabs": "a\ttab\n\tthen an indented line\n",
            "colon": "key: value\n- not a list\n# not a comment\n",
            "true": "true",
            "number": "42",
        }
        for name, text in texts.items():
            result = self.pulsar("create", "shop", name, "--claude", text, "--schedule", "daily")
            self.assertEqual(result.returncode, 0, result.stderr)
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stderr)
        check = self.blueprint_shown()["check"]
        self.assertTrue(check["valid"], check["errors"])
        self.assertEqual({pulsar["name"]: pulsar["prompt"] for pulsar in check["blueprint"]["pulsars"]}, texts)
        self.assertIn("prompt: |\n      key: value\n      - not a list\n", (folder / "nebula.blueprint.yml").read_text())


    def declare(self, *args, proto="shop", expect="none", input=""):
        return subprocess.run([sys.executable, CLI, "proto", "blueprint", "declare", proto, *args, "--expect", expect],
                              capture_output=True, text=True, cwd=self.root, env=self.env, input=input)

    def test_blueprint_declare_creates_the_blueprint_with_the_mode_of_each_variable(self):
        self.open_activity()
        folder = self.add_proto("shop")
        blueprint = folder / "nebula.blueprint.yml"
        result = self.declare("SECRET_KEY", "--mode", "generate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Declared SECRET_KEY in {blueprint}, generated at random at the installation; not committed",
                      result.stdout)
        result = self.declare("DATABASE_URL", "--mode", "default", "--not-secret", expect=self.sha256(blueprint),
                              input="postgres://app@db:5432/app\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.declare("STRIPE_KEY", "--description", "The key of the test mode of Stripe",
                              expect=self.sha256(blueprint))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(blueprint.read_text(), textwrap.dedent("""\
            # The Blueprint of shop: what another Nebula needs to install it, read once at its installation,
            # after a review (ADR 0033). Never a value of a secret: give them at the installation.
            version: 1
            env:
              - name: SECRET_KEY
                generate: true
              - name: DATABASE_URL
                default: "postgres://app@db:5432/app"
              - name: STRIPE_KEY
                description: "The key of the test mode of Stripe"
            mcp_tokens: []
            previews: []
            pulsars: []
        """))
        check = self.blueprint_shown()["check"]
        self.assertTrue(check["valid"], check["errors"])
        self.assertEqual([(variable["name"], variable["mode"], variable["default"]) for variable in check["blueprint"]["env"]],
                         [("SECRET_KEY", "generate", None), ("DATABASE_URL", "default", "postgres://app@db:5432/app"),
                          ("STRIPE_KEY", "provide", None)])
        # Written through a throwaway container, mode 660, commitable and never committed; the default never in an
        # argument of a process, Activity the name alone.
        self.assertEqual(blueprint.stat().st_mode & 0o777, 0o660)
        self.assertFalse((folder / ".git/info/exclude").exists() and
                         "nebula.blueprint.yml" in (folder / ".git/info/exclude").read_text())
        self.assertFalse([call for call in self.calls() if call.startswith("git")])
        for call in self.raw_calls():
            self.assertNotIn("postgres://", call)
        entries = self.env_entries()
        self.assertEqual(entries, [("blueprint-declare", "shop", "cli", "succeeded", None, name)
                                   for name in ("SECRET_KEY", "DATABASE_URL", "STRIPE_KEY")])

    def test_blueprint_declare_writes_a_default_only_when_marked_as_no_secret(self):
        self.open_activity()
        folder = self.add_proto("shop")
        result = self.declare("API_KEY", "--mode", "default", input="sk_live_hidden\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--not-secret", result.stderr)
        self.assertNotIn("sk_live_hidden", result.stderr + result.stdout)
        self.assertFalse((folder / "nebula.blueprint.yml").exists())
        result = self.declare("API_KEY", "--mode", "generate", "--not-secret")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--not-secret marks the default", result.stderr)
        # Any other mode reads no value, even given one.
        result = self.declare("API_KEY", input="sk_live_hidden\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("sk_live_hidden", (folder / "nebula.blueprint.yml").read_text())
        entries = self.env_entries()
        self.assertEqual([entry[3] for entry in entries], ["failed", "failed", "succeeded"])
        self.assertNotIn("sk_live_hidden", json.dumps(entries))
        for args in (("bad-name",), ()):
            with self.subTest(args=args):
                result = self.declare(*args, expect=self.sha256(folder / "nebula.blueprint.yml"))
                self.assertEqual(result.returncode, 1)

    def test_blueprint_declare_changes_the_mode_of_a_declared_variable_and_keeps_the_rest(self):
        folder = self.add_proto("shop")
        blueprint = folder / "nebula.blueprint.yml"
        blueprint.write_text(self.BLUEPRINT_TEXT)
        result = self.declare("DATABASE_URL", "--mode", "generate", expect=self.sha256(blueprint))
        self.assertEqual(result.returncode, 0, result.stderr)
        check = self.blueprint_shown()["check"]
        self.assertTrue(check["valid"], check["errors"])
        declared = check["blueprint"]
        self.assertEqual(declared["env"][0], {
            "name": "DATABASE_URL", "mode": "generate", "default": None,
            "description": "The address of the database.\n# Not a comment: a line of the description.\n"})
        self.assertEqual(len(declared["env"]), 3)
        self.assertEqual(len(declared["previews"]), 2)
        self.assertEqual(declared["pulsars"][1]["prompt"], "Audit the dependencies.\n\nThen say: done.")
        self.assertEqual(declared["memory_max"], "4G")
        self.assertEqual(declared["privileged"], {"reason": "It runs a container on the network of the server"})
        self.assertNotIn("postgres://", blueprint.read_text())

    def test_blueprint_declare_from_env_adds_the_missing_names_without_a_value(self):
        self.open_activity()
        folder = self.add_proto("shop")
        blueprint = folder / "nebula.blueprint.yml"
        (folder / ".env").write_text("DATABASE_URL=postgres://hidden\nAPI_KEY='sk hidden'\nEMPTY=\n")
        # Without a Blueprint, it is created.
        result = self.declare("--from-env")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Declared 3 variables of the .env", result.stdout)
        self.assertEqual([(variable["name"], variable["mode"]) for variable in self.blueprint_shown()["check"]["blueprint"]["env"]],
                         [("DATABASE_URL", "provide"), ("API_KEY", "provide"), ("EMPTY", "provide")])
        self.assertNotIn("hidden", blueprint.read_text())
        # Then only the names it does not declare yet.
        blueprint.write_text("version: 1\nenv:\n  - name: API_KEY\n    generate: true\npreviews:\n  - service: web\n")
        (folder / ".env").write_text("DATABASE_URL=postgres://hidden\nAPI_KEY=x\nNEW_ONE=y\n")
        result = self.declare("--from-env", expect=self.sha256(blueprint))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DATABASE_URL, NEW_ONE", result.stdout)
        declared = self.blueprint_shown()["check"]["blueprint"]
        self.assertEqual([(variable["name"], variable["mode"]) for variable in declared["env"]],
                         [("API_KEY", "generate"), ("DATABASE_URL", "provide"), ("NEW_ONE", "provide")])
        self.assertEqual(declared["previews"], [{"service": "web", "port": None, "subdomain": None}])
        # Nothing left to declare: the file stays as it is.
        text = blueprint.read_text()
        result = self.declare("--from-env", expect=self.sha256(blueprint))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing changed", result.stdout)
        self.assertEqual(blueprint.read_text(), text)
        self.assertEqual(self.env_entries(), [("blueprint-declare", "shop", "cli", "succeeded", None, None)] * 3)
        # A name and --from-env go apart.
        result = self.declare("API_KEY", "--from-env", expect=self.sha256(blueprint))
        self.assertEqual(result.returncode, 1)

    def test_blueprint_declare_replaces_only_the_blueprint_it_read(self):
        self.open_activity()
        folder = self.add_proto("shop")
        blueprint = folder / "nebula.blueprint.yml"
        blueprint.write_text("version: 1\n")
        read = self.sha256(blueprint)
        blueprint.write_text("version: 1\nenv: []\n")
        for expect in (read, "none"):
            with self.subTest(expect=expect):
                result = self.declare("API_KEY", expect=expect)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("changed since it was read", result.stderr)
                self.assertEqual(blueprint.read_text(), "version: 1\nenv: []\n")
        result = self.declare("--from-env", expect=read)
        self.assertEqual(result.returncode, 3)
        self.assertEqual([entry[3] for entry in self.env_entries()], ["failed"] * 3)
        result = self.declare("API_KEY", proto="nowhere")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Proto named 'nowhere'", result.stderr)

    def test_blueprint_declare_refuses_a_blueprint_it_would_not_write_back_whole(self):
        folder = self.add_proto("shop")
        blueprint = folder / "nebula.blueprint.yml"
        for text, says in (
            ("version: 1\nenv: oops\n", "is not a valid Blueprint (line 2: env is a list"),
            ("version: 2\nenv: []\nlater: true\n", "newer than nebula reads"),
            ("version: 1\ncolor: blue\n", "keys nebula does not know (color)"),
        ):
            with self.subTest(text=text):
                blueprint.write_text(text)
                result = self.declare("API_KEY", expect=self.sha256(blueprint))
                self.assertEqual(result.returncode, 1)
                self.assertIn(says, result.stderr)
                self.assertEqual(blueprint.read_text(), text)

    def test_blueprint_declare_leaves_activity_to_the_observatory_when_it_asks(self):
        self.open_activity()
        self.add_proto("shop")
        result = self.declare("API_KEY", "--origin", "observatory")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.env_entries(), [])


if __name__ == "__main__":
    unittest.main()
