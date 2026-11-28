"""Common helpers of the tests of the Forge (tests/test_forge_*.py), not a test module itself.

The Forge runs as a command, forge/bin/nebula-forge, in a temporary folder: every path of the server is replaced by a
NEBULA_FORGE_* variable (forge/nebula_forge/paths.py), and the user of the test counts as root
(NEBULA_FORGE_ROOT_UID). Fake programs at the head of the PATH, and a fake Python of the system, note their arguments
in a log, one JSON object per line ({"program", "argv", "cwd", "env"}); variables FAKE_* drive what they answer.

    class MyTest(forge_support.ForgeTest):
        def test_something(self):
            self.write_config()
            result = self.forge("update", "--from", self.make_archive())
            self.assertEqual(self.calls("playbook")[0]["argv"][:2], [...])

Later tickets extend this module rather than copying it: a fake program is one more entry of FAKES, written by
self.fake(name, source).

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import contextlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).parent.parent
FORGE = ROOT / "forge/bin/nebula-forge"
sys.path.insert(0, str(ROOT / "forge"))

from nebula_forge import config as forge_config  # noqa: E402

# Values of the secret settings of the test configuration: none may reach an argument, a log or the state.
SECRETS = {
    "nebula_wireguard_server_private_key": "c2VydmVyLXByaXZhdGUta2V5LW9mLXRoZS10ZXN0LTE=",
    "nebula_github_app_private_key": "-----BEGIN RSA PRIVATE KEY-----\nTESTKEYLINEOFTHEGITHUBAPPTESTKEY\n-----END RSA PRIVATE KEY-----\n",
    "nebula_cloudflare_tunnel_secret": "dHVubmVsLXNlY3JldC1vZi10aGUtdGVzdC0zMi1ieXQ=",
    "nebula_cloudflare_dns_token": "dns-token-of-the-test-0123456789",
    "nebula_cloudflare_access_token": "access-token-of-the-test-0123456789",
    "nebula_observatory_password_digest": "scrypt$32768$8$1$c2FsdC1vZi10aGUtdGVzdA$a2V5LW9mLXRoZS10ZXN0LW9mLXRoZS1vYnNlcnZhdG9yeQ",
    "nebula_code_server_password_digest": "0" * 63 + "1",
    "nebula_ntfy_topic": "ntfy-topic-of-the-test-0123456789abcdef",
    "nebula_backup_password": "backup-password-of-the-test-0123456789",
    "nebula_backup_access_key_id": "backup-access-key-of-the-test",
    "nebula_backup_secret_access_key": "backup-secret-key-of-the-test-0123456789",
}

SETTINGS = {
    "nebula_domain": "example.test",
    "nebula_email": "owner@example.test",
    "nebula_public_ip": "203.0.113.10",
    "nebula_initial_user": "ubuntu",
    "nebula_github_org": "protos-of-the-test",
    "nebula_github_app_id": 123456,
    "nebula_forge_repository": "owner/nebula-forge",
    "nebula_config_repository": "",
    "nebula_cloudflare_account_id": "0123456789abcdef0123456789abcdef",
    "nebula_cloudflare_tunnel_id": "01234567-89ab-cdef-0123-456789abcdef",
    "nebula_backup_repository": "s3:https://s3.example.test/backups",
    "nebula_backup_region": "gra",
    "nebula_devices": [
        {
            "name": "phone",
            "wireguard_ip": "10.8.0.2",
            "wireguard_public_key": "cGhvbmUtcHVibGljLWtleS1vZi10aGUtdGVzdC0xMjM=",
            "ssh_public_key": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyOfThePhone phone",
        }
    ],
    **SECRETS,
}

LOGGER = """
import json, os, sys

def log(program, **extra):
    with open(os.environ["FAKE_LOG"], "a") as file:
        file.write(json.dumps({"program": program, "argv": sys.argv[1:], "cwd": os.getcwd(), **extra}) + "\\n")
"""

# The Python of the system: probes venv (FAKE_NO_VENV_MODULE until apt-get installs python3-venv) and creates an
# environment whose Python is FAKE_VENV_PYTHON.
FAKE_SYSTEM_PYTHON = LOGGER + """
import pathlib, shutil
arguments = sys.argv[1:]
log("python3")
if arguments[:1] == ["-c"]:
    missing = os.environ.get("FAKE_NO_VENV_MODULE") and not os.path.exists(os.environ["FAKE_DIR"] + "/python3-venv")
    sys.exit(1 if missing else 0)
if arguments[:2] == ["-m", "venv"]:
    if os.environ.get("FAKE_VENV_FAILS"):
        print("Error: venv failed", file=sys.stderr)
        sys.exit(1)
    folder = pathlib.Path(arguments[2])
    (folder / "bin").mkdir(parents=True)
    (folder / "pyvenv.cfg").write_text("home = /usr/bin\\n")
    python = folder / "bin/python"
    shutil.copy(os.environ["FAKE_VENV_PYTHON"], python)
    python.chmod(0o755)
    sys.exit(0)
sys.exit(2)
"""

# The Python of the environment of Ansible: pip, ansible-galaxy and ansible-playbook (python -m ansible <command>).
FAKE_VENV_PYTHON = LOGGER + """
import pathlib, signal, time
arguments = sys.argv[1:]
settings = {name: value for name, value in os.environ.items() if name.startswith(("ANSIBLE_", "PYTHON"))}
if arguments[:2] == ["-m", "pip"]:
    log("pip", env=settings)
    if os.environ.get("FAKE_PIP_FAILS"):
        print("ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.", file=sys.stderr)
        sys.exit(1)
    sys.exit(0)
if arguments[:3] == ["-m", "ansible", "galaxy"]:
    log("galaxy", env=settings)
    (pathlib.Path(arguments[arguments.index("-p") + 1]) / "ansible_collections").mkdir(parents=True)
    sys.exit(0)
if arguments[:3] == ["-m", "ansible", "playbook"]:
    log("playbook", env=settings)
    print("PLAY [Configure Nebula] *****")
    if os.environ.get("FAKE_PLAYBOOK_ECHO"):
        print("TASK [something] " + os.environ["FAKE_PLAYBOOK_ECHO"])
    if os.environ.get("FAKE_PLAYBOOK_KILL_FORGE"):
        sys.stdout.flush()
        os.kill(os.getppid(), signal.SIGKILL)
        time.sleep(1)
        sys.exit(0)
    failed = 1 if os.environ.get("FAKE_PLAYBOOK_FAILS") else 0
    changed = int(os.environ.get("FAKE_PLAYBOOK_CHANGED", "0"))
    print("PLAY RECAP *****")
    print(f"server                     : ok=42   changed={changed}    unreachable=0    failed={failed}    "
          "skipped=3    rescued=0    ignored=0")
    sys.exit(2 if failed else 0)
sys.exit(2)
"""

FAKE_APT_GET = LOGGER + """
log("apt-get")
if "python3-venv" in sys.argv:
    open(os.environ["FAKE_DIR"] + "/python3-venv", "w").close()
"""

FAKES = {"apt-get": FAKE_APT_GET}


class ForgeTest(unittest.TestCase):
    """A server in a temporary folder, where the user of the test is root."""

    maxDiff = None

    def setUp(self):
        # Resolved: on macOS the temporary folder is behind a link, which the Forge resolves.
        self.root = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.bin_dir = self.root / "bin"
        self.fake_dir = self.root / "fakes"
        for folder in (self.bin_dir, self.fake_dir):
            folder.mkdir()
        self.log = self.root / "calls.jsonl"
        self.config_path = self.root / "etc/nebula/forge/config.json"
        self.state_path = self.root / "var/lib/nebula-forge/state.json"
        self.forge_dir = self.root / "opt/nebula-forge"
        self.system_python = self.fake("python3", FAKE_SYSTEM_PYTHON, folder=self.fake_dir)
        venv_python = self.fake("venv-python", FAKE_VENV_PYTHON, folder=self.fake_dir)
        for name, source in FAKES.items():
            self.fake(name, source)
        self.env = {
            "PATH": f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.root / "home"),
            "LANG": "C.UTF-8",
            "NEBULA_FORGE_CONFIG": str(self.config_path),
            "NEBULA_FORGE_STATE": str(self.state_path),
            "NEBULA_FORGE_DIR": str(self.forge_dir),
            "NEBULA_FORGE_PYTHON": str(self.system_python),
            "NEBULA_FORGE_ROOT_UID": str(os.geteuid()),
            "FAKE_LOG": str(self.log),
            "FAKE_DIR": str(self.fake_dir),
            "FAKE_VENV_PYTHON": str(venv_python),
            "TMPDIR": str(self.root),
        }

    def fake(self, name, source, folder=None):
        """A fake program, in Python, at the head of the PATH unless another folder is given."""
        path = (folder or self.bin_dir) / name
        path.write_text(f"#!{sys.executable}\n{source}")
        path.chmod(0o755)
        return path

    def forge(self, *arguments, input=None, **env):
        """Runs the Forge as the owner does (python -I, as nebula hands it over)."""
        return subprocess.run(
            [sys.executable, "-I", str(FORGE), *arguments],
            capture_output=True, text=True, input=input, cwd=self.root, env={**self.env, **env},
        )

    def calls(self, program=None):
        if not self.log.exists():
            return []
        entries = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [entry for entry in entries if program is None or entry["program"] == program]

    def programs(self):
        return [entry["program"] for entry in self.calls()]

    @contextlib.contextmanager
    def forge_environment(self):
        """The variables of the Forge, for code of the Forge imported by the test."""
        with unittest.mock.patch.dict(os.environ, self.env):
            yield

    def write_config(self, **changes):
        """Writes the configuration of the test server through the Forge itself, with changes (None removes)."""
        settings = {**SETTINGS, **changes}
        settings = {name: value for name, value in settings.items() if value is not None}
        with self.forge_environment():
            return forge_config.write(settings)

    def make_archive(self, version="1.0.0-test", files=None, omit=(), members=None, name=None):
        """An archive of a release: the Forge of this repository, playbooks/site.yml and requirements.yml, a stand-in
        for the roles; files (path: text) are added or replace, omit removes, members (TarInfo, data) are added raw."""
        top = f"nebula-{version}"
        content = {
            "VERSION": f"{version}\n",
            "playbooks/site.yml": (ROOT / "playbooks/site.yml").read_text(),
            "requirements.yml": (ROOT / "requirements.yml").read_text(),
            "roles/base/tasks/main.yml": "---\n",
        }
        for path in sorted((ROOT / "forge").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                content[path.relative_to(ROOT).as_posix()] = path.read_text()
        content.update(files or {})
        for path in omit:
            content = {key: value for key, value in content.items() if key != path and not key.startswith(path + "/")}
        archive = self.root / (name or f"{top}-{len(list(self.root.glob('*.tar.gz')))}.tar.gz")
        with tarfile.open(archive, "w:gz") as tar:
            for path, text in content.items():
                data = text.encode()
                info = tarfile.TarInfo(f"{top}/{path}")
                info.size = len(data)
                info.mode = 0o755 if path.startswith("forge/bin/") else 0o644
                tar.addfile(info, io.BytesIO(data))
            for info, data in members or ():
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return archive

    def release(self):
        """The folder of the installed release."""
        return self.forge_dir / "release"

    def state(self):
        return json.loads(self.state_path.read_text())["steps"]

    def everything_written(self):
        """Every file the Forge left on the server, with its content, to look for a secret in it."""
        return {
            path: path.read_bytes()
            for folder in (self.root / "etc", self.root / "var", self.forge_dir)
            if folder.exists()
            for path in folder.rglob("*")
            if path.is_file()
        }
