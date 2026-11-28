"""The final screen of nebula install, with the Recovery Kit: the last step of the installation (ADR 0038, #253).

Once the Checkup passed, the Forge makes the Recovery Kit (recovery.py) of the configuration as it is at the end, then
shows, at once, what the owner needs and keeps:

    - where to reach Nebula: the Observatory, code-server, First Light;
    - the passwords the installation generated (finish.to_show), and the passphrase of the Recovery Kit, with the
      command that downloads the kit to a Device;
    - that the kit holds the digests of the passwords of the Observatory and of code-server, never the passwords;
    - a short list to tick, of what the server cannot check by itself: the second factor of the accounts, the firewall
      of the host.

The owner presses Enter: the screen and what the terminal keeps of it are erased (the session forgets it too), nothing
generated waits any more, and the kit is removed from the server once he says it is downloaded. A Forge cut in between
makes a new kit, with a new passphrase, when this step runs again, and the kit shown before is removed from the server.
"""

from . import finish, rebuild, recovery

NAME = "final"
TITLE = "Recovery Kit and what to keep"
EXPLANATION = (
    "The Forge makes the Recovery Kit, shows once where to reach Nebula and what to keep apart from the server, then "
    "erases it from the screen."
)
ENDS_INSTALLATION = True


def checklist(settings):
    port = settings.get("nebula_wireguard_port", 443)
    return [
        "Turn the second factor on for each account Nebula relies on: Cloudflare, GitHub, claude.ai, your host, and "
        "the storage of the backups.",
        f"In the panel of your host, a firewall in front of the server lets in {port}/udp (WireGuard), or there is none: "
        "the server refuses the rest itself. From a Device, the scan the Checkup gave shows that no TCP port answers.",
    ]


def run(ctx):
    ui = ctx.ui
    secrets = finish.to_show(ctx)
    made = recovery.make(ui)
    settings = ctx.settings
    ui.say()
    ui.say("Nebula is installed.")
    ui.say()
    for what, address, how in finish.addresses(settings):
        ui.say(f"    {what:<12} {address}   ({how})")
    ui.say()
    ui.say("Keep these in your password manager, apart from the server: they are shown once, then erased from the "
           "screen.")
    ui.say()
    rows = [*secrets, ("Passphrase of the Recovery Kit", made.phrase)]
    width = max(len(what) for what, _ in rows)
    for what, secret in rows:
        ui.say(f"    {what:<{width}}   {secret.reveal()}")
    del rows, secrets
    ui.say()
    if ctx.state.answers(rebuild.NAME).get(rebuild.IMPORTED):
        ui.say("The passwords of the Observatory and of code-server are those of the previous server: the Recovery Kit "
               "held their digests alone, never the passwords. sudo nebula configure password sets a new one.")
    else:
        ui.say("The passwords of the Observatory and of code-server are not in the Recovery Kit: it holds their "
               "digests alone, as the server does. Keep them; a server rebuilt from the kit asks for the same ones, and "
               "sudo nebula configure password sets a new one.")
    recovery.show_download(ui, made.path)
    ui.say()
    ui.say("To tick, since the server cannot check it:")
    for item in checklist(settings):
        ui.say(f"    [ ] {item}")
    ui.say()
    ui.pause("Press Enter once the Recovery Kit is downloaded and all this is kept: the screen is then erased.")
    ui.clear_screen()
    made.phrase = None
    finish.shown(ctx)
    recovery.downloaded(ui, made.path, made.configuration)
    ui.say()
    ui.say(f"Nebula is installed: the Observatory is at https://nebula.{settings['nebula_domain']}, from a Device. sudo "
           f"nebula configure changes a setting, sudo nebula update applies a new version, sudo nebula export makes a "
           f"new Recovery Kit, nebula doctor runs the Checkup again.")
