"""The configuration of the installation: one file of the server, readable by root alone, written by the Forge alone.

It replaced the inventory and the Vault of the Mac (ADR 0038). Its settings are the variables the roles read, under their
own names (nebula_domain, nebula_devices...), so that playbooks/site.yml loads the file as it is (include_vars) and no
other copy of the secrets is ever made. Two keys of the Forge go with them:

    forge_schema       the version of this format, refused when a newer Forge wrote it
    forge_changed_at   when a setting last changed (UTC, ISO 8601): the Observatory compares it with the date of the
                       last Recovery Kit (#253); writing the same settings again keeps it

A secret is kept here in the form the server already holds it, never in a new one (ADR 0038): the digests of the
passwords of the Observatory and of code-server, never the passwords; never the administrator token of Cloudflare;
never the private key of a Device (ADR 0039).
"""

import dataclasses
import datetime
import json
import pathlib

from . import files, paths
from .errors import ConfigError

SCHEMA = 1
SCHEMA_KEY = "forge_schema"
CHANGED_AT_KEY = "forge_changed_at"


@dataclasses.dataclass(frozen=True)
class Setting:
    """A setting of the installation: the types of its value, and whether it is a secret (masked, Recovery Kit)."""

    types: tuple
    secret: bool = False


TEXT = (str,)
NUMBER = (int,)
NUMBER_OR_TEXT = (int, str)
KIND_NAMES = {str: "text", int: "a whole number", list: "a list"}

# Every variable of an installation the roles read. tests/test_forge_config.py checks that it follows the roles.
SETTINGS = {
    # The server and its owner.
    "nebula_domain": Setting(TEXT),
    "nebula_email": Setting(TEXT),
    "nebula_public_ip": Setting(TEXT),
    "nebula_initial_user": Setting(TEXT),
    "nebula_timezone": Setting(TEXT),
    "nebula_swap_size_mb": Setting(NUMBER),
    "nebula_proxy_subnet": Setting(TEXT),
    "nebula_proto_memory_max": Setting(TEXT),
    "nebula_platform_memory_reserve_mb": Setting(NUMBER),
    "nebula_chart_max_mb": Setting(NUMBER),
    # WireGuard and the Devices: the public keys alone (ADR 0039).
    "nebula_wireguard_port": Setting(NUMBER),
    "nebula_wireguard_server_private_key": Setting(TEXT, secret=True),
    "nebula_devices": Setting((list,)),
    # The SSH public keys of ops: those of the initial user, shown and confirmed at the switch of SSH (#248).
    "nebula_ops_ssh_keys": Setting((list,)),
    # GitHub: the organization of the Protos and its App, of before the Forge (ADR 0028), the repository of Nebula itself
    # (ADR 0035).
    "nebula_github_org": Setting(TEXT),
    "nebula_github_app_id": Setting(NUMBER_OR_TEXT),
    "nebula_github_app_private_key": Setting(TEXT, secret=True),
    "nebula_forge_repository": Setting(TEXT),
    # Cloudflare: the limited tokens and the tunnel (ADR 0004, 0020).
    "nebula_cloudflare_account_id": Setting(TEXT),
    "nebula_cloudflare_tunnel_id": Setting(TEXT),
    "nebula_cloudflare_tunnel_secret": Setting(TEXT, secret=True),
    "nebula_cloudflare_dns_token": Setting(TEXT, secret=True),
    "nebula_cloudflare_access_token": Setting(TEXT, secret=True),
    # The digests of the passwords, as the server holds them (ADR 0010, 0017): see passwords.py.
    "nebula_observatory_password_digest": Setting(TEXT, secret=True),
    "nebula_code_server_password_digest": Setting(TEXT, secret=True),
    # Alerts (ADR 0013) and backups (ADR 0014).
    "nebula_ntfy_topic": Setting(TEXT, secret=True),
    "nebula_backup_repository": Setting(TEXT),
    "nebula_backup_region": Setting(TEXT),
    "nebula_backup_password": Setting(TEXT, secret=True),
    "nebula_backup_access_key_id": Setting(TEXT, secret=True),
    "nebula_backup_secret_access_key": Setting(TEXT, secret=True),
}

# Variables of the inventory of the Mac, before the Forge, that the server never keeps: refused by name, with why.
NEVER_KEPT = {
    "nebula_cloudflare_admin_token": "the administrator token of Cloudflare is never written on the server (ADR 0038)",
    "nebula_observatory_password": (
        "the server keeps the digest of the password of the Observatory alone, nebula_observatory_password_digest"
    ),
    "nebula_code_server_password": (
        "the server keeps the digest of the password of code-server alone, nebula_code_server_password_digest"
    ),
}

DEVICE_KEYS = {"name", "wireguard_ip", "wireguard_public_key", "ssh_public_key"}


@dataclasses.dataclass(frozen=True)
class Config:
    settings: dict
    changed_at: str
    path: pathlib.Path

    def secrets(self):
        """The values of the secret settings, to mask them in what the Forge prints."""
        return [value for name, value in self.settings.items() if SETTINGS[name].secret and value]


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def later_than(previous, candidate):
    """candidate, or one second after previous when candidate is not later (ISO 8601 dates of now())."""
    try:
        before = datetime.datetime.fromisoformat(previous.replace("Z", "+00:00"))
        after = datetime.datetime.fromisoformat(candidate.replace("Z", "+00:00"))
    except ValueError:
        return candidate
    if after > before:
        return candidate
    return (before + datetime.timedelta(seconds=1)).isoformat().replace("+00:00", "Z")


def validate(settings):
    """Refuses a setting the roles do not know, one the server never keeps, and a value of the wrong type."""
    if not isinstance(settings, dict):
        raise ConfigError("the settings of the configuration are not a mapping")
    for name, value in settings.items():
        if name in NEVER_KEPT:
            raise ConfigError(f"{name} is refused: {NEVER_KEPT[name]}")
        if name not in SETTINGS:
            raise ConfigError(f"{name} is not a setting of Nebula")
        setting = SETTINGS[name]
        if isinstance(value, bool) or not isinstance(value, setting.types):
            expected = " or ".join(KIND_NAMES[kind] for kind in setting.types)
            raise ConfigError(f"{name} must be {expected}")
    if not all(isinstance(key, str) and key.strip() and "\n" not in key for key in settings.get("nebula_ops_ssh_keys", [])):
        raise ConfigError("each key of nebula_ops_ssh_keys must be one line of text")
    for device in settings.get("nebula_devices", []):
        if not isinstance(device, dict) or not all(isinstance(value, str) for value in device.values()):
            raise ConfigError("each Device of nebula_devices must map its keys to text")
        if "wireguard_private_key" in device:
            raise ConfigError(
                f"Device {device.get('name', '?')}: its private key is refused, the server never keeps it (ADR 0039)"
            )
        unknown = sorted(set(device) - DEVICE_KEYS)
        if unknown:
            raise ConfigError(f"Device {device.get('name', '?')}: unknown keys {', '.join(unknown)}")


def read(path=None):
    """The configuration of the installation. Refuses a file another user than root may read or write."""
    path = pathlib.Path(path or paths.config_file())
    if not path.is_file():
        raise ConfigError(f"no configuration of Nebula at {path}: this server was not installed by the Forge")
    files.check_private(path, ConfigError)
    try:
        document = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ConfigError(f"{path} is unreadable: {error}") from None
    if not isinstance(document, dict):
        raise ConfigError(f"{path} is not a configuration of Nebula")
    schema = document.pop(SCHEMA_KEY, None)
    if schema != SCHEMA:
        if isinstance(schema, int) and schema > SCHEMA:
            raise ConfigError(f"{path} was written by a newer Forge (format {schema}): update Nebula first")
        raise ConfigError(f"{path} is not a configuration of Nebula (format {schema!r})")
    changed_at = document.pop(CHANGED_AT_KEY, None)
    if not isinstance(changed_at, str):
        raise ConfigError(f"{path} lacks {CHANGED_AT_KEY}")
    validate(document)
    return Config(document, changed_at, path)


def write(settings, path=None):
    """Writes the settings, whole and at once, root 0600 in a folder 0700. The date of the last change moves only when a
    setting changes: writing the same configuration again changes nothing, not even the file."""
    path = pathlib.Path(path or paths.config_file())
    settings = dict(settings)
    validate(settings)
    changed_at = now()
    if path.is_file():
        current = read(path)
        if current.settings == settings:
            return current
        # Strictly later than the previous change, even within the same second: the Observatory tells a Recovery Kit
        # out of date by this date alone (#253).
        changed_at = later_than(current.changed_at, changed_at)
    document = {SCHEMA_KEY: SCHEMA, CHANGED_AT_KEY: changed_at, **dict(sorted(settings.items()))}
    files.write_private(path, json.dumps(document, indent=2) + "\n")
    return Config(settings, changed_at, path)
