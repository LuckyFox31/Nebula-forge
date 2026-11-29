"""The end of the installation: a step of nebula install (ADR 0038, #250).

Once SSH goes through WireGuard alone, the Forge:

    1. asks for the passwords of the Observatory and of code-server, generated or chosen: the configuration keeps their
       digests alone (logins.py); a generated one stays in the memory of the Forge until the final screen;
    2. proposes the alerts (alerts.py) and the backups (backups.py), which the owner may skip without stopping anything;
    3. applies the whole base of the server (playbooks/site.yml), unless Claude is logged in already;
    4. logs Claude in, by a link and a code: claude auth login, as dev, in the terminal of the owner, whose code goes to
       Claude alone, never through the Forge;
    5. applies the two roles that waited for Claude (claude, first_light), or the whole base when it was not applied by
       this installation: the Nursery starts, and First Light is created, once, as a local Proto (the organization of
       the Protos is connected afterwards, from the Observatory);
    6. checks that the Observatory and the Nursery run and that First Light was created;
    7. puts back the keys of the GitHub Apps a Recovery Kit brought (recovery.place_staged, #253); when the bucket of
       the backups holds those of a previous server, proposes to restore one of them (restore.py), and otherwise keeps
       this server from backing up until it is restored or declared new (ADR 0015, backups.guard);
    8. sends a test alert, and writes for the Observatory whether the backups and the alerts are set up (status.py).

Taken up after a cut, it asks nothing already answered: the passwords and the parts set up are in the configuration,
the parts skipped and the decisions in the resume state, and the roles are applied again, which changes nothing done.

What waits to be shown on the final screen (to_show(), then shown()): the generated passwords of the Observatory and of
code-server, from the memory of this Forge, or new ones when that memory was lost with a Forge stopped in between; and
the password of the backups when the Forge generated it, from the configuration.
"""

import json

from . import alerts, apply, backups, config, logins, paths, recovery, status, system
from .errors import ForgeError
from .interact import Secret

NAME = "finish"
TITLE = "Observatory, Claude and First Light"
EXPLANATION = (
    "The Forge sets the passwords of the Observatory and of code-server, proposes the backups and the alerts, applies "
    "the whole base of the server, logs Claude in by a link and a code, then starts the Nursery and creates First "
    "Light."
)

# Claude Code of the platform (role platform_tools), run as dev (role claude).
CLAUDE = "/usr/local/bin/claude"
DEV = "dev"
NURSERY_SERVICE = "claude-rc@nursery.service"
OBSERVATORY_SERVICE = "nebula-observatory.service"
FIRST_LIGHT = "first-light"
FIRST_LIGHT_DIR = "/home/dev/protos/first-light"
# Written by the role first_light once First Light is complete, never again (ADR 0001).
FIRST_LIGHT_MARKER = "/var/lib/nebula/first-light-created"
LOGIN_ATTEMPTS = 3

# Answers of the step, in the resume state: short facts, never a secret.
UNSHOWN = "{}_password_unshown"  # observatory, code-server, backups: a generated password waits for the final screen
ALERTS_TESTED = "alerts_tested"
BASE_APPLIED = "base_applied"  # the whole base was applied by this installation, before Claude was logged in
# The roles that wait for the login of Claude: the Nursery (claude) and First Light. Everything else is applied before.
AFTER_LOGIN_TAGS = ("claude", "first_light")


def claude():
    return paths.test_variable("NEBULA_FORGE_CLAUDE", CLAUDE)


def as_dev(*argv):
    """A command of dev, in its login environment, as the roles run Claude."""
    return ["sudo", "-iu", DEV, *argv]


def claude_logged_in():
    """Whether Claude of the platform is logged in for dev with claude.ai, which Remote Control needs."""
    result = system.run(as_dev(claude(), "auth", "status", "--json"))
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        return False
    return isinstance(answer, dict) and answer.get("loggedIn") is True and answer.get("authMethod") == "claude.ai"


def log_claude_in(ui):
    """claude auth login, in the terminal of the owner: Claude shows a link, the owner opens it on a Device, logs in
    to claude.ai, and pastes the code it gives back. The code goes to Claude alone, then the screen is erased."""
    for attempt in range(1, LOGIN_ATTEMPTS + 1):
        ui.say("Claude shows a link: open it on your phone or your computer, log in to claude.ai with the account "
               "Nebula works with, then paste here the code it gives you.")
        ui.say()
        ui.output.flush()
        # The terminal of the owner, as it is: Claude reads the code itself.
        system.run_attached(as_dev(claude(), "auth", "login", "--claudeai"))
        ui.clear_screen()
        if claude_logged_in():
            ui.say("Claude is logged in, with claude.ai.")
            return
        ui.say("Claude is not logged in with claude.ai (an API key or a token does not do: Remote Control needs "
               "claude.ai).")
        if attempt < LOGIN_ATTEMPTS and not ui.confirm("Try again?", default=True):
            break
    raise ForgeError("Claude is not logged in: run sudo nebula install again to log it in; what was done stays")


def apply_base(ui, why, tags=()):
    ui.say(why)
    release = paths.release_dir()
    apply.ensure_ansible(release)
    return apply.run_playbook(release, config.read(), tags=tags)


def dev_uid():
    result = system.run(["getent", "passwd", DEV])
    fields = result.stdout.strip().split(":")
    return fields[2] if result.ok and len(fields) > 2 and fields[2].isdigit() else None


def user_unit_active(unit):
    """Whether a unit of the service manager of dev runs, asked as dev, as the roles start them."""
    uid = dev_uid()
    if uid is None:
        return False
    return system.run(["runuser", "-u", DEV, "--", "env", f"XDG_RUNTIME_DIR=/run/user/{uid}", "systemctl", "--user",
                       "is-active", "--quiet", unit]).ok


def check_end():
    """What the installation must leave running: the Observatory, the Nursery, and First Light created."""
    if not user_unit_active(OBSERVATORY_SERVICE):
        raise ForgeError(f"the Observatory does not run: journalctl _SYSTEMD_USER_UNIT={OBSERVATORY_SERVICE} tells "
                         "why; fix it, then run sudo nebula install again")
    if not user_unit_active(NURSERY_SERVICE):
        raise ForgeError(f"the Nursery does not run: journalctl _SYSTEMD_USER_UNIT={NURSERY_SERVICE} tells why; fix "
                         "it, then run sudo nebula install again")
    if not paths.system_path(FIRST_LIGHT_MARKER).exists():
        raise ForgeError("First Light was not created: read the tasks of first_light above, fix what they say, then "
                         "run sudo nebula install again")


def run(ctx):
    ui = ctx.ui
    for login in logins.LOGINS.values():
        if logins.ensure(ctx, login):
            ctx.remember(UNSHOWN.format(login.name), True)
    alerts.offer(ctx)
    if backups.offer(ctx):
        ctx.remember(UNSHOWN.format("backups"), True)
    status.note_base_parts(ctx.settings)

    if not claude_logged_in():
        apply_base(ui, "Applying the whole base of the server: Docker, Traefik, the Observatory, the tools of the "
                       "Protos... The first time takes a while.")
        ctx.remember(BASE_APPLIED, True)
        ui.say()
        ui.say("Now Claude: the Nursery and the sessions of the Protos run with your account of claude.ai.")
        log_claude_in(ui)
    if ctx.remembered(BASE_APPLIED):
        # The whole base was applied by this installation: only what waited for Claude is left.
        apply_base(ui, "Now that Claude is logged in: the Nursery starts, and First Light is created.",
                   tags=AFTER_LOGIN_TAGS)
    else:
        # Claude logged in before this installation applied anything: the whole base, once.
        apply_base(ui, "Applying the whole base of the server: the Nursery starts, and First Light is created.")
    check_end()
    ui.say(f"The Observatory and the Nursery run, and First Light is created, at {FIRST_LIGHT_DIR}.")
    # The keys of the GitHub Apps a Recovery Kit brought (rebuild.py), now that dev and its home exist.
    recovery.place_staged(ui)

    settings = ctx.settings
    if backups.configured(settings):
        decision = backups.guard(ui, decided=ctx.remembered(backups.DECISION))
        if decision:
            ctx.remember(backups.DECISION, decision)
    if alerts.configured(settings) and not ctx.remembered(ALERTS_TESTED):
        alerts.send_test(ui)
        ctx.remember(ALERTS_TESTED, True)
    status.note_base_parts(settings)


# The final screen (#253) takes what waits to be shown from here.

def _answers(ctx):
    return ctx.state.answers(NAME)


def to_show(ctx):
    """The secrets generated by the installation that the owner has not seen yet: [(what, Secret)]. A generated
    password of a login that this Forge lost (stopped in between) is generated again, and applied."""
    shown = []
    answers = _answers(ctx)
    for login in logins.LOGINS.values():
        if not answers.get(UNSHOWN.format(login.name)):
            continue
        password = logins.held(login.name)
        if password is None:
            ctx.ui.say(f"The password generated for {login.label} was lost when the installation stopped, before it "
                       "was shown: a new one is generated, and applied.")
            password = logins.renew(ctx, login)
        shown.append((f"Password of {login.label}", password))
    if answers.get(UNSHOWN.format("backups")) and ctx.setting("nebula_backup_password"):
        shown.append(("Password of the backups", Secret(ctx.setting("nebula_backup_password"))))
    return shown


def shown(ctx):
    """Once the final screen showed them and erased itself: nothing waits any more, and the memory is cleared."""
    for name in (*logins.LOGINS, "backups"):
        ctx.state.forget(NAME, UNSHOWN.format(name))
        logins.drop(name)


def addresses(settings):
    """Where the owner reaches Nebula: [(what, address, how)]."""
    domain = settings["nebula_domain"]
    return [
        ("Observatory", f"https://nebula.{domain}", "from a Device, through WireGuard"),
        ("First Light", f"https://{FIRST_LIGHT}.{domain}", "through Cloudflare Access: a code by email"),
        ("code-server", f"https://code.{domain}/{FIRST_LIGHT}/", "from a Device, opened by the Code button of a Proto "
                                                                 "in the Observatory"),
    ]
