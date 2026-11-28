"""The migrations of Nebula: what a version changes on a server beyond its roles, played during sudo nebula update.

They are played by the Forge of the new version, once its release is unpacked (update.apply_release), never by the
Forge that downloaded it: a version brings its own migrations (ADR 0040). One module of this package per migration,
named m<four digits>_<what>.py, played in the order of their names:

    WHEN = "before-roles"            or "after-roles": before or after playbooks/site.yml of the release
    EXPLANATION = "The Forge ... ."  ONE sentence, ended by a period
    def run(ctx): ...                raises ForgeError (its message: what to do) to stop the update

ctx is a Context: ctx.release (the folder of the release), ctx.configuration (config.read() of the installation),
ctx.resuming (True when the migration was cut, or failed, before) and ctx.say(text).

A migration is idempotent and can be taken up again: it checks what is done before doing it, since a cut runs it again
from its start. Its name is its key in the resume state ("migration:<name>"), never changed once published: a migration
done is never played again on that server. Within a major, it must stay right from any version of that major, as long
as the major lives (ADR 0040): an update skips versions, and a fresh installation of an older version of the major may
be updated to it. It drops what is no longer there rather than fail on it.
"""

import dataclasses
import importlib
import pathlib
import pkgutil
import re

from .. import state as state_module
from ..errors import ForgeError

BEFORE_ROLES, AFTER_ROLES = "before-roles", "after-roles"
NAME = re.compile(r"m[0-9]{4}_[a-z0-9_]+")
STATE_PREFIX = "migration:"


class MigrationError(ForgeError):
    """A migration failed: the update stops, and the same command takes it up again."""


@dataclasses.dataclass
class Context:
    release: pathlib.Path
    configuration: object
    resuming: bool
    say: object


def discover():
    """The migrations of this release, in the order of their names, each checked."""
    found = []
    for module in sorted(pkgutil.iter_modules(__path__), key=lambda module: module.name):
        if not NAME.fullmatch(module.name):
            continue
        migration = importlib.import_module(f"{__name__}.{module.name}")
        if getattr(migration, "WHEN", None) not in (BEFORE_ROLES, AFTER_ROLES):
            raise MigrationError(f"the migration {module.name} says neither {BEFORE_ROLES} nor {AFTER_ROLES} (WHEN)")
        explanation = getattr(migration, "EXPLANATION", "")
        if not isinstance(explanation, str) or not explanation.endswith(".") or "\n" in explanation:
            raise MigrationError(f"the migration {module.name} has no EXPLANATION of one sentence")
        if not callable(getattr(migration, "run", None)):
            raise MigrationError(f"the migration {module.name} has no run(ctx)")
        found.append((module.name, migration))
    return found


def play(state, when, release, configuration, say):
    """Plays the migrations of the moment when not done yet on this server; returns the names of those played."""
    played = []
    for name, migration in discover():
        if migration.WHEN != when:
            continue
        key = STATE_PREFIX + name
        if state.status(key) == state_module.DONE:
            continue
        resuming = state.status(key) in (state_module.RUNNING, state_module.FAILED)
        say(f"Migration {name}{' (taken up again)' if resuming else ''}: {migration.EXPLANATION}")
        try:
            with state.step(key):
                migration.run(Context(release, configuration, resuming, say))
        except ForgeError:
            raise
        except Exception as error:
            raise MigrationError(
                f"the migration {name} failed ({type(error).__name__}: {error}): run the same command again once its "
                "cause is fixed; it is taken up from its start"
            ) from None
        played.append(name)
    return played
