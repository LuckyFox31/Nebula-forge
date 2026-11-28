"""The commands of the base of the server, which nebula hands over to the Forge.

    sudo nebula install                   install Nebula on this server: the assistant, in a session that survives the
                                          cut of SSH; run again, it comes back to it, or takes it up where it stopped
    sudo nebula update --from <archive>   apply an archive of Nebula built by hand, without checking it (maintainer)
    sudo nebula configure cloudflare      set Cloudflare again, with a new administrator token

install, update, configure and export change the base of the server: they run as root alone, and refuse otherwise
with the exit code 1. Exit codes: 0 done, 1 error (said on stderr), 2 usage, 130 interrupted.
"""

import argparse
import os
import sys

from . import cloudflare, install, paths, update
from .errors import ForgeError, NotRoot

ROOT_COMMANDS = ("install", "update", "configure", "export", "session")
# The commands the CLI and the bootstrap hand over, that this release of the Forge does not hold yet: refused with a
# clear message, never with an error of usage.
NOT_YET = {
    "export": "export the Recovery Kit",
    "doctor": "check the server",
}
# The parts of sudo nebula configure: each module adds its own subcommand (add_configure_parser), which runs its
# configure(arguments). A part is one more module here.
CONFIGURE = (cloudflare,)
INTERRUPTED_STATUS = 130


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="nebula", description="Install and update the base of a Nebula server.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="{install,update,configure}")
    for command, purpose in NOT_YET.items():
        commands.add_parser(command, description=f"{purpose.capitalize()}.", add_help=False)
    commands.add_parser(
        "install",
        help="install Nebula on this server",
        description="Install Nebula on this server, by an assistant in the terminal. It runs in a session of its own, "
        "which goes on when SSH is cut: run the same command again to come back to it. An installation interrupted "
        "is taken up where it stopped, without asking again what was answered.",
    )
    configure_parser = commands.add_parser(
        "configure",
        help="change a setting of the base of this server",
        description="Change a setting of the base of this server, once Nebula is installed.",
    )
    parts = configure_parser.add_subparsers(dest="part", required=True, metavar="{" + ",".join(
        part.NAME for part in CONFIGURE) + "}")
    for part in CONFIGURE:
        part.add_configure_parser(parts)
    # The session of the installation, started by install as a service of root (session.py): never typed.
    commands.add_parser("session", add_help=False)
    update_parser = commands.add_parser(
        "update",
        help="apply a release of Nebula on this server",
        description="Apply a release of Nebula on this server: its roles, in a local connection, from the configuration "
        "of the installation. Run it again after an interruption: it applies everything again, without harm.",
    )
    update_parser.add_argument(
        "--from", dest="archive", required=True, metavar="ARCHIVE",
        help="a local archive nebula-<version>.tar.gz, applied WITHOUT any check of where it comes from",
    )
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse_arguments(sys.argv[1:] if argv is None else argv)
    try:
        if arguments.command in ROOT_COMMANDS and not paths.running_as_root():
            raise NotRoot(
                f"nebula {arguments.command} changes the base of the server: it runs as root alone. "
                f"Run it with sudo: sudo nebula {arguments.command} ..."
            )
        if arguments.command in NOT_YET:
            raise ForgeError(
                f"nebula {arguments.command} ({NOT_YET[arguments.command]}) is not part of this release of the Forge "
                f"yet: nothing was changed"
            )
        if arguments.command == "install":
            from . import preflight, session

            if os.environ.get("NEBULA_FORGE_FOREGROUND"):
                return install.main(preflight.ssh_session_facts())
            return session.attach()
        if arguments.command == "session":
            from . import session

            return session.serve()
        if arguments.command == "update":
            update.update_from_archive(arguments.archive)
        if arguments.command == "configure":
            return arguments.configure(arguments)
    except ForgeError as error:
        print(f"nebula: error: {error}", file=sys.stderr)
        return error.status
    except KeyboardInterrupt:
        print("\nnebula: interrupted: run the same command again, it starts again without harm", file=sys.stderr)
        return INTERRUPTED_STATUS
    return 0
