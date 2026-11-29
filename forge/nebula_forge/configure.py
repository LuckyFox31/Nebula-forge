"""sudo nebula configure <domain> ...: changes the configuration of an installed server, one domain at a time.

configure is a switch: each domain lives in its own module, which this file lists in DOMAINS, one line each, so that the
tickets that add one never touch the same lines. A domain module declares:

    CONFIGURE = "devices"            the word after configure
    CONFIGURE_HELP = "..."           what it changes, for --help
    CONFIGURE_TAGS = ("wireguard",)  the roles it applies, by their tags in playbooks/site.yml
    configure_arguments(parser)      adds its own arguments and actions to its parser (argparse)
    configure(ctx, arguments)        does the change; raises ForgeError, with what to do, to stop

ctx (Context below) gives the terminal (ctx.ui), the facts of the SSH session (ctx.facts), the configuration
(ctx.settings, ctx.setting, ctx.save_settings, ctx.ask_setting, ctx.secret_setting: the API of the assistant,
install.Context) and answers kept in memory alone (ctx.remember...: a command of configure is never taken up again).

configure refuses a server where Nebula is not installed, or whose installation is in progress. A change runs as a step
of the resume state, configure-<domain>: when a previous change of the domain was cut or failed after it wrote the
configuration, its roles are applied again first (the module's apply_again(), when it has one, or its tags), so that a
configuration written is never left unapplied (a Device removed whose access would stay). A refusal before any change
leaves nothing to apply.
"""

from . import alerts, apply, backups, cloudflare, config, devices, install, logins, paths, preflight, status
from .errors import ForgeError
from .interact import Secret, Terminal
from .state import DONE, State

# The domains of sudo nebula configure, one line each.
DOMAINS = (
    devices,  # the Devices and WireGuard (#247)
    cloudflare,  # the tunnel, the DNS and Access again, with a new administrator token (#249)
    backups,  # the backups, added or replaced (#250)
    alerts,  # the alerts on the phone, added or given a new topic (#250)
    logins,  # the password of the Observatory or of code-server (#250)
)
STEP_PREFIX = "configure-"


class Context:
    """What a domain reaches; the same names as install.Context, for the code both share."""

    def __init__(self, ui, facts):
        self.ui = ui
        self.facts = facts
        self._answers = {}
        self.resuming = False

    def remembered(self, name, default=None):
        return self._answers.get(name, default)

    def remember(self, name, value):
        if isinstance(value, Secret):
            raise TypeError(f"{name} is a secret: it is never kept")
        self._answers[name] = value
        return value

    def forget(self, name):
        self._answers.pop(name, None)

    @property
    def settings(self):
        return dict(config.read().settings)

    def setting(self, name, default=None):
        return self.settings.get(name, default)

    def save_settings(self, **changes):
        settings = self.settings
        for name, value in changes.items():
            if value is None:
                settings.pop(name, None)
            else:
                settings[name] = value.reveal() if isinstance(value, Secret) else value
        status.note_config(config.write(settings))

    def ask_setting(self, name, question, default=None, check=None):
        if name in self.settings:
            return self.settings[name]
        value = self.ui.ask(question, default=default, check=check)
        self.save_settings(**{name: value})
        return value

    def secret_setting(self, name, question, check=None, transform=None):
        if name in self.settings:
            return self.settings[name]
        value = self.ui.secret(question, check=check).reveal()
        if transform is not None:
            value = transform(value)
        self.save_settings(**{name: value})
        return value


def domain(name):
    return {module.CONFIGURE: module for module in DOMAINS}[name]


def add_parser(commands):
    parser = commands.add_parser(
        "configure", help="change the configuration of this server",
        description="Change the configuration of an installed server, then apply it at once.",
    )
    domains = parser.add_subparsers(dest="domain", required=True, metavar="{" + ",".join(
        module.CONFIGURE for module in DOMAINS) + "}")
    for module in DOMAINS:
        module.configure_arguments(domains.add_parser(module.CONFIGURE, help=module.CONFIGURE_HELP,
                                                      description=module.CONFIGURE_HELP.capitalize() + "."))
    return parser


def apply_tags(module):
    """Applies again the roles of a domain, from the configuration as it is."""
    release = paths.release_dir()
    apply.ensure_ansible(release)
    apply.run_playbook(release, config.read(), tags=module.CONFIGURE_TAGS)


def run(arguments, ui=None, facts=None):
    module = domain(arguments.domain)
    ui = ui or Terminal()
    state = State()
    with state.lock():
        if state.status(install.INSTALL) not in (None, DONE) or not install.installed(state):
            raise ForgeError(
                "Nebula is not installed on this server, or its installation is in progress: sudo nebula install "
                "installs it, or takes it up where it stopped; nothing was changed"
            )
        config.read()  # refuses at once a configuration missing, unreadable or too open
        step = STEP_PREFIX + module.CONFIGURE
        if state.status(step) not in (None, DONE):
            ui.say(f"The previous change of {module.CONFIGURE} was not applied to its end: it is applied first.")
            with state.step(step, action="again"):
                if hasattr(module, "apply_again"):
                    module.apply_again()
                else:
                    apply_tags(module)
        context = Context(ui, preflight.ssh_session_facts() if facts is None else facts)
        action = getattr(arguments, "action", None) or "list"
        before = config.read().settings
        state.begin(step, action=action)
        try:
            module.configure(context, arguments)
        except BaseException as error:
            if unchanged(before):
                # Refused or stopped before any change: nothing waits to be applied.
                state.done(step, action=action, changed=False)
            else:
                state.failed(step, str(error) if isinstance(error, ForgeError) else type(error).__name__, action=action)
            raise
        state.done(step, action=action)


def unchanged(before):
    try:
        return config.read().settings == before
    except ForgeError:
        return False

