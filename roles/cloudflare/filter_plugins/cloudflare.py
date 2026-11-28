"""Filters of the cloudflare role, and of playbooks/verify.yml.

What Nebula sets at Cloudflare is described once, by the Forge (forge/nebula_forge/cloudflare.py), which sets it from
the server (#249): these filters are its functions, so that the role of the Mac and the verification compare with the
same rules.
"""

import pathlib
import sys

_FORGE = pathlib.Path(__file__).resolve().parents[3] / "forge"
if str(_FORGE) not in sys.path:
    sys.path.insert(0, str(_FORGE))

from nebula_forge import cloudflare as _cloudflare  # noqa: E402

cloudflare_has_settings = _cloudflare.has_settings
cloudflare_guests_enrollment_policy = _cloudflare.guests_enrollment_policy
cloudflare_access_drift = _cloudflare.access_drift


class FilterModule:
    def filters(self):
        return {
            "cloudflare_has_settings": cloudflare_has_settings,
            "cloudflare_guests_enrollment_policy": cloudflare_guests_enrollment_policy,
            "cloudflare_access_drift": cloudflare_access_drift,
        }
