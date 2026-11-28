"""The commands of the base of the server, which nebula hands over to the Forge.

    sudo nebula update --from <archive>   apply an archive of Nebula built by hand, without checking it (maintainer)

install, update, configure and export change the base of the server: they run as root alone, and refuse otherwise
with the exit code 1. Exit codes: 0 done, 1 error (said on stderr), 2 usage, 130 interrupted.
"""

import argparse
import sys

from . import paths, update
from .errors import ForgeError, NotRoot

ROOT_COMMANDS = ("install", "update", "configure", "export")
# The commands the CLI and the bootstrap hand over, that this release of the Forge does not hold yet: refused with a
# clear message, never with an error of usage.
NOT_YET = {
    "install": "install Nebula on this server",
    "configure": "change the configuration of the installation",
    "export": "export the Recovery Kit",
    "doctor": "check the server",
}
INTERRUPTED_STATUS = 130


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="nebula", description="Install and update the base of a Nebula server.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="{update}")
    for command, purpose in NOT_YET.items():
        commands.add_parser(command, description=f"{purpose.capitalize()}.", add_help=False)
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
        if arguments.command == "update":
            update.update_from_archive(arguments.archive)
    except ForgeError as error:
        print(f"nebula: error: {error}", file=sys.stderr)
        return error.status
    except KeyboardInterrupt:
        print("\nnebula: interrupted: run the same command again, it starts again without harm", file=sys.stderr)
        return INTERRUPTED_STATUS
    return 0
