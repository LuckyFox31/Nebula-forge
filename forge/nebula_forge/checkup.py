"""The Checkup at the end of the installation: a step of nebula install (ADR 0038, #250, doctor.py).

The Forge reads the server, without changing anything, check by check (doctor.run_checkup). A check that fails stops
the installation: the owner fixes what it says, then runs sudo nebula install again, which runs this step alone again.
Nothing generated is shown before the Checkup passed: the final screen (final.py, #253) comes after it.
"""

from . import doctor
from .errors import ForgeError

NAME = "checkup"
TITLE = "Checkup"
EXPLANATION = "The Forge reads the server, without changing anything, to check that it is safe."


def run(ctx):
    if not doctor.run_checkup(stream=ctx.ui.output):
        raise ForgeError("a check of the Checkup above fails: fix what it says, then run sudo nebula install again, "
                         "which runs the Checkup again")
