"""The errors of the Forge: each one is a sentence for the owner, printed as "nebula: error: ...", without a traceback."""


class ForgeError(Exception):
    """An error the owner can act on. Its message says what is wrong and what to do."""

    status = 1


class NotRoot(ForgeError):
    """A command of the base runs without root."""


class Busy(ForgeError):
    """Another Forge is running on the server."""


class ConfigError(ForgeError):
    """The configuration of the installation is missing, unreadable, too open or invalid."""


class ReleaseError(ForgeError):
    """An archive of Nebula cannot be applied."""


class ApplyError(ForgeError):
    """Ansible could not be installed, or the roles were not applied."""
