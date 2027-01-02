#!/usr/bin/env bash
# Install the packages of the AI tasks of Home Assistant, for the component tests of the
# scans. A test harness does not have them: Home Assistant installs them when it sets up
# the integration. The manifests of the installed Home Assistant name them.
set -euo pipefail
mapfile -t packages < <("${PYTHON:-python}" - <<'PY'
import json
from pathlib import Path

import homeassistant

root = Path(homeassistant.__file__).parent / "components"
todo, seen, packages = ["ai_task", "media_source"], set(), set()
while todo:
    name = todo.pop()
    if name in seen:
        continue
    seen.add(name)
    manifest = json.loads((root / name / "manifest.json").read_text())
    packages.update(manifest.get("requirements", []))
    todo += manifest.get("dependencies", []) + manifest.get("after_dependencies", [])
print("\n".join(sorted(packages)))
PY
)
"${PYTHON:-python}" -m pip install --quiet "${packages[@]}"
