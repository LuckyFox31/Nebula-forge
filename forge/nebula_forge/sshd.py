"""What sshd says of its configuration: one reader of sshd -T, for the conditions of the installation (preflight.py),
the switch of SSH (ssh_switch.py) and the Checkup (doctor.py); and the one way the Forge runs sshd to check or read it.

sshd -t and sshd -T refuse to answer without /run/sshd, the folder ssh.service makes when it starts and removes when it
stops. With ssh.socket, the service is stopped while sessions stay open (an upgrade of Ubuntu restarts it, the socket
starts it again at the next connection): the Forge makes the folder itself, as the service would, before it asks.
"""

import os

from . import paths, system

PRIVILEGE_SEPARATION_FOLDER = "/run/sshd"


def run(*arguments):
    """Runs sshd with these arguments (-t, -T), its folder of privilege separation made first when it is missing."""
    try:
        os.mkdir(paths.system_path(PRIVILEGE_SEPARATION_FOLDER), 0o755)
    except OSError:
        # There already, or not ours to make (the tests, unprivileged): sshd says what it lacks.
        pass
    return system.run(["sshd", *arguments])


def parse_effective(text):
    """The effective configuration printed by sshd -T: {keyword: [values]}, keywords lowercase, each value as given
    (stripped), in order; a keyword given several times (port, listenaddress...) keeps each of its values."""
    settings = {}
    for line in text.splitlines():
        keyword, _, value = line.strip().partition(" ")
        if keyword:
            settings.setdefault(keyword.lower(), []).append(value.strip())
    return settings
