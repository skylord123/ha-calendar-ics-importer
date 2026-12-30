"""Print the integration's runtime requirements, pinned the way HA ships them.

pytest-homeassistant installs Home Assistant core but not the requirements of
its integrations. We need `ical` exactly as local_calendar pins it, and
`icalendar` as core pins it (through caldav), for the HA version installed in
the current environment. The test plugin also patches `habluetooth`, and fails
with a newer version than HA's. Our own manifest's requirements are added too, so a
range that excludes HA's pin fails the install instead of passing quietly.

Usage: python dev/ha_requirements.py > /tmp/ha-req.txt && pip install -r /tmp/ha-req.txt
"""

import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
# (integration, package) pairs whose pins we take from HA's manifests.
PINNED_BY_HA = [
    ("local_calendar", "ical"),
    ("caldav", "icalendar"),
    ("bluetooth", "habluetooth"),
]


def main() -> int:
    """Print one requirement per line."""
    spec = importlib.util.find_spec("homeassistant")
    if spec is None or not spec.submodule_search_locations:
        print("homeassistant is not installed in this environment", file=sys.stderr)
        return 1
    components = Path(next(iter(spec.submodule_search_locations))) / "components"
    lines: list[str] = []
    for integration, package in PINNED_BY_HA:
        manifest = json.loads((components / integration / "manifest.json").read_text())
        lines += [
            req
            for req in manifest.get("requirements", [])
            if re.split(r"[=<>!~\[ ]", req, maxsplit=1)[0].lower() == package
        ]
    ours = ROOT / "custom_components" / "ics_importer" / "manifest.json"
    if ours.exists():
        lines += json.loads(ours.read_text()).get("requirements", [])
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
