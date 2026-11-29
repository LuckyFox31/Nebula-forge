"""The Devices and WireGuard: a step of nebula install, and the domain devices of sudo nebula configure (ADR 0039).

A Device is a phone, a tablet or a computer of the owner, which reaches the server through WireGuard alone. For each,
the owner chooses how it gets its access:

    phone      the Forge has wg make the pair of keys (wgkeys.py), keeps it in its memory, and shows the configuration
               once, as a QR code
               to scan in the WireGuard app
    computer   the same, as a whole configuration file to import in the WireGuard app
    key        the owner pastes the public key of a tunnel made in the WireGuard app: the private key never passes
               through the server, and the configuration shown has none

The private key of a Device lives in the memory of the Forge alone, while it is shown: it is never written in a file,
the configuration or the resume state, never given to another program but on its standard input (qrencode), and the
screen is erased once the owner confirmed (interact.Terminal.clear_screen, which the session of nebula install also
forgets). A Device is kept, its public key alone, once its configuration was confirmed: a step cut while it was shown
asks for that Device again, with a new pair. A configuration lost is never shown again: the Device is removed, then
added again.

At the end, WireGuard serves exactly the Devices of the configuration: the Forge applies the role wireguard, then checks
the peers the interface holds, and removes at once one it should no longer hold.

    sudo nebula configure devices                   lists the Devices
    sudo nebula configure devices add [<name>]      adds a Device, as in the installation
    sudo nebula configure devices remove <name>     removes a Device: its access is cut at once
"""

import ipaddress
import json
import re

from . import apply, config, network, paths, system, wgkeys
from .errors import ForgeError

NAME = "devices"
TITLE = "Devices and WireGuard"
EXPLANATION = (
    "The Forge gives each of your Devices its access to the private network of the server through WireGuard, keeps "
    "its public key alone, and starts WireGuard on the server."
)

# The domain of sudo nebula configure (configure.py).
CONFIGURE = "devices"
CONFIGURE_HELP = "list, add or remove the Devices that reach the server through WireGuard"
CONFIGURE_TAGS = ("wireguard",)

# The network of Nebula is fixed (CLAUDE.md, role wireguard): the server is 10.8.0.1, the Devices route this network
# alone (partial tunnel), and the server keeps the port of WireGuard, 443/udp by default.
NETWORK = ipaddress.ip_network("10.8.0.0/24")
SERVER_ADDRESS = ipaddress.ip_address(network.SERVER_ADDRESS)
FIRST_DEVICE, LAST_DEVICE = 2, 254
DEFAULT_PORT = 443
INTERFACE = "wg0"
SERVICE = f"wg-quick@{INTERFACE}.service"
KEEPALIVE = 25
NAME_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
# The file name the WireGuard apps of a computer give to the tunnel they import.
FILE_NAME = "nebula.conf"
# Addresses that are never the public one of a server: the default of the question is not offered then.
NOT_PUBLIC = [ipaddress.ip_network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "127.0.0.0/8",
    "fc00::/7", "fe80::/10", "::1/128",
)]

KINDS = {"1": "phone", "2": "computer", "3": "key"}
KIND_QUESTION = (
    "How does it get its access? 1 a phone or a tablet: a QR code to scan; 2 a computer: a configuration file to "
    "import; 3 a public key made in its WireGuard app"
)

# Answers of the step, in the resume state: short facts, never a key.
SHOWN = "shown_unconfirmed"  # the name of the Device whose configuration is on the screen, until it is kept
ALL_ADDED = "all_added"


# What the configuration says.

def devices_of(settings):
    return [dict(device) for device in settings.get("nebula_devices", [])]


def port_of(settings):
    return int(settings.get("nebula_wireguard_port", DEFAULT_PORT))


def endpoint_of(settings):
    address = ipaddress.ip_address(settings["nebula_public_ip"])
    host = f"[{address}]" if address.version == 6 else str(address)
    return f"{host}:{port_of(settings)}"


def next_address(devices):
    taken = {device.get("wireguard_ip") for device in devices}
    for last in range(FIRST_DEVICE, LAST_DEVICE + 1):
        address = str(NETWORK.network_address + last)
        if address not in taken:
            return address
    raise ForgeError(f"every address of {NETWORK} is taken: remove a Device before adding one")


def check_public_ip(answer):
    try:
        address = ipaddress.ip_address(answer.strip())
    except ValueError:
        raise ValueError(f"{answer.strip()} is not an IP address (for example 203.0.113.10)") from None
    if address.is_loopback or address.is_unspecified or address.is_multicast or address.is_link_local or (
        address in NETWORK
    ):
        raise ValueError(f"{address} is not an address the Devices reach from the Internet")
    return str(address)


def detected_public_ip():
    """The address this server goes out with, when it is a public one: the default of the question."""
    result = system.run(["ip", "-j", "-4", "route", "get", "1.1.1.1"])
    try:
        source = json.loads(result.stdout)[0]["prefsrc"]
        address = ipaddress.ip_address(source)
    except (ValueError, LookupError, TypeError):
        return None
    return None if any(address in network for network in NOT_PUBLIC) else str(address)


def check_name(devices):
    taken = {device["name"] for device in devices}

    def check(answer):
        name = answer.strip()
        if not NAME_PATTERN.match(name):
            raise ValueError("A name of lowercase letters, digits and dashes, at most 32, such as phone or laptop.")
        if name in taken:
            raise ValueError(f"A Device is named {name} already: choose another name.")
        return name

    return check


def check_public_key(devices, server_public):
    taken = {device["wireguard_public_key"] for device in devices}

    def check(answer):
        key = answer.strip()
        try:
            wgkeys.decode(key)
        except ValueError:
            raise ValueError("This is not a public key of WireGuard: 44 characters, the last one =. Copy it from the "
                             "tunnel in the WireGuard app.") from None
        if key in taken:
            raise ValueError("Another Device has this public key: each Device has its own tunnel.")
        if key == server_public:
            raise ValueError("This is the public key of the server, not the one of the Device.")
        return key

    return check


# The configuration of a Device.

def client_configuration(device, server_public, endpoint, private_key=None):
    """The configuration of the tunnel of a Device: whole when its private key is given, which the caller holds in
    memory alone; otherwise what to complete in the tunnel made by the app, which keeps its own private key."""
    private = private_key if private_key is not None else "(the one of the app: it never leaves this Device)"
    return (
        "[Interface]\n"
        f"PrivateKey = {private}\n"
        f"Address = {device['wireguard_ip']}/32\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {server_public}\n"
        f"Endpoint = {endpoint}\n"
        f"AllowedIPs = {NETWORK}\n"
        f"PersistentKeepalive = {KEEPALIVE}\n"
    )


def qr_code(text):
    """The QR code of a configuration, for the terminal, by qrencode (installed when missing); the configuration goes
    on its standard input, never as an argument. None when qrencode cannot be had."""
    if system.which("qrencode") is None:
        try:
            system.apt_install("qrencode")
        except ForgeError:
            return None
    result = system.run(["qrencode", "-t", "ansiutf8", "-m", "2"], input=text)
    return result.stdout if result.ok and result.stdout.strip() else None


# The server.

def ensure_server_key(ctx):
    """The key of the server on WireGuard: made once, in the memory of the Forge, then kept in the configuration of
    root (the only place it is, with /etc/wireguard). Returns its public key."""
    private = ctx.setting("nebula_wireguard_server_private_key")
    if not private:
        private = wgkeys.private_key()
        ctx.save_settings(nebula_wireguard_server_private_key=private)
    return wgkeys.public_key(private)


def ensure_public_ip(ctx):
    if ctx.setting("nebula_public_ip"):
        return
    ctx.ui.say("The Devices reach WireGuard on the public IP address of this server.")
    ctx.ask_setting("nebula_public_ip", "Public IP address of this server", default=detected_public_ip(),
                    check=check_public_ip)


def running_peers():
    result = system.run(["wg", "show", INTERFACE, "peers"])
    if not result.ok:
        raise ForgeError(f"wg show {INTERFACE} peers cannot read WireGuard ({result.said()}): systemctl status {SERVICE} "
                         "tells why; then run the same command again")
    return set(result.stdout.split())


def apply_wireguard(release=None):
    """Applies the role wireguard on the server, then checks that WireGuard runs and serves exactly the Devices of the
    configuration. A peer it should no longer hold, a Device removed, is removed from the interface at once."""
    release = release or paths.release_dir()
    apply.ensure_ansible(release)
    configuration = config.read()
    apply.run_playbook(release, configuration, tags=CONFIGURE_TAGS)
    if not system.run(["systemctl", "is-active", "--quiet", SERVICE]).ok:
        raise ForgeError(f"WireGuard does not run after it was applied: systemctl status {SERVICE} tells why; fix it, "
                         "then run the same command again")
    wanted = {device["wireguard_public_key"] for device in devices_of(configuration.settings)}
    for key in sorted(running_peers() - wanted):
        system.run(["wg", "set", INTERFACE, "peer", key, "remove"], check=True,
                   what="Removing a Device from WireGuard")
    peers = running_peers()
    if peers != wanted:
        names = [device["name"] for device in devices_of(configuration.settings)
                 if device["wireguard_public_key"] not in peers]
        raise ForgeError(
            f"WireGuard does not serve the Devices of the configuration (missing: {', '.join(names) or 'none'}): "
            f"systemctl status {SERVICE} tells why; then run the same command again"
        )


def apply_again():
    """What sudo nebula configure applies again after a change of the Devices that was cut (configure.py)."""
    apply_wireguard()


# Adding a Device.

def add_device(ctx, server_public, name=None):
    """Asks for one Device, gives it its access, then keeps it in the configuration, its public key alone. Returns it."""
    ui = ctx.ui
    devices = devices_of(ctx.settings)
    check = check_name(devices)
    if name is not None:
        try:
            name = check(name)
        except ValueError as error:
            raise ForgeError(str(error)) from None
    else:
        name = ui.ask("Name of the Device (such as phone or laptop)", check=check)
    kind = KINDS[ui.ask(KIND_QUESTION, check=lambda answer: _kind(answer))]
    device = {"name": name, "wireguard_ip": next_address(devices)}
    endpoint = endpoint_of(ctx.settings)
    if kind == "key":
        device["wireguard_public_key"] = _pasted_key(ctx, device, devices, server_public, endpoint)
    else:
        device["wireguard_public_key"] = _generated_key(ctx, device, kind, server_public, endpoint)
    ctx.save_settings(nebula_devices=devices + [device])
    ctx.forget(SHOWN)
    ui.say(f"{name} is added, at {device['wireguard_ip']}: the server keeps its public key alone.")
    return device


def _kind(answer):
    answer = answer.strip().lower()
    for number, kind in KINDS.items():
        if answer in (number, kind):
            return number
    raise ValueError("Answer 1 (a phone or a tablet), 2 (a computer) or 3 (a public key).")


def _pasted_key(ctx, device, devices, server_public, endpoint):
    ui = ctx.ui
    ui.say(f"In the WireGuard app of {device['name']}, create an empty tunnel (Add > Create from scratch) and copy its "
           "public key. Its private key stays in the app.")
    key = ui.ask("Public key of the tunnel", check=check_public_key(devices, server_public))
    ui.say()
    ui.say(f"Complete the tunnel of {device['name']} so that it reads (keep its PrivateKey line):")
    ui.say()
    ui.write(client_configuration(device, server_public, endpoint))
    ui.say()
    ui.pause("Press Enter once the tunnel is completed.")
    return key


def _generated_key(ctx, device, kind, server_public, endpoint):
    """Makes the pair of the Device in memory, shows its configuration once, erases the screen once the owner says
    so. Returns the public key; the private key is dropped with this function."""
    ui = ctx.ui
    while True:
        private = wgkeys.private_key()
        public = wgkeys.public_key(private)
        configuration = client_configuration(device, server_public, endpoint, private_key=private)
        shown = qr_code(configuration) if kind == "phone" else None
        ctx.remember(SHOWN, device["name"])
        ui.say()
        ui.say(f"The configuration of {device['name']}, with its private key: it is shown once, then erased from the "
               "screen. Nobody else should see it.")
        if shown is not None:
            ui.say("In the WireGuard app: Add > Create from QR code (or Scan from QR code), then scan:")
            ui.say()
            ui.write(shown)
        else:
            if kind == "phone":
                ui.say("qrencode, which draws the QR code, cannot be installed: here is the file instead.")
            ui.say(f"Save these lines in a file named {FILE_NAME}, import it in the WireGuard app (Import tunnel from "
                   "file), then delete the file:")
            ui.say()
            ui.write(configuration)
        del configuration, private, shown
        ui.say()
        ui.pause("Press Enter once the Device has its tunnel: the screen is then erased, and this configuration is "
                 "never shown again.")
        ui.clear_screen()
        if ui.confirm(f"Did {device['name']} import its tunnel?", default=True):
            return public
        ui.say(f"A new pair of keys is made for {device['name']}: delete from its app any tunnel imported before.")


# The step of the installation.

def run(ctx):
    ui = ctx.ui
    server_public = ensure_server_key(ctx)
    ensure_public_ip(ctx)
    devices = devices_of(ctx.settings)
    lost = ctx.remembered(SHOWN)
    if lost and lost not in {device["name"] for device in devices}:
        ui.say(f"The configuration of {lost} was shown, but the installation stopped before it was confirmed: it is "
               f"not kept. Delete from the app of {lost} the tunnel it may have imported; it is asked again, with a new "
               "pair of keys.")
        ctx.forget(SHOWN)
    if devices:
        ui.say("Devices already added: " + ", ".join(f"{device['name']} ({device['wireguard_ip']})"
                                                     for device in devices) + ".")
    if not ctx.remembered(ALL_ADDED):
        if not devices:
            ui.say("Name each of your Devices: the phone and the computer you will reach Nebula from. At least one is "
                   "needed; you can add or remove one later with sudo nebula configure devices.")
            add_device(ctx, server_public)
        while ui.confirm("Add another Device?", default=False):
            add_device(ctx, server_public)
        ctx.remember(ALL_ADDED, True)
    ui.say("Starting WireGuard on the server, with the Devices...")
    apply_wireguard()
    ui.say(f"WireGuard runs on the server, at {SERVER_ADDRESS}, for "
           + ", ".join(device["name"] for device in devices_of(ctx.settings))
           + ". Turn the tunnel on in the WireGuard app of a Device: the switch of SSH to WireGuard needs it.")


# The domain devices of sudo nebula configure.

def configure_arguments(parser):
    actions = parser.add_subparsers(dest="action", metavar="{add,remove}")
    add = actions.add_parser("add", help="add a Device", description="Add a Device: a QR code, a configuration file "
                             "or a public key pasted, as in the installation.")
    add.add_argument("name", nargs="?", help="its name (asked when not given)")
    remove = actions.add_parser("remove", help="remove a Device: its access is cut at once",
                                description="Remove a Device: WireGuard no longer lets it in, at once.")
    remove.add_argument("name", help="its name, as sudo nebula configure devices lists it")


def configure(ctx, arguments):
    if arguments.action == "add":
        server_public = ensure_server_key(ctx)
        ensure_public_ip(ctx)
        add_device(ctx, server_public, name=arguments.name)
        ctx.ui.say("Applying WireGuard...")
        apply_wireguard()
        ctx.ui.say("Done: the Device reaches the server once its tunnel is on.")
    elif arguments.action == "remove":
        remove_device(ctx, arguments.name)
    else:
        list_devices(ctx)


def list_devices(ctx):
    devices = devices_of(ctx.settings)
    if not devices:
        ctx.ui.say("No Device.")
        return
    width = max(len(device["name"]) for device in devices)
    for device in devices:
        ctx.ui.say(f"{device['name']:<{width}}  {device['wireguard_ip']:<10}  {device['wireguard_public_key']}")


def remove_device(ctx, name):
    ui = ctx.ui
    devices = devices_of(ctx.settings)
    found = [device for device in devices if device["name"] == name]
    if not found:
        known = ", ".join(device["name"] for device in devices) or "none"
        raise ForgeError(f"no Device is named {name} (the Devices: {known}); nothing was changed")
    if len(devices) == 1:
        raise ForgeError(f"{name} is the last Device: Nebula needs at least one to be reached. Add another first "
                         "(sudo nebula configure devices add), then remove this one; nothing was changed")
    [device] = found
    if ctx.facts.get("from") == device["wireguard_ip"]:
        ui.say(f"This SSH session comes from {name}, through WireGuard: removing it cuts this session at once.")
    if not ui.confirm(f"Remove {name} ({device['wireguard_ip']})? WireGuard no longer lets it in, at once.",
                      default=False):
        ui.say("Nothing was changed.")
        return
    ctx.save_settings(nebula_devices=[other for other in devices if other["name"] != name])
    ui.say("Applying WireGuard...")
    apply_wireguard()
    ui.say(f"{name} is removed: its access to the server is cut. Delete its tunnel from its app.")
