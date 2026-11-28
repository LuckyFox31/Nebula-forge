"""The Checkup at the end of the installation: a step of nebula install (ADR 0038, #250, doctor.py).

The Forge reads the server, without changing anything, check by check (doctor.run_checkup). A check that fails stops
the installation: the owner fixes what it says, then runs sudo nebula install again, which runs this step alone again.

Until the Recovery Kit and the final screen come (#253, after this step), this step ends the installation: once the
Checkup passed, it shows where to reach Nebula and the passwords the Forge generated, once, then erases them from the
screen.
"""

from . import doctor, finish
from .errors import ForgeError

NAME = "checkup"
TITLE = "Checkup"
EXPLANATION = (
    "The Forge reads the server, without changing anything, to check that it is safe, then shows where to reach Nebula "
    "and the passwords it generated."
)
# The last step until #253 adds the Recovery Kit and the final screen after it, which then carries this flag.
ENDS_INSTALLATION = True


def run(ctx):
    ui = ctx.ui
    if not doctor.run_checkup(stream=ui.output):
        raise ForgeError("a check of the Checkup above fails: fix what it says, then run sudo nebula install again, "
                         "which runs the Checkup again")
    final_screen(ctx)


def final_screen(ctx):
    """Where to reach Nebula, and what the owner keeps, shown once (#253 replaces it with its own final screen)."""
    ui = ctx.ui
    secrets = finish.to_show(ctx)
    ui.say()
    ui.say("Nebula is installed.")
    ui.say()
    for what, address, how in finish.addresses(ctx.settings):
        ui.say(f"    {what:<12} {address}   ({how})")
    ui.say()
    if secrets:
        ui.say("Keep these in your password manager, apart from the server: they are shown once, then erased from the "
               "screen.")
        ui.say()
        width = max(len(what) for what, _ in secrets)
        for what, secret in secrets:
            ui.say(f"    {what:<{width}}   {secret.reveal()}")
        ui.say()
        del secrets
        ui.pause("Press Enter once they are kept: the screen is then erased.")
        ui.clear_screen()
        finish.shown(ctx)
        ui.say("Nebula is installed. sudo nebula configure changes a setting, sudo nebula update applies a new "
               "version, nebula doctor runs the Checkup again.")
    else:
        finish.shown(ctx)
        ui.say("sudo nebula configure changes a setting, sudo nebula update applies a new version, nebula doctor runs "
               "the Checkup again.")
