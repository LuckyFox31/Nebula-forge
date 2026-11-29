"""The colors and the marks of what the Forge writes, in a terminal alone.

A pipe, a file, a terminal that says it has no color (NO_COLOR, TERM=dumb) receive the plain text: the tests and a
copied output read the same sentences. The marks fall back to ASCII where the output is not UTF-8.

    style = Style(stream)
    style.bold(text), style.dim(text), style.red(text), style.green(text), style.yellow(text), style.cyan(text)
    style.ok, style.warning, style.error, style.arrow       marks
    style.enabled                                           whether the stream is a terminal with colors
"""

import os

RESET = "\x1b[0m"
CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}
# Erases the line the cursor is on, and puts it back at its start: a line written again in place.
REWRITE = "\r\x1b[2K"


def has_colors(stream):
    try:
        terminal = stream.isatty()
    except (AttributeError, ValueError):
        return False
    return terminal and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


class Style:
    def __init__(self, stream):
        self.enabled = has_colors(stream)
        utf8 = (getattr(stream, "encoding", None) or "").lower().replace("-", "") == "utf8"
        self.ok, self.warning, self.error, self.arrow, self.separator, self.rule = (
            ("✓", "!", "✗", "›", "·", "━") if utf8 else ("ok", "!", "x", ">", "-", "="))
        self.spinner = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏" if utf8 else "|/-\\"

    def paint(self, text, *names):
        if not self.enabled or not text:
            return text
        return f"\x1b[{';'.join(CODES[name] for name in names)}m{text}{RESET}"

    def bold(self, text):
        return self.paint(text, "bold")

    def dim(self, text):
        return self.paint(text, "dim")

    def red(self, text):
        return self.paint(text, "red")

    def green(self, text):
        return self.paint(text, "green")

    def yellow(self, text):
        return self.paint(text, "yellow")

    def cyan(self, text):
        return self.paint(text, "cyan")


def duration(seconds):
    """A duration as the owner reads it: 8s, 1m05s, 1h02m."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"


def error_line(stream, message):
    """An error of the Forge, as its last line: nebula: error: ..., red in a terminal."""
    style = Style(stream)
    return f"{style.paint('nebula: error:', 'bold', 'red')} {message}"
