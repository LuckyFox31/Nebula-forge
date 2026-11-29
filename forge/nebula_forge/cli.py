"""The commands of the base of the server, which nebula hands over to the Forge.

    sudo nebula install                   install Nebula on this server: the assistant, in a session that survives the
                                          cut of SSH; run again, it comes back to it, or takes it up where it stopped
    sudo nebula update                    find the new version of Nebula, check its attestation, show its notes, and
                                          once confirmed apply it, migrate, and run the Checkup
    sudo nebula update --check            look for a new version and note it for the Observatory, install nothing
    sudo nebula update --from <archive>   apply an archive of Nebula built by hand, without checking it (maintainer)
    sudo nebula configure <domain> ...    change the configuration of the installation, then apply it (configure.py:
                                          one module per domain, such as devices or cloudflare)
    sudo nebula export                    make a new Recovery Kit, encrypted with a new passphrase shown once, for a
                                          Device to download (recovery.py)
    nebula doctor [--json]                the Checkup: read the server, change nothing, say check by check whether it
                                          is safe; run without root, it says what root alone could read

install, update, configure and export change the base of the server: they run as root alone, and refuse otherwise
with the exit code 1. doctor runs without root. Exit codes: 0 done, 1 error (said on stderr) or a check of the Checkup
failed, 2 usage, 130 interrupted.
"""

import argparse
import sys

from . import configure, doctor, install, paths, recovery, style, update
from .errors import ForgeError, NotRoot

ROOT_COMMANDS = ("install", "update", "configure", "export", "session", "ssh-reopen", update.APPLY_COMMAND)
INTERRUPTED_STATUS = 130


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="nebula", description="Install and update the base of a Nebula server.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="{install,update,configure,export,doctor}")
    commands.add_parser(
        "install",
        help="install Nebula on this server",
        description="Install Nebula on this server, by an assistant in the terminal. It runs in a session of its own, "
        "which goes on when SSH is cut: run the same command again to come back to it. An installation interrupted "
        "is taken up where it stopped, without asking again what was answered.",
    )
    configure.add_parser(commands)
    recovery.add_parser(commands)
    # The session of the installation, or of the application of an update, started as a service of root
    # (session.py): never typed.
    session_parser = commands.add_parser("session", add_help=False)
    session_parser.add_argument("job", nargs="?", default="install", choices=("install", "update"))
    # Run by the units of systemd that open SSH to the public again while its switch to WireGuard is not proven
    # (ssh_switch.py): never typed.
    commands.add_parser("ssh-reopen", add_help=False)
    update_parser = commands.add_parser(
        "update",
        help="update Nebula on this server, once you confirm",
        description="Update Nebula on this server: find the newest version of its major on GitHub (never a "
        "pre-version for a stable version), check its attestation, show the installed and the proposed versions and "
        "the notes, and once confirmed apply it, play its migrations, then run the Checkup. Nothing updates by "
        "itself. Run it again after an interruption: it goes on, without harm.",
    )
    source = update_parser.add_mutually_exclusive_group()
    source.add_argument(
        "--from", dest="archive", metavar="ARCHIVE",
        help="a local archive nebula-<version>.tar.gz, applied WITHOUT any check of where it comes from",
    )
    source.add_argument(
        "--check", action="store_true",
        help="look for the version sudo nebula update would propose and note it for the Observatory; install nothing",
    )
    # The Forge of a release just unpacked, run by the one that unpacked it (update.py): never typed.
    commands.add_parser(update.APPLY_COMMAND, add_help=False)
    doctor_parser = commands.add_parser(
        "doctor",
        help="check the server, without changing anything (the Checkup)",
        description="The Checkup: read the state of the server, change nothing, and say for each check what it "
        "verified, its result and why. It exits with 1 when a check fails. Without root, what root alone reads is "
        "said unknown: sudo nebula doctor reads it.",
    )
    doctor_parser.add_argument("--json", action="store_true", help="print the Checkup as JSON")
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse_arguments(sys.argv[1:] if argv is None else argv)
    try:
        if arguments.command in ROOT_COMMANDS and not paths.running_as_root():
            raise NotRoot(
                f"nebula {arguments.command} changes the base of the server: it runs as root alone. "
                f"Run it with sudo: sudo nebula {arguments.command} ..."
            )
        if arguments.command == "install":
            from . import preflight, session

            if paths.test_variable("NEBULA_FORGE_FOREGROUND"):
                return install.main(preflight.ssh_session_facts())
            return session.attach()
        if arguments.command == "session":
            from . import session

            return session.serve(arguments.job)
        if arguments.command == "ssh-reopen":
            from . import ssh_switch

            return ssh_switch.reopen_main()
        if arguments.command == "update" and not arguments.check:
            from . import session

            # An update applying in its session: the same command comes back to it, whatever it was given.
            connection = session.connect(session.UPDATE)
            if connection is not None:
                return session.attach(session.UPDATE, connection)
        if arguments.command == "update":
            if arguments.archive:
                update.update_from_archive(arguments.archive)
            elif arguments.check:
                update.check()
            else:
                update.update()
        if arguments.command == update.APPLY_COMMAND:
            from . import session

            if paths.test_variable("NEBULA_FORGE_FOREGROUND"):
                update.apply_release()
            else:
                return session.attach(session.UPDATE)
        if arguments.command == "configure":
            configure.run(arguments)
        if arguments.command == "export":
            recovery.export_command()
        if arguments.command == "doctor":
            return doctor.main(arguments.json)
    except ForgeError as error:
        print(style.error_line(sys.stderr, error), file=sys.stderr)
        return error.status
    except KeyboardInterrupt:
        print("\nnebula: interrupted: run the same command again, it starts again without harm", file=sys.stderr)
        return INTERRUPTED_STATUS
    return 0
