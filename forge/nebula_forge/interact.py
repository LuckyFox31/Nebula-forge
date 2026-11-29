"""What the assistant of nebula install says and asks, in the terminal.

Every step of the assistant talks to the owner through one Terminal: it never prints nor reads by itself, so that the
session of the installation (session.py) and the tests see the same thing. In the session, the input is a terminal
(a pty): an answer typed without echo stays off the screen. In the tests, the input is a pipe: each answer is one line
of the standard input, read in order, and a secret one too.

    ui.say(text)                          a line
    ui.ok(text), ui.warn(text)            a line marked as done, or as to be read before going on
    ui.ask(question, default, check)      an answer; check(answer) returns the value kept, or raises ValueError with
                                          what is wrong, and the question is asked again
    ui.confirm(question, default)         yes or no
    ui.secret(question, check)            an answer typed without echo, as a Secret; what was typed before the
                                          question is dropped, and erased from the screen with the echo the terminal
                                          gave it
    ui.pause(text)                        waits for Enter
    ui.clear_screen()                     erases the screen and what the terminal keeps of it; the session forgets
                                          what it would show again to a terminal that comes back (session.py)

When the input ends before an answer (a pipe, in the tests), NoAnswer stops the assistant: what was answered is kept.
"""

import contextlib
import sys

from . import style as styles
from .errors import ForgeError

# Erases what the terminal keeps above the screen (3J), then the screen (H, 2J). session.py looks for it.
CLEAR_SCREEN = "\x1b[3J\x1b[H\x1b[2J"
YES, NO = ("y", "yes"), ("n", "no")


class NoAnswer(ForgeError):
    """The input ended before an answer."""


class Secret:
    """An answer that is a secret: never printed, never kept in the resume state (state.py refuses it). Its value is
    read by reveal(), at the moment it is used."""

    __slots__ = ("_value",)

    def __init__(self, value):
        self._value = value

    def reveal(self):
        return self._value

    def __bool__(self):
        return bool(self._value)

    def __repr__(self):
        return "Secret('********')"

    __str__ = __repr__


class Terminal:
    def __init__(self, input=None, output=None):
        self.input = input or sys.stdin
        self.output = output or sys.stdout
        self._echo_was_turned_off = False
        # Colors and marks in a terminal alone: a pipe (the tests, a copied output) reads the plain sentences.
        self.style = styles.Style(self.output)

    def write(self, text):
        self.output.write(text)
        self.output.flush()

    def say(self, text=""):
        self.write(f"{text}\n")

    def heading(self, number, total, title, explanation):
        """The title of a step of the assistant, and the sentence that explains it."""
        style = self.style
        self.say()
        if style.enabled:
            done, left = style.rule * number, style.rule * (total - number)
            self.say(f"{style.cyan(done)}{style.dim(left)}  {style.dim(f'Step {number} of {total}')}")
            self.say(style.paint(title, "bold", "cyan"))
            self.say(style.dim(explanation))
        else:
            self.say(f"== Step {number} of {total}: {title} ==")
            self.say(explanation)
        self.say()

    def ok(self, text):
        """Something done, or right."""
        self.say(f"{self.style.green(self.style.ok)} {text}" if self.style.enabled else text)

    def warn(self, text):
        """Something the owner has to read before going on."""
        self.say(f"{self.style.yellow(self.style.warning)} {self.style.yellow(text)}" if self.style.enabled else text)

    def wrong(self, text):
        """An answer that is refused, with what is wrong."""
        self.say(f"{self.style.red(self.style.error)} {self.style.red(text)}" if self.style.enabled else text)

    def _question(self, question, hint=""):
        style = self.style
        if not style.enabled:
            return question, hint
        return f"{style.cyan('?')} {style.bold(question)}", style.dim(hint)

    def _read(self, prompt):
        self.write(prompt)
        line = self.input.readline()
        if not line:
            self.say()
            raise NoAnswer(
                "the input ended before an answer: run the same command again, the answers already given are kept"
            )
        return line.rstrip("\r\n")

    def ask(self, question, default=None, check=None):
        question, hint = self._question(question, f" [{default}]" if default not in (None, "") else "")
        while True:
            answer = self._read(f"{question}{hint}: ").strip()
            if not answer and default not in (None, ""):
                answer = str(default)
            if not answer:
                self.wrong("An answer is needed.")
                continue
            if check is None:
                return answer
            try:
                return check(answer)
            except ValueError as error:
                self.wrong(f"{error}")

    def confirm(self, question, default=None):
        question, hint = self._question(question, {True: "[Y/n]", False: "[y/N]", None: "[y/n]"}[default])
        while True:
            answer = self._read(f"{question} {hint} ").strip().lower()
            if not answer and default is not None:
                return default
            if answer in YES:
                return True
            if answer in NO:
                return False
            self.wrong("Answer y (yes) or n (no).")

    def secret(self, question, check=None):
        question, hint = self._question(question, " (hidden)")
        while True:
            with self._no_echo():
                answer = self._read(f"{question}{hint}: ").strip()
            if self._echo_was_turned_off:
                self.say()
            if not answer:
                self.wrong("An answer is needed.")
                continue
            if check is not None:
                try:
                    check(answer)
                except ValueError as error:
                    self.wrong(f"{error}")
                    continue
            return Secret(answer)

    @contextlib.contextmanager
    def _no_echo(self):
        """Turns the echo of a terminal off while the answer is typed; a pipe has none."""
        self._echo_was_turned_off = False
        try:
            descriptor = self.input.fileno()
        except (AttributeError, OSError, ValueError):
            descriptor = None
        if descriptor is None or not self.input.isatty():
            yield
            return
        import termios

        saved = termios.tcgetattr(descriptor)
        quiet = termios.tcgetattr(descriptor)
        quiet[3] &= ~(termios.ECHO | termios.ECHONL)
        try:
            typed_ahead = self._discard_typed_ahead(descriptor, saved)
            termios.tcsetattr(descriptor, termios.TCSAFLUSH, quiet)
            self._echo_was_turned_off = True
            if typed_ahead:
                # The terminal echoed it as it came, before the echo was off: off the screen, and out of what the
                # session shows again (session.py forgets what came before an erasure).
                self.clear_screen()
                self.say("What was typed before this question was discarded and erased from the screen: type the "
                         "answer now, once the question shows.")
            yield
        finally:
            termios.tcsetattr(descriptor, termios.TCSAFLUSH, saved)

    @staticmethod
    def _discard_typed_ahead(descriptor, saved):
        """Reads and drops what was typed before a question asked without echo: a token typed too early. Returns
        whether there was any. The terminal is read without waiting, line by line or not (a line not yet ended
        counts), its echo off; the settings are put back by the caller."""
        import os
        import termios

        drain = list(saved)
        drain[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON)
        drain[6] = list(saved[6])
        drain[6][termios.VMIN], drain[6][termios.VTIME] = 0, 0
        termios.tcsetattr(descriptor, termios.TCSANOW, drain)
        typed_ahead = False
        try:
            while os.read(descriptor, 4096):
                typed_ahead = True
        except OSError:
            pass
        return typed_ahead

    def pause(self, text="Press Enter to go on."):
        self._read(f"{self.style.dim(text)} ")

    def clear_screen(self):
        self.write(CLEAR_SCREEN)
