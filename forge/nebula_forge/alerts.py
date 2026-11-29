"""The alerts on the phone of the owner, through ntfy (ADR 0013): proposed by the installation, which may skip them, and
the domain alerts of sudo nebula configure.

The server tells the phone when a disk is nearly full, when a backup or a Pulse fails, and once a day that it is up.
ntfy.sh needs no account: a long random topic is the only protection, whoever knows it reads the alerts. The Forge
makes the topic, shows it once for the owner to subscribe in the ntfy app, erases it from the screen, and keeps it in
the configuration of root alone (nebula_ntfy_topic). A topic shown and not confirmed is never kept: a Forge stopped in
between makes another.

Skipped, the alerts send nothing (the monitoring role keeps its units, which then say so); the Inbox of the
Observatory reminds them, from /etc/nebula/forge-status.json (status.py).

    sudo nebula configure alerts      sets up the alerts, or gives them a new topic
"""

import secrets

from . import apply, config, paths, status, system

# The domain of sudo nebula configure (configure.py).
CONFIGURE = "alerts"
CONFIGURE_HELP = "set up the alerts on your phone, through ntfy, or give them a new topic"
CONFIGURE_TAGS = ("monitoring",)

SETTING = "nebula_ntfy_topic"
NTFY = "https://ntfy.sh"
# The health ping of the monitoring role: a notification "Nebula is up", to try the subscription.
PING_SERVICE = "nebula-health-ping.service"


def configured(settings):
    return SETTING in settings


def new_topic():
    """32 letters, digits, - and _: the topic the monitoring role accepts, impossible to guess."""
    return secrets.token_urlsafe(24)


def subscribe(ui):
    """Makes a topic, shows it until the owner subscribed to it, then erases it from the screen. Returns it, or None
    when the owner did not subscribe."""
    topic = new_topic()
    ui.say("Install the ntfy app on your phone (ntfy.sh, on the App Store or Google Play), then subscribe to this "
           f"topic, on the server {NTFY}. Whoever knows the topic reads your alerts: it is shown once, then erased "
           "from the screen.")
    ui.say()
    ui.say(f"    {topic}")
    ui.say()
    ui.pause("Press Enter once your phone is subscribed: the screen is then erased.")
    ui.clear_screen()
    if not ui.confirm("Is your phone subscribed to the topic?", default=True):
        return None
    return topic


def apply_alerts():
    release = paths.release_dir()
    apply.ensure_ansible(release)
    apply.run_playbook(release, config.read(), tags=CONFIGURE_TAGS)


def send_test(ui):
    """The health ping, sent now: the phone shows "Nebula is up"."""
    if system.run(["systemctl", "start", PING_SERVICE]).ok:
        ui.say("A notification \"Nebula is up\" is on its way to your phone. None within a minute? Check the topic of "
               "the subscription: sudo nebula configure alerts gives a new one.")
    else:
        ui.say(f"The test notification could not be sent: systemctl status {PING_SERVICE} tells why.")


# The installation: asked by the step finish (finish.py).

def offer(ctx):
    """Proposes the alerts, unless they are set up or the owner skipped them. Returns whether they are set up."""
    if configured(ctx.settings):
        return True
    if ctx.remembered("alerts") == "skipped":
        return False
    ui = ctx.ui
    ui.say("The server can tell your phone when a disk is nearly full, when a backup or a Pulse fails, and once a day "
           "that it is up, through the ntfy app, without an account.")
    if not ui.confirm("Set up the alerts now? (n: later, with sudo nebula configure alerts)", default=True):
        ctx.remember("alerts", "skipped")
        ui.say("The alerts are skipped: the Inbox of the Observatory reminds them.")
        return False
    topic = subscribe(ui)
    if topic is None:
        ctx.remember("alerts", "skipped")
        ui.say("The alerts are skipped: sudo nebula configure alerts sets them up later.")
        return False
    ctx.save_settings(**{SETTING: topic})
    ui.say("The alerts are set up: the server starts sending them once the base is applied.")
    return True


# The domain alerts of sudo nebula configure.

def configure_arguments(parser):
    pass


def configure(ctx, arguments):
    ui = ctx.ui
    if configured(ctx.settings) and not ui.confirm(
            "The alerts are set up already. Give them a new topic? Your phone must then subscribe to it.",
            default=False):
        ui.say("Nothing was changed.")
        return
    topic = subscribe(ui)
    if topic is None:
        ui.say("Nothing was changed.")
        return
    ctx.save_settings(**{SETTING: topic})
    ui.say("Applying the alerts...")
    apply_alerts()
    status.note_base_parts(ctx.settings)
    send_test(ui)
    ui.say("Done: the alerts reach your phone.")
