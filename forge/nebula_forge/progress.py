"""What the owner sees while the roles are applied, in a terminal: one line per role, with its tasks, its changes and
its duration, and the task in progress with the time it takes; never the output of Ansible, which the owner does not
have to read (ADR 0038). A task that fails is shown whole, as Ansible wrote it, secrets masked by the caller.

Out of a terminal (a pipe, the tests, a copied output), Plain writes what Ansible writes, line by line.

    display = progress.display(stream)
    display.line(text)      a line of Ansible, already masked, without its end of line
    display.tick()          nothing came for a moment: the time of the task in progress goes on
    display.close()         the end of the run, whatever its result
"""

import re
import shutil
import time

from . import style as styles

COLOR = re.compile(r"\x1b\[[0-9;]*m")
HEADER = re.compile(r"^(?P<kind>PLAY RECAP|PLAY|TASK|RUNNING HANDLER)(?: \[(?P<name>.*)\])?(?: |$)")
RESULT = re.compile(r"^(?P<result>ok|changed|skipping|fatal|failed|included|rescued): \[")
IGNORED = "...ignoring"
# The tasks of the playbook itself, before its roles; the handlers, which restart what the roles changed.
PREPARATION, HANDLERS = "preparation", "restarts"
WIDEST = 100


def display(stream):
    return Compact(stream) if styles.has_colors(stream) else Plain(stream)


class Plain:
    def __init__(self, stream):
        self.stream = stream

    def line(self, text):
        self.stream.write(f"{text}\n")
        self.stream.flush()

    def tick(self):
        pass

    def close(self):
        pass


class Compact:
    def __init__(self, stream, clock=time.monotonic):
        self.stream = stream
        self.style = styles.Style(stream)
        self.clock = clock
        self.started = clock()
        self.group = None  # the role in progress
        self.group_started = self.task_started = self.started
        self.tasks = self.changed = self.total_tasks = 0
        self.task = None
        self.block = []  # the lines of the task in progress, as Ansible wrote them
        self.block_failed = self.block_changed = self.group_failed = False
        self.frame = 0
        self.live = False  # whether the line of the task in progress is on the screen
        self.stray = []  # what Ansible wrote out of any task: shown when it ends without its recap
        self.recap_seen = False

    def write(self, text):
        self.stream.write(text)
        self.stream.flush()

    def erase_live(self):
        if self.live:
            self.write(styles.REWRITE)
            self.live = False

    def show_live(self):
        if self.group is None:
            return
        style = self.style
        self.frame += 1
        mark = style.spinner[self.frame % len(style.spinner)]
        clock = styles.duration(self.clock() - self.task_started)
        width = min(shutil.get_terminal_size((80, 24)).columns, WIDEST) - 1
        room = max(width - len(self.group) - len(clock) - 9, 8)
        task = self.task or ""
        if len(task) > room:
            task = task[:room - 1] + "…" if style.ok == "✓" else task[:room]
        self.write(f"{styles.REWRITE}  {style.cyan(mark)} {style.bold(self.group)} {style.dim(style.arrow)} {task}  "
                   f"{style.dim(clock)}")
        self.live = True

    def end_task(self):
        """The task in progress is over: counted, and shown whole when it failed without being ignored."""
        if self.task is None:
            return
        if self.block_changed:
            self.changed += 1
        if self.block_failed:
            self.group_failed = True
            self.erase_live()
            self.write("\n" + "\n".join(self.block) + "\n\n")
        self.task, self.block, self.block_failed, self.block_changed = None, [], False, False

    def end_group(self):
        self.end_task()
        if self.group is None:
            return
        style = self.style
        self.erase_live()
        mark = style.red(style.error) if self.group_failed else style.green(style.ok)
        tasks = f"{self.tasks} task{'s' if self.tasks != 1 else ''}"
        changes = f" {style.separator} {style.yellow(f'{self.changed} changed')}" if self.changed else ""
        clock = styles.duration(self.clock() - self.group_started)
        self.write(f"  {mark} {style.bold(f'{self.group:<15}')} {style.dim(tasks)}{changes} "
                   f"{style.dim(f'{style.separator} {clock}')}\n")
        self.group, self.tasks, self.changed, self.group_failed = None, 0, 0, False

    def line(self, text):
        plain = COLOR.sub("", text)
        header = HEADER.match(plain)
        if header:
            self.header(header["kind"], header["name"] or "")
            if header["kind"] in ("TASK", "RUNNING HANDLER"):
                self.block.append(text)
            return
        if self.task is None:
            self.stray.append(text)
            return
        self.block.append(text)
        result = RESULT.match(plain)
        if result and result["result"] in ("fatal", "failed"):
            self.block_failed = True
        elif result and result["result"] == "changed":
            self.block_changed = True
        elif plain.strip() == IGNORED:
            self.block_failed = False

    def header(self, kind, name):
        if kind in ("PLAY", "PLAY RECAP"):
            self.end_group()
            self.recap_seen = self.recap_seen or kind == "PLAY RECAP"
            return
        self.end_task()
        role, separator, task = name.partition(" : ")
        if kind == "RUNNING HANDLER":
            group, task = HANDLERS, task if separator else name
        elif separator:
            group = role
        else:
            group, task = PREPARATION, name
        if group != self.group:
            self.end_group()
            self.group, self.group_started = group, self.clock()
        self.task, self.task_started = task, self.clock()
        self.tasks += 1
        self.total_tasks += 1
        self.show_live()

    def tick(self):
        if self.live:
            self.show_live()

    def close(self):
        self.end_group()
        style = self.style
        if not self.recap_seen and self.stray:
            # Ansible stopped before its roles (an error of its own): what it said is all there is to read.
            self.write("\n".join(self.stray) + "\n")
        clock = styles.duration(self.clock() - self.started)
        tasks = f"{self.total_tasks} task{'s' if self.total_tasks != 1 else ''}"
        self.write(f"  {style.dim(f'{tasks} in {clock}')}\n")
