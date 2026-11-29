"""What sshd says of its configuration: one reader of sshd -T, for the conditions of the installation (preflight.py),
the switch of SSH (ssh_switch.py) and the Checkup (doctor.py)."""


def parse_effective(text):
    """The effective configuration printed by sshd -T: {keyword: [values]}, keywords lowercase, each value as given
    (stripped), in order; a keyword given several times (port, listenaddress...) keeps each of its values."""
    settings = {}
    for line in text.splitlines():
        keyword, _, value = line.strip().partition(" ")
        if keyword:
            settings.setdefault(keyword.lower(), []).append(value.strip())
    return settings
