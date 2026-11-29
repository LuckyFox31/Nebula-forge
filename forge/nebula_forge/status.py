"""What the Observatory may know of the base of the server: /etc/nebula/forge-status.json, root 0644, never a secret.

The Observatory runs as dev and reads none of the files of root alone (the configuration, the resume state): the Forge
writes here the few facts it may show, and the Observatory reads them again at each request. Each part of the Forge
writes its own top-level keys through update(); the others stay as they are.

    {"forge_status": 1,
     "version": "1.2.0",                       the version applied
     "update": {"checked_at": "...Z",          when GitHub was last read for a new version (nebula update --check)
                "available": {"version": "1.3.0", "major": false, "prerelease": false, "url": "https://github.com/..."}
                             or null,          what sudo nebula update would propose, never applied from here
                "error": null or "..."},       why GitHub could not be read at the last check; available is the last known
     "backups": {"configured": false},          whether the backups are set up: skipped at the installation, added by
     "alerts": {"configured": true},            sudo nebula configure backups, alerts (the Inbox reminds them, #251)
     "config_changed_at": "...Z",              when the configuration last changed (its forge_changed_at)
     "recovery_kit": {"exported_at": "...Z",   when the last Recovery Kit downloaded was made (recovery.py), the
                      "config_changed_at": "...Z",   date of the configuration it holds, and the fingerprint of the
                      "connections_fingerprint": "<sha256>"}   GitHub connections it holds (ids and Apps, no key):
                                               the Inbox asks for a new one while either differs from the server, or
                                               while there is none (#253)
"""

import datetime
import json

from . import files, paths
from .errors import ForgeError

FORMAT = 1


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read():
    """The status as written; empty when there is none yet, or when it is not one (it is written again whole)."""
    path = paths.status_file()
    try:
        document = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {}
    if not isinstance(document, dict) or document.get("forge_status") != FORMAT:
        return {}
    return document


def update(**fields):
    """Writes the fields given, the others kept. A value is a fact for the owner, never a secret."""
    for name in fields:
        if name == "forge_status":
            raise ForgeError("forge_status is the format of the status, not a field")
    document = {**read(), **fields, "forge_status": FORMAT}
    files.write_public(paths.status_file(), json.dumps(document, indent=2, sort_keys=True) + "\n")
    return document


def base_parts(settings):
    """Whether the parts of the base the owner may skip are set up, from the settings of the configuration."""
    return {
        "backups": {"configured": "nebula_backup_repository" in settings},
        "alerts": {"configured": "nebula_ntfy_topic" in settings},
    }


def note_config(configuration):
    """Writes when the configuration last changed, from what config.write returned, read, or the date itself."""
    changed_at = getattr(configuration, "changed_at", configuration)
    if not isinstance(changed_at, str):
        raise ForgeError("the date of the configuration is not a date")
    if read().get("config_changed_at") == changed_at:
        return None
    return update(config_changed_at=changed_at)


def note_base_parts(settings):
    """Writes base_parts() for the Observatory: by the installation, sudo nebula configure and each update."""
    return update(**base_parts(settings))
