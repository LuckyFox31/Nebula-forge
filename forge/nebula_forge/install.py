"""sudo nebula install: the assistant in the terminal, step by step, taken up again where it stopped (ADR 0038).

The assistant is an ordered list of steps, STEPS below, one module per step. A step is a module with:

    NAME          its name in the resume state, never changed once released ("preflight")
    TITLE         a few words, shown in its heading ("Checks of the server")
    EXPLANATION   one sentence that says what it does on the server, shown before it runs
    run(ctx)      does the step; raises ForgeError to stop the installation, with what to do
    ENDS_INSTALLATION = True    on the last step alone: once it is done, Nebula is installed

A step done is never run again. A step cut (the Forge killed, the server restarted) or failed runs again from its
start, with the answers already given: a step asks through its Context, which keeps each answer the moment it is
given, so nothing is asked twice. A step must therefore be safe to run again after a cut anywhere: it checks what is
already done before doing it (Ansible does, for the roles).

Where an answer goes:

    ctx.ask / ctx.confirm / ctx.remember      a short fact of the step (no secret), in the resume state
    ctx.ask_setting / ctx.save_settings       a setting of the installation, in the configuration of root
    ctx.secret_setting                        a secret, asked without echo, kept in the configuration of root alone
                                              (in the form the server holds it: transform, e.g. a digest)
    ctx.ui.secret                             a secret used at once and never kept (the token of Cloudflare)

The resume state never holds a secret: state.py refuses a Secret, and the configuration is the only file that keeps
one (config.py).
"""

import sys

from . import checkup, cloudflare, config, devices, final, finish, paths, preflight, rebuild, ssh_switch, status, style
from .errors import ForgeError
from .interact import Secret, Terminal
from .state import DONE, RUNNING, State

# The steps of the installation, in their order. Adding a step is a new module and one line here.
STEPS = (
    preflight,  # the checks of the server, and the corrections it accepts (#246)
    rebuild,  # a server rebuilt from its Recovery Kit takes its configuration back (#253)
    devices,  # the Devices and WireGuard (#247)
    cloudflare,  # the tunnel, the DNS and Access, with an administrator token never kept (#249)
    ssh_switch,  # the switch of SSH to WireGuard, proven and reversible (#248)
    finish,  # the passwords, the backups and the alerts, the whole base, Claude, the Nursery and First Light (#250)
    checkup,  # the Checkup (#250)
    final,  # the Recovery Kit and the final screen, which end the installation (#253)
)
# For the tests alone: the name of the last step to run, as a release that holds no step after it would (sudo resets
# the environment: the owner never sets it). Only the steps up to it run: none is ever skipped.
LAST_STEP_VARIABLE = "NEBULA_FORGE_LAST_STEP"
# The entry of the resume state that says an installation started: once the server passed the blocking conditions,
# it is no longer a fresh server, and the installation is taken up again instead of being refused.
INSTALL = "install"
INTERRUPTED_STATUS = 130


class Context:
    """What a step reaches: the terminal, the facts of the SSH session, its answers and the configuration."""

    def __init__(self, ui, state, step, facts):
        self.ui = ui
        self.state = state
        self.step = step
        self.facts = facts
        # Whether the step was started before and did not end well: cut, or failed.
        self.resuming = state.status(step) is not None and state.status(step) != DONE

    # The installation.

    @property
    def installation_started(self):
        return self.state.status(INSTALL) is not None

    def start_installation(self):
        """Marks that the server passed the blocking conditions: from now on, it is an installation in progress."""
        if not self.installation_started:
            self.state.begin(INSTALL)

    # The answers of the step, in the resume state.

    def remembered(self, name, default=None):
        return self.state.answers(self.step).get(name, default)

    def remember(self, name, value):
        if isinstance(value, Secret):
            raise TypeError(f"{name} is a secret: it is never kept in the resume state, use secret_setting")
        self.state.remember(self.step, name, value)
        return value

    def forget(self, name):
        self.state.forget(self.step, name)

    def ask(self, name, question, default=None, check=None):
        answers = self.state.answers(self.step)
        if name in answers:
            return answers[name]
        return self.remember(name, self.ui.ask(question, default=default, check=check))

    def confirm(self, name, question, default=None):
        answers = self.state.answers(self.step)
        if name in answers:
            return answers[name]
        return self.remember(name, self.ui.confirm(question, default=default))

    # The settings of the installation, in the configuration of root.

    @property
    def settings(self):
        path = paths.config_file()
        return dict(config.read(path).settings) if path.exists() else {}

    def setting(self, name, default=None):
        return self.settings.get(name, default)

    def save_settings(self, **changes):
        """Writes settings into the configuration at once (None removes one); a Secret is written as its value. Only
        once the installation started: a configuration without an installation in progress is an installed server."""
        if not self.installation_started:
            raise ForgeError(f"the step {self.step} writes the configuration before the checks of the server passed")
        settings = self.settings
        for name, value in changes.items():
            if value is None:
                settings.pop(name, None)
            else:
                settings[name] = value.reveal() if isinstance(value, Secret) else value
        status.note_config(config.write(settings))

    def ask_setting(self, name, question, default=None, check=None):
        settings = self.settings
        if name in settings:
            return settings[name]
        value = self.ui.ask(question, default=default, check=check)
        self.save_settings(**{name: value})
        return value

    def secret_setting(self, name, question, check=None, transform=None):
        """A secret setting: asked without echo when the configuration lacks it, then kept there alone, as
        transform(value) when given (the digest of a password)."""
        settings = self.settings
        if name in settings:
            return settings[name]
        value = self.ui.secret(question, check=check).reveal()
        if transform is not None:
            value = transform(value)
        self.save_settings(**{name: value})
        return value


def check_steps(steps):
    """Refuses a list of steps that the assistant cannot take up again or explain."""
    names = [step.NAME for step in steps]
    if len(set(names)) != len(names):
        raise ValueError(f"two steps have the same name: {names}")
    for step in steps:
        if step.NAME == INSTALL:
            raise ValueError(f"{INSTALL} is the entry of the whole installation, not a step")
        sentence = step.EXPLANATION
        if not sentence.endswith(".") or "\n" in sentence or ". " in sentence[:-1]:
            raise ValueError(f"the step {step.NAME} must be explained in one sentence: {sentence!r}")
        if not callable(getattr(step, "run", None)) or not step.TITLE:
            raise ValueError(f"the step {step.NAME} needs a TITLE and run(ctx)")


def installed(state):
    """Whether Nebula is installed already: the assistant went to its end, or a configuration exists without an
    installation in progress."""
    if state.status(INSTALL) == DONE:
        return True
    return state.status(INSTALL) is None and paths.config_file().exists()


def steps_to_run(steps):
    last = paths.test_variable(LAST_STEP_VARIABLE)
    names = [step.NAME for step in steps]
    if not last:
        return steps
    if last not in names:
        raise ForgeError(f"{LAST_STEP_VARIABLE}={last} is not a step of the installation ({', '.join(names)})")
    return steps[:names.index(last) + 1]


def run(ui, facts, steps=None):
    steps = steps_to_run(STEPS) if steps is None else steps
    check_steps(steps)
    state = State()
    with state.lock():
        if installed(state):
            raise ForgeError(
                "Nebula is already installed on this server: sudo nebula update applies a new version, sudo nebula "
                "configure changes a setting"
            )
        if state.status(INSTALL) == RUNNING:
            ui.say("An installation of Nebula is in progress on this server: it goes on where it stopped, with the "
                   "answers already given.")
        for number, step in enumerate(steps, 1):
            ui.heading(number, len(steps), step.TITLE, step.EXPLANATION)
            if state.status(step.NAME) == DONE:
                ui.ok("Done already.")
                continue
            context = Context(ui, state, step.NAME, facts)
            with state.step(step.NAME):
                step.run(context)
        if not getattr(steps[-1], "ENDS_INSTALLATION", False):
            raise ForgeError(
                "the rest of the installation is not part of this release of the Forge yet: what was done is kept, "
                "and sudo nebula install takes it up again with a later release"
            )
        state.done(INSTALL)


def main(facts, ui=None):
    """Runs the assistant; returns its exit code. The errors are said on the standard error."""
    ui = ui or Terminal()
    try:
        run(ui, facts)
    except ForgeError as error:
        print(style.error_line(sys.stderr, error), file=sys.stderr, flush=True)
        return error.status
    except KeyboardInterrupt:
        print("\nnebula: interrupted: run sudo nebula install again, it goes on where it stopped, with the answers "
              "already given", file=sys.stderr, flush=True)
        return INTERRUPTED_STATUS
    return 0
