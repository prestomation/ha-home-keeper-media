"""Every module of the pure core is in the mutation gate."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = Path("custom_components/home_keeper_media/core")


def test_each_core_module_is_mutated() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    modules = {
        str(CORE / path.name)
        for path in (ROOT / CORE).glob("*.py")
        if path.name != "__init__.py"
    }
    assert set(config["tool"]["mutmut"]["only_mutate"]) == modules
