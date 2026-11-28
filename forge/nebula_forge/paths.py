"""Where the Forge keeps its files on the server.

Each path can be replaced by a variable of the environment, so that the tests run the Forge in a temporary folder,
as they do with the CLI (NEBULA_CONFIG). sudo resets the environment: on a server, the defaults apply.

    /etc/nebula/forge/config.json      NEBULA_FORGE_CONFIG   the configuration of the installation, root 0600, folder 0700
    /var/lib/nebula-forge/state.json   NEBULA_FORGE_STATE    the resume state, without a secret, root 0600; its lock next to it
    /opt/nebula-forge                  NEBULA_FORGE_DIR      release/ (the installed release, or NEBULA_FORGE_RELEASE_DIR),
                                                             venv/ (Ansible and its collections)
    /usr/bin/python3                   NEBULA_FORGE_PYTHON   the Python of the system, which builds the environment of Ansible
    /run/nebula-forge                  NEBULA_FORGE_RUN_DIR  the socket of the session of nebula install, root 0700
    /etc/ssh/sshd_config.d             NEBULA_FORGE_SSHD_CONFIG_DIR   where the corrections of SSH are written
    /etc/os-release                    NEBULA_FORGE_OS_RELEASE        the system of the server
    /etc/nebula/version                NEBULA_VERSION_FILE   the version applied, written by the roles (nebula_cli)
    /etc/nebula/forge-status.json      NEBULA_FORGE_STATUS   what the Observatory may know of the base, root 0644
    /etc/systemd/system                NEBULA_FORGE_SYSTEMD_DIR       the units of the reopening of SSH (ssh_switch.py)
    /                                  NEBULA_FORGE_SYSTEM_ROOT       put in front of the other paths of the system the
                                                                      Forge reads (doctor.py, finish.py)
"""

import os
import pathlib

CONFIG_FILE = "/etc/nebula/forge/config.json"
STATE_FILE = "/var/lib/nebula-forge/state.json"
FORGE_DIR = "/opt/nebula-forge"
SYSTEM_PYTHON = "/usr/bin/python3"
RUN_DIR = "/run/nebula-forge"
SSHD_CONFIG_DIR = "/etc/ssh/sshd_config.d"
OS_RELEASE = "/etc/os-release"
VERSION_FILE = "/etc/nebula/version"
STATUS_FILE = "/etc/nebula/forge-status.json"
SYSTEMD_DIR = "/etc/systemd/system"


def _path(variable, default):
    return pathlib.Path(os.environ.get(variable) or default)


def config_file():
    return _path("NEBULA_FORGE_CONFIG", CONFIG_FILE)


def state_file():
    return _path("NEBULA_FORGE_STATE", STATE_FILE)


def forge_dir():
    return _path("NEBULA_FORGE_DIR", FORGE_DIR)


def release_dir():
    """The installed release, the archive unpacked (NEBULA_FORGE_RELEASE_DIR, as for the bootstrap, release.py)."""
    return _path("NEBULA_FORGE_RELEASE_DIR", forge_dir() / "release")


def venv_dir():
    """The environment of Ansible, with its collections in collections/."""
    return forge_dir() / "venv"


def system_python():
    return os.environ.get("NEBULA_FORGE_PYTHON") or SYSTEM_PYTHON


def run_dir():
    return _path("NEBULA_FORGE_RUN_DIR", RUN_DIR)


def sshd_config_dir():
    return _path("NEBULA_FORGE_SSHD_CONFIG_DIR", SSHD_CONFIG_DIR)


def os_release_file():
    return _path("NEBULA_FORGE_OS_RELEASE", OS_RELEASE)


def version_file():
    """The version applied on the server: the roles write it (nebula_cli), the CLI, the warden and the Observatory read
    it (NEBULA_VERSION_FILE, as they name it)."""
    return _path("NEBULA_VERSION_FILE", VERSION_FILE)


def status_file():
    return _path("NEBULA_FORGE_STATUS", STATUS_FILE)


def systemd_dir():
    return _path("NEBULA_FORGE_SYSTEMD_DIR", SYSTEMD_DIR)


def forge_entry():
    """The entry point of this Forge, forge/bin/nebula-forge, which the session of nebula install runs again."""
    return pathlib.Path(__file__).resolve().parent.parent / "bin/nebula-forge"


def root_uid():
    """The user that counts as root: 0 on a server. The tests give their own, to run the Forge unprivileged; it opens
    nothing, since such a user can write none of the files of root anyway."""
    return int(os.environ.get("NEBULA_FORGE_ROOT_UID") or 0)


def running_as_root():
    return os.geteuid() == root_uid()


def system_path(path):
    """A path of the system the Forge reads, behind NEBULA_FORGE_SYSTEM_ROOT in the tests (as the Checkup does)."""
    return pathlib.Path(os.environ.get("NEBULA_FORGE_SYSTEM_ROOT", "") + str(path))
