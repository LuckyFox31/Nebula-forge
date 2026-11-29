"""The programs of the system the steps of the assistant run, and what they read of it.

A program is always run with its arguments in a list, never through a shell, and never with a secret among them: a
secret goes on its standard input. It runs in the C locale (LC_ALL=C: what the Forge reads of it is never translated),
and is given up after a delay (DEFAULT_TIMEOUT, or timeout; None for one that may take long, as apt): a program that
hangs never freezes the assistant. The Checkup runs its own commands, which read, through it (doctor.System.run). The
tests put fake programs at the head of the PATH.
"""

import dataclasses
import os
import shlex
import shutil
import subprocess

from . import paths
from .errors import ForgeError

# Minutes an apt of the Forge waits for another apt to end.
APT_LOCK_MINUTES = 15
APT_LOCK = ["-o", f"DPkg::Lock::Timeout={APT_LOCK_MINUTES * 60}"]
# Seconds a program that asks nothing has to answer, unless its caller gives another delay.
DEFAULT_TIMEOUT = 600
TIMED_OUT = 124


@dataclasses.dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self):
        return self.returncode == 0

    def said(self):
        """What the program said, on one line, for a message."""
        return " ".join((self.stderr or self.stdout).split())[-500:]


def run(argv, check=False, input=None, env=None, what=None, timeout=DEFAULT_TIMEOUT):
    """Runs a program, in the C locale, given up after timeout seconds (None: never); with check, a ForgeError says
    what failed. A missing program answers 127, one that cannot be run 126, one given up 124 (timed_out)."""
    environment = {**os.environ, "LC_ALL": "C", **(env or {})}
    try:
        completed = subprocess.run(
            [str(part) for part in argv], capture_output=True, text=True, input=input, env=environment,
            stdin=None if input is not None else subprocess.DEVNULL, timeout=timeout,
        )
        result = Result(completed.returncode, completed.stdout, completed.stderr)
    except FileNotFoundError:
        result = Result(127, "", f"{argv[0]}: not found")
    except subprocess.TimeoutExpired:
        result = Result(TIMED_OUT, "", f"{argv[0]}: no answer in {timeout} seconds, given up", timed_out=True)
    except OSError as error:
        result = Result(126, "", f"{argv[0]}: cannot be run: {error.strerror or error}")
    if check and not result.ok:
        raise ForgeError(f"{what or shlex.join(str(part) for part in argv)} failed: {result.said()}")
    return result


def run_attached(argv):
    """Runs a program in the terminal of the Forge, as it is: the program reads and writes it itself, so that what the
    owner types to it (the code of claude auth login) never passes through the Forge. Returns its exit code."""
    try:
        return subprocess.run([str(part) for part in argv]).returncode
    except FileNotFoundError:
        return 127


def which(program):
    return shutil.which(program)


def apt_install(*packages):
    """Installs packages of Ubuntu, waiting for another apt to end."""
    run(["apt-get", *APT_LOCK, "install", "-y", "--no-install-recommends", *packages], check=True,
        env={"DEBIAN_FRONTEND": "noninteractive"}, what=f"Installing {', '.join(packages)}", timeout=None)


def os_release():
    """The fields of /etc/os-release, unquoted; empty when it is missing."""
    fields = {}
    try:
        text = paths.os_release_file().read_text()
    except OSError:
        return fields
    for line in text.splitlines():
        name, equal, value = line.partition("=")
        if equal and name.strip() and not name.startswith("#"):
            try:
                fields[name.strip()] = " ".join(shlex.split(value)) if value.strip() else ""
            except ValueError:
                fields[name.strip()] = value.strip()
    return fields
