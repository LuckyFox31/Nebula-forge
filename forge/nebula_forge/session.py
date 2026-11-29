"""The session of nebula install: the assistant goes on when the SSH session of the owner is cut, and the same command
run again comes back to it (ADR 0038, #246).

sudo nebula install does not run the assistant itself. It starts, once, a service of root (systemd-run, unit
nebula-forge-install), outside of the session of the owner: logind does not end it at the logout, and it belongs to
no user, so that the initial user can be removed at the end of the installation (#248). The service runs the assistant
in a terminal of its own (a pty) and opens a socket of root alone, /run/nebula-forge/install.sock, 0600 in a folder
0700. The command of the owner is a terminal of that session: what he types goes to the assistant, what it prints comes
back. When SSH is cut, the assistant waits for its answer; sudo nebula install, run again from any SSH session,
finds the socket and comes back to it, the screen as it was.

The session keeps what it printed since the last clear_screen (interact.CLEAR_SCREEN) to show it again to a terminal
that comes back, in its memory alone; a step that shows a secret once clears the screen after it, and the session
forgets it then. Once the assistant has ended, the session waits up to an hour for a terminal to show its end, then
stops. A second terminal takes the session from the first.

Frames on the socket: one byte of kind, four of length (big-endian), the payload.
    terminal -> session:  D data typed; W the size of the window (rows, columns)
    session -> terminal:  D data printed; X the exit code of the assistant; B another terminal took the session

Facts of the SSH session of the owner (preflight.ssh_session_facts) are read by his command and given to the service
in its environment: the service, under systemd, is in no SSH session.

The application of a new version (update-apply, by sudo nebula update and --from) runs the same way, in a session of
its own (unit nebula-forge-update, /run/nebula-forge/update.sock): a role that restarts WireGuard or sshd may cut the
SSH session of the owner, never Ansible in the middle of the roles, whose handlers would be lost. sudo nebula update run
again comes back to it while it runs, or shows how it ended.

For the tests alone, NEBULA_FORGE_FOREGROUND=1 runs the assistant, or the application, in the command itself, on its
standard input and output (ignored as root: paths.test_variable).
"""

import fcntl
import json
import os
import pty
import select
import signal
import socket
import struct
import sys
import termios
import time
import traceback
import tty

from . import files, install, interact, paths, preflight, style, system
from .errors import ForgeError

INSTALL, UPDATE = "install", "update"
# The jobs that run in a session: the unit of each, and what the owner runs again to come back to it.
JOBS = {
    INSTALL: {"unit": "nebula-forge-install", "what": "the installation", "again": "sudo nebula install"},
    UPDATE: {"unit": "nebula-forge-update", "what": "the update", "again": "sudo nebula update"},
}
UNIT = JOBS[INSTALL]["unit"]
# needrestart, which Ubuntu runs after its automatic upgrades (unattended-upgrades), restarts the services that use a
# library it upgraded: a session of the Forge is never one of them, or an upgrade of Ubuntu would cut the assistant in
# the middle of a step. Its settings are read from this folder, when needrestart is installed.
NEEDRESTART_FOLDER = "/etc/needrestart/conf.d"
NEEDRESTART_FILE = "nebula-forge.conf"
NEEDRESTART_RULE = (
    "# Written by nebula (nebula-forge): do not edit by hand\n"
    "# needrestart never restarts a session of the Forge: sudo nebula install, sudo nebula update.\n"
    "$nrconf{override_rc}{qr(^nebula-forge-(install|update)\\.service$)} = 0;\n"
)
SOCKET_NAME = "install.sock"
PID_NAME = "install.pid"
REPLAY_LIMIT = 256 * 1024
WAIT_FOR_SESSION = 15
KEEP_ENDED = 3600
# A terminal whose input is a pipe and ended leaves once the session printed nothing for this long.
QUIET = 2.0
HEADER = struct.Struct(">cI")
WINDOW = struct.Struct(">HH")
STATUS = struct.Struct(">i")
CLEAR = interact.CLEAR_SCREEN.encode()


def socket_path(job=INSTALL):
    return paths.run_dir() / f"{job}.sock"


def pid_path(job=INSTALL):
    return paths.run_dir() / f"{job}.pid"


def send(connection, kind, payload=b""):
    connection.sendall(HEADER.pack(kind, len(payload)) + payload)


class Frames:
    """Cuts what a socket gives into frames."""

    def __init__(self):
        self.buffer = b""

    def feed(self, data):
        self.buffer += data
        while len(self.buffer) >= HEADER.size:
            kind, length = HEADER.unpack_from(self.buffer)
            if len(self.buffer) < HEADER.size + length:
                return
            payload = self.buffer[HEADER.size:HEADER.size + length]
            self.buffer = self.buffer[HEADER.size + length:]
            yield kind, payload


# The command of the owner.

def connect(job=INSTALL):
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.connect(str(socket_path(job)))
    except OSError:
        connection.close()
        return None
    return connection


def keep_from_needrestart():
    """Tells needrestart to leave the sessions of the Forge alone, before one starts. Nothing where needrestart is not
    installed."""
    folder = paths.system_path(NEEDRESTART_FOLDER)
    if not folder.is_dir():
        return
    path = folder / NEEDRESTART_FILE
    try:
        if path.read_text() == NEEDRESTART_RULE:
            return
    except OSError:
        pass
    files.write_public(path, NEEDRESTART_RULE)


def start(job=INSTALL):
    """Starts the session of a job as a service of root; that of the installation with the facts of the SSH session
    of the owner. The service runs the Forge of this release: for an update, the release just unpacked."""
    unit, what = JOBS[job]["unit"], JOBS[job]["what"]
    options = []
    if job == INSTALL:
        options = [f"--setenv={preflight.FACTS_VARIABLE}={json.dumps(preflight.ssh_session_facts())}"]
    command = [
        "systemd-run", f"--unit={unit}", "--quiet", "--collect", "--service-type=exec",
        f"--description={what.capitalize()} of Nebula ({JOBS[job]['again']})", *options,
        f"--setenv=TERM={os.environ.get('TERM') or 'xterm-256color'}", "--setenv=LANG=C.UTF-8",
        "--", sys.executable, "-I", str(paths.forge_entry()), "session", job,
    ]
    keep_from_needrestart()
    result = system.run(command)
    if not result.ok:
        raise ForgeError(f"the session of {what} could not start ({result.said()}): systemctl status {unit} tells why")
    deadline = time.monotonic() + WAIT_FOR_SESSION
    while time.monotonic() < deadline:
        connection = connect(job)
        if connection is not None:
            return connection
        time.sleep(0.1)
    raise ForgeError(f"the session of {what} did not open: journalctl -u {unit} tells why")


def window_size(descriptor):
    try:
        rows, columns, _, _ = struct.unpack("HHHH", fcntl.ioctl(descriptor, termios.TIOCGWINSZ, b"\0" * 8))
        if rows and columns:
            return rows, columns
    except OSError:
        pass
    return 24, 80


def attach(job=INSTALL, connection=None):
    """Runs the job in its session, started if needed, and is its terminal until it ends or the owner leaves. Returns
    the exit code of the job, or 0 when the owner leaves it running."""
    connection = connection or connect(job)
    if connection is None:
        connection = start(job)
    else:
        print(f"nebula: coming back to {JOBS[job]['what']} in progress.", file=sys.stderr, flush=True)
    interactive = os.isatty(0)
    saved = termios.tcgetattr(0) if interactive else None
    resized = []
    previous_handler = signal.signal(signal.SIGWINCH, lambda *_: resized.append(True))
    try:
        if interactive:
            tty.setraw(0)
        return relay(connection, interactive, resized, job)
    finally:
        if saved is not None:
            termios.tcsetattr(0, termios.TCSADRAIN, saved)
        signal.signal(signal.SIGWINCH, previous_handler)
        connection.close()


def relay(connection, interactive, resized, job=INSTALL):
    send(connection, b"W", WINDOW.pack(*window_size(0 if interactive else 1)))
    frames = Frames()
    reading = True
    quiet_since = time.monotonic()
    while True:
        if resized:
            resized.clear()
            send(connection, b"W", WINDOW.pack(*window_size(0)))
        try:
            ready, _, _ = select.select([connection] + ([0] if reading else []), [], [], 0.2)
        except InterruptedError:
            continue
        if 0 in ready:
            data = os.read(0, 65536)
            if data:
                send(connection, b"D", data)
            else:
                reading = False
                quiet_since = time.monotonic()
        if connection in ready:
            data = connection.recv(65536)
            if not data:
                print(f"\r\nnebula: the session of {JOBS[job]['what']} ended without its result: "
                      f"journalctl -u {JOBS[job]['unit']} tells why", file=sys.stderr, flush=True)
                return 1
            quiet_since = time.monotonic()
            for kind, payload in frames.feed(data):
                if kind == b"D":
                    os.write(1, payload)
                elif kind == b"X":
                    return STATUS.unpack(payload)[0]
                elif kind == b"B":
                    leave(f"another terminal took {JOBS[job]['what']}", job)
                    return 0
        # An update asks nothing: an input that ended (a pipe) leaves its terminal waiting for its end.
        if not reading and job != UPDATE and time.monotonic() - quiet_since > QUIET:
            leave("the input ended", job)
            return 0


def leave(why, job=INSTALL):
    print(f"\r\nnebula: {why}: {JOBS[job]['what']} goes on in its session on the server; run {JOBS[job]['again']} "
          "again to come back to it.", file=sys.stderr, flush=True)


# The session, a service of root.

def run_assistant(job=INSTALL):
    """In the terminal of the session: the assistant, or the application of the update, on that terminal."""
    sys.stdin = open(0, "r", encoding="utf-8", errors="replace", closefd=False)
    sys.stdout = open(1, "w", encoding="utf-8", buffering=1, closefd=False)
    sys.stderr = open(2, "w", encoding="utf-8", buffering=1, closefd=False)
    if job == UPDATE:
        status = run_update()
    else:
        status = install.main(preflight.facts_from_environment())
    sys.stdout.flush()
    sys.stderr.flush()
    return status


def run_update():
    """update-apply in the session, its errors said as the command says them (cli.py)."""
    from . import update

    try:
        update.apply_release()
    except ForgeError as error:
        print(style.error_line(sys.stderr, error), file=sys.stderr)
        return error.status
    except KeyboardInterrupt:
        print("\nnebula: interrupted: run sudo nebula update again, it goes on without harm", file=sys.stderr)
        return 130
    return 0


def remember_screen(screen, data):
    """What a terminal that comes back sees again: the output since the last clear of the screen, bounded. The clear
    may come cut between two reads of the terminal: it is looked for across them."""
    joined = bytes(screen[-(len(CLEAR) - 1):]) + data
    position = joined.rfind(CLEAR)
    if position >= 0:
        screen[:] = joined[position:]
    else:
        screen += data
    if len(screen) > REPLAY_LIMIT:
        del screen[:len(screen) - REPLAY_LIMIT]


def serve(job=INSTALL):
    folder = files.private_folder(paths.run_dir())
    path = socket_path(job)
    if connect(job) is not None:
        raise ForgeError(f"the session of {JOBS[job]['what']} is open already")
    path.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    mask = os.umask(0o177)
    try:
        listener.bind(str(path))
    finally:
        os.umask(mask)
    listener.listen(4)
    pid_path(job).write_text(f"{os.getpid()}\n")
    child, master = pty.fork()
    if child == 0:
        listener.close()
        status = 1
        try:
            status = run_assistant(job)
        except BaseException:
            traceback.print_exc()
        finally:
            os._exit(status)
    try:
        return serve_terminal(listener, master, child)
    finally:
        listener.close()
        path.unlink(missing_ok=True)
        pid_path(job).unlink(missing_ok=True)


def serve_terminal(listener, master, child):
    screen = bytearray()
    terminal, frames = None, Frames()
    ended, ended_at = None, None

    def drop():
        nonlocal terminal
        if terminal is not None:
            terminal.close()
            terminal = None

    while True:
        watched = [listener] + ([master] if ended is None else []) + ([terminal] if terminal else [])
        try:
            ready, _, _ = select.select(watched, [], [], 0.5)
        except InterruptedError:
            continue
        if listener in ready:
            arriving, _ = listener.accept()
            if terminal is not None:
                try:
                    send(terminal, b"B")
                except OSError:
                    pass
                drop()
            terminal, frames = arriving, Frames()
            try:
                send(terminal, b"D", bytes(screen))
            except OSError:
                drop()
        if master in ready:
            try:
                data = os.read(master, 65536)
            except OSError:
                data = b""
            if data:
                remember_screen(screen, data)
                if terminal is not None:
                    try:
                        send(terminal, b"D", data)
                    except OSError:
                        drop()
            else:
                ended = finish(child)
                ended_at = time.monotonic()
        if ended is None:
            exited, status = os.waitpid(child, os.WNOHANG)
            if exited:
                # The assistant ended; what it printed last is still in the terminal.
                remember_rest(master, screen, terminal)
                ended, ended_at = os.waitstatus_to_exitcode(status), time.monotonic()
                child = None
        if terminal is not None and terminal in ready:
            try:
                data = terminal.recv(65536)
            except OSError:
                data = b""
            if not data:
                drop()
            else:
                for kind, payload in frames.feed(data):
                    if kind == b"D" and ended is None:
                        os.write(master, payload)
                    elif kind == b"W":
                        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", *WINDOW.unpack(payload), 0, 0))
        if ended is not None:
            if terminal is not None:
                try:
                    send(terminal, b"X", STATUS.pack(ended))
                except OSError:
                    pass
                drop()
                return 0
            if time.monotonic() - ended_at > KEEP_ENDED:
                return 0


def remember_rest(master, screen, terminal):
    flags = fcntl.fcntl(master, fcntl.F_GETFL)
    fcntl.fcntl(master, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    while True:
        try:
            data = os.read(master, 65536)
        except OSError:
            return
        if not data:
            return
        remember_screen(screen, data)
        if terminal is not None:
            try:
                send(terminal, b"D", data)
            except OSError:
                return


def finish(child):
    _, status = os.waitpid(child, 0)
    return os.waitstatus_to_exitcode(status)
