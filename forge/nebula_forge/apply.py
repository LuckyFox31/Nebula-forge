"""Ansible of the Forge: pinned, in an isolated environment of the server, applying the roles in a local connection.

The owner never sees Ansible (ADR 0038). The Forge installs it in /opt/nebula-forge/venv, from the pins of the release
(forge/requirements-ansible.txt, every wheel by its hash, and the collections of requirements.yml), and builds it again
only when those pins change. The environment is built next to the old one, then put in its place: an interrupted build
leaves the old one whole.

The roles run with the configuration of Ansible of the release (forge/ansible.cfg: pipelining, nothing in the journal
of the system) and its inventory (forge/inventory.yml: the host server, in a local connection). playbooks/site.yml
reads the configuration of the installation itself, by its path: no secret is copied, nor passed as an argument.
"""

import dataclasses
import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys

from . import paths, progress
from .errors import ApplyError

REQUIREMENTS = "forge/requirements-ansible.txt"
COLLECTIONS = "requirements.yml"
ANSIBLE_CONFIG = "forge/ansible.cfg"
INVENTORY = "forge/inventory.yml"
PLAYBOOK = "playbooks/site.yml"
# What the environment was built from: it is built again when the pins of a release differ.
PINS_FILE = ".nebula-forge-pins"
# The line of the recap of a host, at the end of a run of Ansible.
RECAP = re.compile(
    r"^(?P<host>\S+)\s+:\s+ok=(?P<ok>\d+)\s+changed=(?P<changed>\d+)\s+unreachable=(?P<unreachable>\d+)\s+"
    r"failed=(?P<failed>\d+)"
)
# The colors Ansible writes in a terminal (ANSIBLE_FORCE_COLOR): its recap is read without them.
COLOR = re.compile(r"\x1b\[[0-9;]*m")
MASK = "********"
# Lines shown from a failed installation step: pip and ansible-galaxy print no secret.
FAILURE_LINES = 20


@dataclasses.dataclass(frozen=True)
class Recap:
    host: str
    ok: int
    changed: int
    unreachable: int
    failed: int


def say(message=""):
    print(message, flush=True)


def pins(release):
    """The digest of what the environment of Ansible is built from, in this release."""
    digest = hashlib.sha256()
    for name in (REQUIREMENTS, COLLECTIONS):
        digest.update(name.encode() + b"\0" + (release / name).read_bytes() + b"\0")
    return digest.hexdigest()


def environment(release, venv):
    """The environment of Ansible: the one of the Forge without any setting of Ansible or Python it did not choose,
    then its own. Ansible runs as root with the secrets of the configuration: nothing may ask it to keep the files of
    its modules (ANSIBLE_KEEP_REMOTE_FILES), to log (ANSIBLE_LOG_PATH, ANSIBLE_DEBUG) or to load other code
    (PYTHONPATH)."""
    kept = {name: value for name, value in os.environ.items() if not name.startswith(("ANSIBLE_", "PYTHON"))}
    kept.update(
        ANSIBLE_CONFIG=str(release / ANSIBLE_CONFIG),
        ANSIBLE_COLLECTIONS_PATH=str(venv / "collections"),
        ANSIBLE_COLLECTIONS_SCAN_SYS_PATH="False",
        PYTHONUNBUFFERED="1",
    )
    if sys.stdout.isatty():
        kept["ANSIBLE_FORCE_COLOR"] = "1"
    return kept


def _run(command, what, **options):
    result = subprocess.run([str(part) for part in command], capture_output=True, text=True, **options)
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-FAILURE_LINES:])
        raise ApplyError(f"{what} failed (exit code {result.returncode}):\n{tail}")
    return result


def _ensure_venv_module():
    """Ubuntu ships venv apart, in python3-venv: installed when missing."""
    probe = subprocess.run([paths.system_python(), "-c", "import ensurepip, venv"], capture_output=True)
    if probe.returncode == 0:
        return
    say("Installing python3-venv, which builds the environment of Ansible...")
    apt = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    lock = ["-o", "DPkg::Lock::Timeout=900"]
    _run(["apt-get", *lock, "update"], "apt-get update", env=apt)
    _run(["apt-get", *lock, "install", "-y", "--no-install-recommends", "python3-venv"], "Installing python3-venv", env=apt)


def ensure_ansible(release):
    """Makes the environment of Ansible match the pins of the release. Returns whether it was built."""
    venv = paths.venv_dir()
    new, old = venv.with_name("venv.new"), venv.with_name("venv.old")
    # A Forge cut between the two renames leaves the old environment aside: it is put back first.
    if not venv.exists() and old.exists():
        old.rename(venv)
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)
    wanted = pins(release)
    marker = venv / PINS_FILE
    if (venv / "bin/python").exists() and marker.is_file() and marker.read_text().strip() == wanted:
        return False
    say("Installing Ansible, pinned, in its own environment (a few minutes)...")
    _ensure_venv_module()
    venv.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    try:
        _run([paths.system_python(), "-m", "venv", new], "Creating the environment of Ansible")
        python = new / "bin/python"
        _run(
            [python, "-m", "pip", "install", "--require-hashes", "--only-binary=:all:", "--no-input",
             "--disable-pip-version-check", "--no-cache-dir", "-r", release / REQUIREMENTS],
            "Installing Ansible",
        )
        _run(
            [python, "-m", "ansible", "galaxy", "collection", "install", "-r", release / COLLECTIONS,
             "-p", new / "collections"],
            "Installing the collections of Ansible",
            cwd=release,
            env=environment(release, new),
        )
        (new / PINS_FILE).write_text(wanted + "\n")
    except BaseException:
        # The previous environment, if any, stays the one in use.
        shutil.rmtree(new, ignore_errors=True)
        raise
    if venv.exists():
        venv.rename(old)
    new.rename(venv)
    shutil.rmtree(old, ignore_errors=True)
    return True


def _masker(secrets):
    """Hides every secret of the configuration, and each long line of one (a private key), in what Ansible prints."""
    pieces = set()
    for secret in secrets:
        pieces.add(secret)
        pieces.update(line.strip() for line in secret.splitlines() if len(line.strip()) >= 16)
    pieces = sorted((piece for piece in pieces if piece), key=len, reverse=True)

    def mask(line):
        for piece in pieces:
            line = line.replace(piece, MASK)
        return line

    return mask


def _lines(pipe, idle, every=1.0):
    """The lines a program writes, as they come, without their end; idle() is called each time nothing came for
    `every` seconds, so that the owner sees the time go on during a long task."""
    descriptor, pending = pipe.fileno(), b""
    while True:
        if not select.select([descriptor], [], [], every)[0]:
            idle()
            continue
        piece = os.read(descriptor, 65536)
        if not piece:
            break
        *whole, pending = (pending + piece).split(b"\n")
        for line in whole:
            yield line.decode(errors="replace").rstrip("\r")
    if pending:
        yield pending.decode(errors="replace").rstrip("\r")


def run_playbook(release, configuration, tags=()):
    """Applies playbooks/site.yml of the release on this server, from the configuration. Shows its progress
    (progress.py: the roles one by one in a terminal, what Ansible prints elsewhere); returns its recap. The handlers run even after a failed task (--force-handlers), so that a change already made
    restarts its service."""
    venv = paths.venv_dir()
    command = [
        venv / "bin/python", "-m", "ansible", "playbook",
        "-i", release / INVENTORY, release / PLAYBOOK,
        "--extra-vars", json.dumps({"forge_config_file": str(configuration.path)}),
        "--force-handlers",
    ]
    if tags:
        command += ["--tags", ",".join(tags)]
    mask = _masker(configuration.secrets())
    recap = None
    process = subprocess.Popen(
        [str(part) for part in command], cwd=release, env=environment(release, venv),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    display = progress.display(sys.stdout)
    try:
        try:
            for line in _lines(process.stdout, display.tick):
                line = mask(line)
                display.line(line)
                match = RECAP.match(COLOR.sub("", line))
                if match:
                    recap = Recap(match["host"],
                                  *(int(match[key]) for key in ("ok", "changed", "unreachable", "failed")))
        finally:
            display.close()
        status = process.wait()
    except KeyboardInterrupt:
        # Ansible stops at the end of its task: it is given the time to.
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=120)
        except subprocess.TimeoutExpired:
            process.kill()
        raise
    if status != 0 or recap is None or recap.failed or recap.unreachable:
        raise ApplyError(
            f"the roles were not all applied (exit code {status} of Ansible): read the failed task above, fix it, then "
            "run the same command again; what was applied stays"
        )
    return recap
