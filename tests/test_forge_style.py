"""Tests of the colors and marks of the Forge (forge/nebula_forge/style.py, interact.py, progress.py): in a terminal
alone, never in a pipe nor where the terminal says it has no color; the sentences stay the same.

Run from the root of nebula-forge (standard library only; pytest runs them too):
    python3 -m unittest discover tests
"""

import io
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "forge"))

from nebula_forge import interact, progress, style  # noqa: E402

COLOR = re.compile(r"\x1b\[[0-9;]*m")


class Screen(io.StringIO):
    """A terminal, or a pipe, that keeps what was written to it."""

    encoding = "utf-8"

    def __init__(self, terminal=True):
        super().__init__()
        self.terminal = terminal

    def isatty(self):
        return self.terminal


class Colors(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("NO_COLOR", None)
        os.environ["TERM"] = "xterm-256color"

    def test_a_terminal_alone_has_colors(self):
        self.assertTrue(style.has_colors(Screen()))
        self.assertFalse(style.has_colors(Screen(terminal=False)))
        os.environ["NO_COLOR"] = "1"
        self.assertFalse(style.has_colors(Screen()))
        del os.environ["NO_COLOR"]
        os.environ["TERM"] = "dumb"
        self.assertFalse(style.has_colors(Screen()))

    def test_a_pipe_reads_the_plain_sentences(self):
        screen = Screen(terminal=False)
        ui = interact.Terminal(input=io.StringIO("\n"), output=screen)
        ui.heading(2, 8, "Devices", "The Devices of the owner.")
        ui.ok("Done already.")
        ui.warn("Read this.")
        self.assertTrue(ui.confirm("Go on?", default=True))
        self.assertEqual(screen.getvalue(),
                         "\n== Step 2 of 8: Devices ==\nThe Devices of the owner.\n\nDone already.\nRead this.\n"
                         "Go on? [Y/n] ")

    def test_a_terminal_reads_the_same_sentences_with_colors_and_marks(self):
        screen = Screen()
        ui = interact.Terminal(input=io.StringIO("maybe\ny\n\n"), output=screen)
        ui.heading(2, 8, "Devices", "The Devices of the owner.")
        ui.ok("Done already.")
        self.assertTrue(ui.confirm("Go on?"))
        self.assertEqual(ui.ask("Name", default="phone"), "phone")
        written = screen.getvalue()
        self.assertIn("\x1b[1;36mDevices\x1b[0m", written)
        self.assertIn("\x1b[1mGo on?\x1b[0m", written)
        plain = COLOR.sub("", written)
        self.assertIn("━━━━━━━━  Step 2 of 8\nDevices\nThe Devices of the owner.\n", plain)
        self.assertIn("✓ Done already.\n", plain)
        self.assertIn("? Go on? [y/n] ✗ Answer y (yes) or n (no).\n? Go on? [y/n] ", plain)
        self.assertIn("? Name [phone]: ", plain)

    def test_marks_in_ascii_where_the_output_is_not_utf8(self):
        screen = Screen()
        screen.encoding = "ascii"
        marks = style.Style(screen)
        (marks.ok + marks.error + marks.arrow + marks.separator + marks.rule + marks.spinner).encode("ascii")

    def test_a_duration_as_the_owner_reads_it(self):
        self.assertEqual([style.duration(seconds) for seconds in (0, 59.9, 65, 3725)], ["0s", "59s", "1m05s", "1h02m"])


class Progress(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("NO_COLOR", None)
        os.environ["TERM"] = "xterm-256color"

    def test_a_pipe_reads_what_ansible_writes(self):
        screen = Screen(terminal=False)
        display = progress.display(screen)
        for line in ("TASK [base : Install] ***", "ok: [server]"):
            display.line(line)
        display.tick()
        display.close()
        self.assertEqual(screen.getvalue(), "TASK [base : Install] ***\nok: [server]\n")

    def test_the_time_of_the_task_in_progress_goes_on(self):
        now = [0]
        screen = Screen()
        display = progress.Compact(screen, clock=lambda: now[0])
        display.line("TASK [observatory : Build the Observatory] ***")
        now[0] = 130
        display.tick()
        self.assertTrue(COLOR.sub("", screen.getvalue()).endswith("observatory › Build the Observatory  2m10s"))
        display.line("changed: [server]")
        now[0] = 135
        display.close()
        plain = COLOR.sub("", screen.getvalue())
        self.assertTrue(plain.endswith("  ✓ observatory     1 task · 1 changed · 2m15s\n  1 task in 2m15s\n"), plain)

    def test_what_ansible_says_before_its_roles_is_shown_when_it_stops_there(self):
        screen = Screen()
        display = progress.display(screen)
        display.line("ERROR! the playbook could not be read")
        display.close()
        self.assertIn("ERROR! the playbook could not be read\n", screen.getvalue())

    def test_a_long_task_name_is_cut_to_the_width_of_the_terminal(self):
        screen = Screen()
        display = progress.Compact(screen, clock=lambda: 0)
        with mock.patch.object(progress.shutil, "get_terminal_size", return_value=os.terminal_size((40, 24))):
            display.line(f"TASK [base : {'A very long name of a task ' * 5}] ***")
        shown = COLOR.sub("", screen.getvalue()).rpartition("\x1b[2K")[2]
        self.assertLessEqual(len(shown), 39)
        self.assertTrue(shown.rstrip().endswith("…  0s"), shown)


if __name__ == "__main__":
    unittest.main()
