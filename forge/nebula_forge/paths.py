"""Where the Forge keeps its files on the server.

Each path can be replaced by a variable of the environment, so that the tests run the Forge in a temporary folder,
as they do with the CLI (NEBULA_CONFIG). sudo resets the environment: on a server, the defaults apply.

    /etc/nebula/forge/config.json      NEBULA_FORGE_CONFIG   the configuration of the installation, root 0600, folder 0700
    /var/lib/nebula-forge/state.json   NEBULA_FORGE_STATE    the resume state, without a secret, root 0600; its lock next to it
    /opt/nebula-forge                  NEBULA_FORGE_DIR      release/ (the installed release, or NEBULA_FORGE_RELEASE_DIR),
                                                             venv/ (Ansible and its collections)
    /usr/bin/python3                   NEBULA_FORGE_PYTHON   the Python of the system, which builds the environment of Ansible
"""

import os
import pathlib

CONFIG_FILE = "/etc/nebula/forge/config.json"
STATE_FILE = "/var/lib/nebula-forge/state.json"
FORGE_DIR = "/opt/nebula-forge"
SYSTEM_PYTHON = "/usr/bin/python3"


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


def root_uid():
    """The user that counts as root: 0 on a server. The tests give their own, to run the Forge unprivileged; it opens
    nothing, since such a user can write none of the files of root anyway."""
    return int(os.environ.get("NEBULA_FORGE_ROOT_UID") or 0)


def running_as_root():
    return os.geteuid() == root_uid()
