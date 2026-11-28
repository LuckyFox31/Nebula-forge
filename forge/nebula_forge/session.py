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

For the tests alone, NEBULA_FORGE_FOREGROUND=1 runs the assistant in the command itself, on its standard input and
output (sudo resets the environment: the owner never sets it).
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

from . import files, install, interact, paths, preflight, system
from .errors import ForgeError

UNIT = "nebula-forge-install"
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


def socket_path():
    return paths.run_dir() / SOCKET_NAME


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

def connect():
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.connect(str(socket_path()))
    except OSError:
        connection.close()
        return None
    return connection


def start():
    """Starts the session of the installation as a service of root, with the facts of the SSH session of the owner."""
    facts = preflight.ssh_session_facts()
    command = [
        "systemd-run", f"--unit={UNIT}", "--quiet", "--collect", "--service-type=exec",
        "--description=Installation of Nebula (sudo nebula install)",
        f"--setenv={preflight.FACTS_VARIABLE}={json.dumps(facts)}",
        f"--setenv=TERM={os.environ.get('TERM') or 'xterm-256color'}", "--setenv=LANG=C.UTF-8",
        "--", sys.executable, "-I", str(paths.forge_entry()), "session",
    ]
    result = system.run(command)
    if not result.ok:
        raise ForgeError(
            f"the session of the installation could not start ({result.said()}): systemctl status {UNIT} tells why"
        )
    deadline = time.monotonic() + WAIT_FOR_SESSION
    while time.monotonic() < deadline:
        connection = connect()
        if connection is not None:
            return connection
        time.sleep(0.1)
    raise ForgeError(f"the session of the installation did not open: journalctl -u {UNIT} tells why")


def window_size(descriptor):
    try:
        rows, columns, _, _ = struct.unpack("HHHH", fcntl.ioctl(descriptor, termios.TIOCGWINSZ, b"\0" * 8))
        if rows and columns:
            return rows, columns
    except OSError:
        pass
    return 24, 80


def attach():
    """Runs the assistant in its session, started if needed, and is its terminal until it ends or the owner leaves.
    Returns the exit code of the assistant, or 0 when the owner leaves it running."""
    connection = connect()
    if connection is None:
        connection = start()
    else:
        print("nebula: coming back to the installation in progress.", file=sys.stderr, flush=True)
    interactive = os.isatty(0)
    saved = termios.tcgetattr(0) if interactive else None
    resized = []
    previous_handler = signal.signal(signal.SIGWINCH, lambda *_: resized.append(True))
    try:
        if interactive:
            tty.setraw(0)
        return relay(connection, interactive, resized)
    finally:
        if saved is not None:
            termios.tcsetattr(0, termios.TCSADRAIN, saved)
        signal.signal(signal.SIGWINCH, previous_handler)
        connection.close()


def relay(connection, interactive, resized):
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
                print("\r\nnebula: the session of the installation ended without its result: "
                      f"journalctl -u {UNIT} tells why", file=sys.stderr, flush=True)
                return 1
            quiet_since = time.monotonic()
            for kind, payload in frames.feed(data):
                if kind == b"D":
                    os.write(1, payload)
                elif kind == b"X":
                    return STATUS.unpack(payload)[0]
                elif kind == b"B":
                    leave("another terminal took the installation")
                    return 0
        if not reading and time.monotonic() - quiet_since > QUIET:
            leave("the input ended")
            return 0


def leave(why):
    print(f"\r\nnebula: {why}: the installation goes on in its session on the server; run sudo nebula install again "
          "to come back to it.", file=sys.stderr, flush=True)


# The session, a service of root.

def run_assistant():
    """In the terminal of the session: the assistant, on that terminal."""
    sys.stdin = open(0, "r", encoding="utf-8", errors="replace", closefd=False)
    sys.stdout = open(1, "w", encoding="utf-8", buffering=1, closefd=False)
    sys.stderr = open(2, "w", encoding="utf-8", buffering=1, closefd=False)
    status = install.main(preflight.facts_from_environment())
    sys.stdout.flush()
    sys.stderr.flush()
    return status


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


def serve():
    folder = files.private_folder(paths.run_dir())
    path = folder / SOCKET_NAME
    if connect() is not None:
        raise ForgeError("the session of the installation is open already")
    path.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    mask = os.umask(0o177)
    try:
        listener.bind(str(path))
    finally:
        os.umask(mask)
    listener.listen(4)
    (folder / PID_NAME).write_text(f"{os.getpid()}\n")
    child, master = pty.fork()
    if child == 0:
        listener.close()
        status = 1
        try:
            status = run_assistant()
        except BaseException:
            traceback.print_exc()
        finally:
            os._exit(status)
    try:
        return serve_terminal(listener, master, child)
    finally:
        listener.close()
        path.unlink(missing_ok=True)
        (folder / PID_NAME).unlink(missing_ok=True)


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
