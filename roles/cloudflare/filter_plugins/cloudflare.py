"""Filters of playbooks/verify.yml, kept with the names of the role cloudflare.

What Nebula sets at Cloudflare is described once, by the Forge (forge/nebula_forge/cloudflare.py), which sets it from
the server (#249): these filters are its functions, so that the verification compares with the same rules.
"""

import pathlib
import sys

_FORGE = pathlib.Path(__file__).resolve().parents[3] / "forge"
if str(_FORGE) not in sys.path:
    sys.path.insert(0, str(_FORGE))

from nebula_forge import cloudflare as _cloudflare  # noqa: E402

cloudflare_access_drift = _cloudflare.access_drift


class FilterModule:
    def filters(self):
        return {"cloudflare_access_drift": cloudflare_access_drift}
