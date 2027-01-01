"""Let the tests import the core without Home Assistant."""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "custom_components"
PACKAGE = "custom_components.home_keeper_media"

for name, path in (
    ("custom_components", ROOT),
    (PACKAGE, ROOT / "home_keeper_media"),
):
    if name not in sys.modules:
        module = types.ModuleType(name)
        module.__path__ = [str(path)]
        sys.modules[name] = module

sys.path.insert(0, str(Path(__file__).parent))
