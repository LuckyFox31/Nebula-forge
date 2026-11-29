"""The resume state of the Forge: what each step reached, so that an interrupted Forge starts again where it stopped.

One file of root, /var/lib/nebula-forge/state.json (0600), written whole at each change. It never holds a secret: a step
records its status, its dates and short details (a release, a count of changes), never a value of the configuration.
The lock next to it keeps a second Forge from running at the same time; the system releases it when the Forge dies,
so an interruption never leaves it taken.

    {"forge_state": 1, "steps": {"<step>": {"status": "running|done|failed", "started_at": ..., "finished_at": ...,
                                            "answers": {"<name>": ...}}}}

A step still "running" when a Forge starts was interrupted: killed, or cut with its SSH session.

The answers of a step are what the owner already said to the assistant (nebula install), kept through the changes of
its status so that a step taken up again never asks twice. They are short facts too: a secret is never an answer here,
it goes into the configuration of root (install.Context.save_settings), or is asked again.
"""

import contextlib
import datetime
import fcntl
import json
import os
import pathlib

from . import files, paths
from .errors import Busy, ForgeError

FORMAT = 1
RUNNING, DONE, FAILED = "running", "done", "failed"
# Details are short facts, never a structure that could carry a value of the configuration.
DETAIL_TYPES = (str, int, bool, type(None))


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class State:
    def __init__(self, path=None):
        self.path = pathlib.Path(path or paths.state_file())
        self.steps = self._load()

    def _load(self):
        if not self.path.is_file():
            return {}
        files.check_private(self.path)
        try:
            document = json.loads(self.path.read_text())
        except (OSError, ValueError) as error:
            raise ForgeError(f"the resume state {self.path} is unreadable: {error}") from None
        if not isinstance(document, dict) or document.get("forge_state") != FORMAT:
            raise ForgeError(f"{self.path} is not a resume state of this Forge")
        return document.get("steps", {})

    def _save(self):
        files.write_private(self.path, json.dumps({"forge_state": FORMAT, "steps": self.steps}, indent=2) + "\n")

    def status(self, step):
        return self.steps.get(step, {}).get("status")

    def interrupted(self, step):
        """Whether the step was cut by the end of a previous Forge, without finishing nor failing."""
        return self.status(step) == RUNNING

    def get(self, step):
        return dict(self.steps.get(step, {}))

    @staticmethod
    def _check(step, details, what="detail"):
        for name, value in details.items():
            if not isinstance(value, DETAIL_TYPES):
                raise TypeError(f"{what} {name} of the step {step} must be a short fact, not {type(value).__name__}")

    def _set(self, step, status, details):
        self._check(step, details)
        if "answers" in details:
            raise TypeError(f"answers is not a detail of the step {step}: remember() keeps them")
        entry = {"status": status, **details}
        answers = self.steps.get(step, {}).get("answers")
        if answers:
            entry["answers"] = answers
        if status == RUNNING:
            entry["started_at"] = _now()
        else:
            entry["started_at"] = self.steps.get(step, {}).get("started_at")
            entry["finished_at"] = _now()
        self.steps[step] = entry
        self._save()

    def answers(self, step):
        """What the owner already answered in this step."""
        return dict(self.steps.get(step, {}).get("answers", {}))

    def remember(self, step, name, value):
        """Keeps an answer of the step, at once: a short fact, never a secret (install.Secret is refused)."""
        self._check(step, {name: value}, "answer")
        entry = self.steps.setdefault(step, {})
        entry.setdefault("answers", {})[name] = value
        self._save()

    def forget(self, step, name):
        entry = self.steps.get(step, {})
        if name in entry.get("answers", {}):
            del entry["answers"][name]
            if not entry["answers"]:
                del entry["answers"]
            self._save()

    def begin(self, step, **details):
        self._set(step, RUNNING, details)

    def done(self, step, **details):
        self._set(step, DONE, details)

    def failed(self, step, reason, **details):
        self._set(step, FAILED, {"reason": reason, **details})

    @contextlib.contextmanager
    def step(self, step, **details):
        """Runs a step: running while it lasts, then done, or failed with the reason (interrupted on ^C). The caller adds
        the details of its end to the dictionary it receives."""
        self.begin(step, **details)
        end = {}
        try:
            yield end
        except KeyboardInterrupt:
            self.failed(step, "interrupted", **end)
            raise
        except Exception as error:
            self.failed(step, str(error) if isinstance(error, ForgeError) else type(error).__name__, **end)
            raise
        self.done(step, **end)

    @contextlib.contextmanager
    def lock(self):
        """Holds the lock of the Forge, or refuses at once when another Forge holds it."""
        folder = files.private_folder(self.path.parent)
        descriptor = os.open(folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Busy("another nebula command of the base is running on this server: wait for its end") from None
            # What the previous Forge left, read once it can no longer change.
            self.steps = self._load()
            yield self
        finally:
            os.close(descriptor)
